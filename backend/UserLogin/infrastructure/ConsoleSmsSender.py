'''
ConsoleSmsSender.py

Implements the SmsSender port by printing to the server's own log. No SMS provider (e.g. Twilio) is wired
up yet -- that needs a paid account/API key this environment doesn't have -- so this is the only
implementation for now; it keeps the phone-verification flow (RQ6) usable end-to-end in the meantime.
Swapping in a real provider later only means writing one more class for this same port and changing
Container.py, the same as every other port in this codebase.
'''


class ConsoleSmsSender:
    def send(self, to: str, body: str) -> None:
        print(f"[sms] to={to}\n{body}")
