'''
SmtpEmailSender.py

Real EmailSender: sends through an SMTP server (e.g. Gmail's smtp.gmail.com:587 with an app password).
Used instead of ConsoleEmailSender whenever Settings.smtpHost is configured.
'''
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from CommonErrors.Errors import ExternalServiceError

logger = logging.getLogger("uvicorn.error")

_TIMEOUT_SECONDS = 20


class SmtpEmailSender:
    def __init__(self, host: str, port: int, username: str, password: str, fromAddress: str, useTls: bool = True):
        self.host = host
        self.port = port
        # Google shows app passwords as four groups separated by spaces; the spaces are not part of the password.
        self.username = username.strip()
        self.password = password.replace(" ", "")
        self.fromAddress = fromAddress or username
        self.useTls = useTls

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.fromAddress
        message["To"] = to
        message["Date"] = formatdate(localtime=True)
        message["Message-ID"] = make_msgid(domain=self.fromAddress.rpartition("@")[2] or None)
        message.set_content(body)
        try:
            # Port 465 is implicit TLS (SMTPS); the other ports start in plain text and upgrade with STARTTLS.
            implicitTls = self.port == 465 and self.useTls
            if implicitTls:
                server = smtplib.SMTP_SSL(self.host, self.port, timeout=_TIMEOUT_SECONDS,
                                          context=ssl.create_default_context())
            else:
                server = smtplib.SMTP(self.host, self.port, timeout=_TIMEOUT_SECONDS)
            with server:
                server.ehlo()
                if self.useTls and not implicitTls:
                    server.starttls(context=ssl.create_default_context())
                    server.ehlo()
                if self.username:
                    server.login(self.username, self.password)
                server.send_message(message)
        except (smtplib.SMTPException, OSError) as error:
            # The user only sees a generic message; the real reason (bad app password, blocked port, ...) goes
            # to the server log, since without it a failed send is impossible to diagnose.
            logger.error("Could not send email to %s through %s:%s: %s: %s", to, self.host, self.port,
                         type(error).__name__, error)
            raise ExternalServiceError("Could not send the verification email. Try again shortly.") from error
