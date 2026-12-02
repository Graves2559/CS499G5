'''
SmtpEmailSender.py

Implements the EmailSender port over SMTP (stdlib smtplib -- no extra dependency), so binding/resetting an
email (RQ1/RQ3) actually delivers the verification code instead of only logging it.
'''
import smtplib
from email.mime.text import MIMEText


class SmtpEmailSender:
    def __init__(self, host: str, port: int, username: str, password: str, fromAddress: str, useTls: bool = True):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.fromAddress = fromAddress
        self.useTls = useTls

    def send(self, to: str, subject: str, body: str) -> None:
        message = MIMEText(body)
        message["Subject"] = subject
        message["From"] = self.fromAddress
        message["To"] = to
        with smtplib.SMTP(self.host, self.port, timeout=10) as server:
            if self.useTls:
                server.starttls()
            if self.username:
                server.login(self.username, self.password)
            server.sendmail(self.fromAddress, [to], message.as_string())
