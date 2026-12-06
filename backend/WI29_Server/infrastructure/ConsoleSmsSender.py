'''
ConsoleSmsSender.py

Dev-mode SmsSender: prints the message instead of texting it. Used until a real provider (e.g. Twilio) is
configured -- mirrors ConsoleEmailSender exactly, so RQ6 phone verification codes are still visible (in the
server logs) without needing real SMS credentials during local development.
'''


class ConsoleSmsSender:
    def send(self, to: str, body: str) -> None:
        print(f"--- SMS to {to} ---\n{body}\n--- end SMS ---")
