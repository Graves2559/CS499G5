'''
ConsoleEmailSender.py

Implements the EmailSender port by printing to the server's own log. Used when no SMTP server is configured
(e.g. local development) so the email-verification flow still works end-to-end without real credentials --
see SmtpEmailSender for the real implementation.
'''


class ConsoleEmailSender:
    def send(self, to: str, subject: str, body: str) -> None:
        print(f"[email] to={to} subject={subject!r}\n{body}")
