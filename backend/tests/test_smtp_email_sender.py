import smtplib

import pytest

from CommonErrors.Errors import ExternalServiceError
from WI29_Server.infrastructure.SmtpEmailSender import SmtpEmailSender


class _FakeSmtp:
    instances = []
    failLoginWith = None

    def __init__(self, host, port, timeout=None):
        self.host, self.port, self.calls, self.message = host, port, [], None
        _FakeSmtp.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def ehlo(self):
        self.calls.append("ehlo")

    def starttls(self, context=None):
        self.calls.append("starttls")

    def login(self, username, password):
        if _FakeSmtp.failLoginWith:
            raise _FakeSmtp.failLoginWith
        self.calls.append(("login", username, password))

    def send_message(self, message):
        self.message = message


@pytest.fixture(autouse=True)
def fakeSmtp(monkeypatch):
    _FakeSmtp.instances, _FakeSmtp.failLoginWith = [], None
    monkeypatch.setattr(smtplib, "SMTP", _FakeSmtp)


def test_sends_over_starttls_with_the_app_password_spaces_removed_and_standard_headers():
    sender = SmtpEmailSender("smtp.gmail.com", 587, "me@gmail.com", "abcd efgh ijkl mnop", "")
    sender.send("you@example.com", "Your verification code", "Your verification code is 123456.")
    server = _FakeSmtp.instances[0]
    assert server.calls == ["ehlo", "starttls", "ehlo", ("login", "me@gmail.com", "abcdefghijklmnop")]
    assert server.message["To"] == "you@example.com"
    assert server.message["From"] == "me@gmail.com"
    assert server.message["Date"] and server.message["Message-ID"]


def test_a_failed_send_reports_a_friendly_error_and_logs_the_real_reason(caplog):
    _FakeSmtp.failLoginWith = smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")
    sender = SmtpEmailSender("smtp.gmail.com", 587, "me@gmail.com", "wrong", "")
    with pytest.raises(ExternalServiceError, match="Could not send the verification email"):
        sender.send("you@example.com", "Subject", "Body")
    assert "SMTPAuthenticationError" in caplog.text
