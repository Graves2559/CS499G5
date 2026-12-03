from datetime import datetime, timedelta, timezone

import pytest

from CommonErrors.Errors import TooManyRequestsError, ValidationError
from UserLogin.domain.VerificationCode import VerificationCode

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_issue_then_verify_round_trips():
    v = VerificationCode()
    code = v.issue("alice@example.com", NOW)
    assert v.verify(code, NOW) == "alice@example.com"
    assert v.target is None  # consumed


def test_resend_within_60s_is_rejected():
    v = VerificationCode()
    v.issue("alice@example.com", NOW)
    with pytest.raises(TooManyRequestsError, match=r"wait \d+s"):
        v.issue("alice@example.com", NOW + timedelta(seconds=30))


def test_resend_after_60s_succeeds_and_discards_the_old_code():
    v = VerificationCode()
    first = v.issue("alice@example.com", NOW)
    second = v.issue("alice@example.com", NOW + timedelta(seconds=61))
    with pytest.raises(ValidationError, match="Wrong verification code"):
        v.verify(first, NOW + timedelta(seconds=61))
    assert v.verify(second, NOW + timedelta(seconds=61)) == "alice@example.com"


def test_locked_out_after_10_codes_in_24_hours():
    v = VerificationCode()
    t = NOW
    for _ in range(10):
        v.issue("alice@example.com", t)
        t += timedelta(seconds=61)
    with pytest.raises(TooManyRequestsError, match="24 hours"):
        v.issue("alice@example.com", t)


def test_lockout_lifts_24_hours_after_the_first_code_in_the_burst():
    v = VerificationCode()
    t = NOW
    for _ in range(10):
        v.issue("alice@example.com", t)
        t += timedelta(seconds=61)
    v.issue("alice@example.com", NOW + timedelta(hours=24))  # does not raise


def test_verifying_does_not_count_against_the_resend_cooldown_or_lockout():
    v = VerificationCode()
    code = v.issue("alice@example.com", NOW)
    for _ in range(4):
        with pytest.raises(ValidationError, match="Wrong verification code"):
            v.verify("000000" if code != "000000" else "111111", NOW)
    # Still well inside the 60s cooldown, but a correct verify (not a resend) is unaffected by it.
    assert v.verify(code, NOW) == "alice@example.com"
