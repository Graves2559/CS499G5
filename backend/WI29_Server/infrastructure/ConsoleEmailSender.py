'''
ConsoleEmailSender.py

Dev-mode EmailSender: prints the message instead of sending it. Used when no SMTP server is configured
(Settings.smtpHost is empty), so verification codes are still visible (in the server logs) without needing
real email credentials during local development.
'''


class ConsoleEmailSender:
    def send(self, to: str, subject: str, body: str) -> None:
        print(f"--- Email to {to} ---\nSubject: {subject}\n\n{body}\n--- end email ---")
