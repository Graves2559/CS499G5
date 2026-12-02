'''
test_verification_code.py

RQ7: a verification code expires after 10 minutes, allows a limited number of wrong guesses, enforces a 60s
cooldown between resends, and locks out further codes after 10 have been sent within a rolling 24h window.
'''
from datetime import datetime, timedelta, timezone

import pytest

from CommonErrors.Errors import TooManyRequestsError, ValidationError
from UserLogin.domain.VerificationCode import VerificationCode

START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_request_returns_a_six_digit_code_and_confirm_accepts_it():
    vc = VerificationCode()
    code = vc.request(START)
    assert len(code) == 6 and code.isdigit()
    vc.confirm(code, START)  # does not raise


def test_confirm_without_a_pending_code_raises():
    vc = VerificationCode()
    with pytest.raises(ValidationError, match="Request a verification code first"):
        vc.confirm("123456", START)


def test_wrong_code_can_be_retried_up_to_the_attempt_limit():
    vc = VerificationCode()
    code = vc.request(START)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(4):
        with pytest.raises(ValidationError, match="Wrong verification code"):
            vc.confirm(wrong, START)
    assert vc.pending  # still has attempts left
    vc.confirm(code, START)  # the real code still works


def test_too_many_wrong_attempts_discards_the_code():
    vc = VerificationCode()
    code = vc.request(START)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        with pytest.raises(ValidationError, match="Wrong verification code"):
            vc.confirm(wrong, START)
    assert not vc.pending
    with pytest.raises(ValidationError, match="Request a verification code first"):
        vc.confirm(code, START)


def test_code_expires_after_ten_minutes():
    vc = VerificationCode()
    code = vc.request(START)
    with pytest.raises(ValidationError, match="expired"):
        vc.confirm(code, START + timedelta(minutes=10, seconds=1))


def test_code_is_valid_right_up_to_the_ten_minute_boundary():
    vc = VerificationCode()
    code = vc.request(START)
    vc.confirm(code, START + timedelta(minutes=10))


def test_resend_within_sixty_seconds_is_rejected():
    vc = VerificationCode()
    vc.request(START)
    with pytest.raises(TooManyRequestsError, match="Wait"):
        vc.request(START + timedelta(seconds=30))


def test_resend_after_sixty_seconds_is_allowed():
    vc = VerificationCode()
    vc.request(START)
    vc.request(START + timedelta(seconds=61))  # does not raise


def test_tenth_code_in_a_window_is_allowed_but_the_eleventh_is_not():
    vc = VerificationCode()
    now = START
    for _ in range(10):
        vc.request(now)
        now += timedelta(seconds=61)
    with pytest.raises(TooManyRequestsError, match="24 hours"):
        vc.request(now)


def test_the_lockout_lifts_after_twenty_four_hours():
    vc = VerificationCode()
    now = START
    for _ in range(10):
        vc.request(now)
        now += timedelta(seconds=61)
    now = START + timedelta(hours=24, seconds=1)
    vc.request(now)  # does not raise: the 24h window has rolled over
