'''
SmtpEmailSender.py

Real EmailSender: sends through an SMTP server (e.g. Gmail's smtp.gmail.com:587 with an app password).
Used instead of ConsoleEmailSender whenever Settings.smtpHost is configured.
'''
import smtplib
from email.message import EmailMessage

from CommonErrors.Errors import ExternalServiceError


class SmtpEmailSender:
    def __init__(self, host: str, port: int, username: str, password: str, fromAddress: str, useTls: bool = True):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.fromAddress = fromAddress or username
        self.useTls = useTls

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.fromAddress
        message["To"] = to
        message.set_content(body)
        try:
            with smtplib.SMTP(self.host, self.port, timeout=10) as server:
                if self.useTls:
                    server.starttls()
                if self.username:
                    server.login(self.username, self.password)
                server.send_message(message)
        except (smtplib.SMTPException, OSError) as error:
            raise ExternalServiceError("Could not send the verification email. Try again shortly.") from error
