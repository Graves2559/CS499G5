import re
from datetime import datetime, timezone

import pytest

from CommonErrors.Errors import ExternalServiceError, TooManyRequestsError, UnauthorizedError
from Fakes import Clock, FakeEmailSender, FakeHasher, FakeUsers
from UserLogin.application.UserManager import UserManager
from WI29_Server.application.AuthService import AuthService
from WI29_Server.infrastructure.MemoryStores import InMemorySessionStore, SlidingWindowLimiter

STRONG = "Str0ng#Pass"


def _codeSentTo(sender: FakeEmailSender, email: str) -> str:
    '''Pulls the 6-digit code back out of the latest email sent to `email`, the same way a real inbox would.'''
    body = next(body for to, _, body in reversed(sender.sent) if to == email)
    return re.search(r"\d{6}", body).group()


def registerAndVerify(auth, username: str, email: str, password: str) -> str:
    '''register() only creates the account and emails a code (RQ1); this plays the rest of the signup out
    exactly like the real client would, and returns the resulting session token.'''
    auth.register(username, email, password)
    code = _codeSentTo(auth.emailSender, email.strip())
    return auth.verifyRegistration(username.strip(), code)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def auth(clock):
    # UserManager's clock shares the same ticking seconds as the float-based Clock used for sessions/login
    # limiting, so advancing clock.now in a test moves RQ7's resend cooldown/lockout forward too.
    return AuthService(
        UserManager(FakeUsers(), FakeHasher(), clock=lambda: datetime.fromtimestamp(clock.now, tz=timezone.utc)),
        InMemorySessionStore(3600, clock),
        SlidingWindowLimiter(5, 60, clock=clock),
        SlidingWindowLimiter(2, 60, clock=clock),
        emailSender=FakeEmailSender(),
    )


def test_register_signs_in(auth):
    auth.register(" alice ", " alice@example.com ", STRONG)
    code = _codeSentTo(auth.emailSender, "alice@example.com")
    token = auth.verifyRegistration(" alice ", code)
    assert auth.username(token) == "alice"


def test_wrong_verification_code_is_rejected_and_does_not_sign_in(auth):
    auth.register("alice", "alice@example.com", STRONG)
    code = _codeSentTo(auth.emailSender, "alice@example.com")
    wrong = "000000" if code != "000000" else "111111"
    with pytest.raises(Exception, match="Wrong verification code"):
        auth.verifyRegistration("alice", wrong)
    token = auth.verifyRegistration("alice", code)
    assert auth.username(token) == "alice"


def test_resend_sends_a_fresh_code_to_the_same_email(auth, clock):
    auth.register("alice", "alice@example.com", STRONG)
    firstCode = _codeSentTo(auth.emailSender, "alice@example.com")
    clock.now += 61  # RQ7: 60s must pass between codes
    auth.resendVerificationCode("alice")
    secondCode = _codeSentTo(auth.emailSender, "alice@example.com")
    assert len(auth.emailSender.sent) == 2
    with pytest.raises(Exception, match="Wrong verification code"):
        auth.verifyRegistration("alice", firstCode)  # the resend discarded the earlier code
    token = auth.verifyRegistration("alice", secondCode)
    assert auth.username(token) == "alice"


def test_resend_within_60s_is_rejected(auth):
    auth.register("alice", "alice@example.com", STRONG)
    with pytest.raises(TooManyRequestsError, match=r"wait \d+s"):
        auth.resendVerificationCode("alice")


class _FailingSender:
    def send(self, to, subject, body):
        raise ExternalServiceError("Could not send the verification email. Try again shortly.")


def test_a_failed_signup_email_leaves_nothing_behind_so_retrying_works_immediately(auth):
    working = auth.emailSender
    auth.emailSender = _FailingSender()
    with pytest.raises(ExternalServiceError):
        auth.register("alice", "alice@example.com", STRONG)
    auth.emailSender = working
    auth.register("alice", "alice@example.com", STRONG)  # no "Please wait Ns" cooldown from the failed try
    assert auth.username(auth.verifyRegistration("alice", _codeSentTo(working, "alice@example.com"))) == "alice"


def test_a_failed_resend_email_does_not_start_the_cooldown(auth, clock):
    auth.register("alice", "alice@example.com", STRONG)
    working = auth.emailSender
    clock.now += 61
    auth.emailSender = _FailingSender()
    with pytest.raises(ExternalServiceError):
        auth.resendVerificationCode("alice")
    auth.emailSender = working
    auth.resendVerificationCode("alice")  # the failed attempt did not use up the 60s cooldown
    assert len(working.sent) == 2
    assert auth.username(auth.verifyRegistration("alice", _codeSentTo(working, "alice@example.com"))) == "alice"


def test_resend_is_locked_out_after_10_codes_in_24h(auth, clock):
    auth.register("alice", "alice@example.com", STRONG)  # code #1
    for _ in range(9):  # codes #2-#10
        clock.now += 61
        auth.resendVerificationCode("alice")
    clock.now += 61
    with pytest.raises(TooManyRequestsError, match="24 hours"):
        auth.resendVerificationCode("alice")
    clock.now += 24 * 60 * 60  # the lockout lifts a full day after the first code in this burst
    auth.resendVerificationCode("alice")  # no longer raises


def test_login_with_username_or_email(auth):
    registerAndVerify(auth, "alice", "alice@example.com", STRONG)
    assert auth.username(auth.login("alice", STRONG)) == "alice"
    assert auth.username(auth.login("alice@example.com", STRONG)) == "alice"


def test_wrong_password_is_unauthorized_and_unknown_user_looks_the_same(auth):
    registerAndVerify(auth, "alice", "alice@example.com", STRONG)
    for who in ("alice", "nobody"):
        with pytest.raises(UnauthorizedError, match="Incorrect username or password"):
            auth.login(who, "wrong")


def test_login_is_throttled_after_five_failures_and_recovers(auth, clock):
    registerAndVerify(auth, "alice", "alice@example.com", STRONG)
    for _ in range(5):
        with pytest.raises(UnauthorizedError):
            auth.login("alice", "wrong")
    with pytest.raises(TooManyRequestsError):
        auth.login("alice", STRONG)  # even the right password is refused while throttled
    clock.now += 61
    assert auth.username(auth.login("alice", STRONG)) == "alice"


def test_a_successful_login_resets_the_failures(auth):
    registerAndVerify(auth, "alice", "alice@example.com", STRONG)
    for _ in range(4):
        with pytest.raises(UnauthorizedError):
            auth.login("alice", "wrong")
    auth.login("alice", STRONG)
    for _ in range(4):
        with pytest.raises(UnauthorizedError):
            auth.login("alice", "wrong")  # would be throttled by now if the counter had not been reset


def test_registrations_are_limited(auth):
    auth.register("alice", "alice@example.com", STRONG)
    auth.register("bobby", "bobby@example.com", STRONG)
    with pytest.raises(TooManyRequestsError):
        auth.register("carol", "carol@example.com", STRONG)


def test_invalid_registrations_do_not_use_up_the_limit(auth):
    for _ in range(5):
        with pytest.raises(Exception):
            auth.register("a b", "bad", STRONG)
    auth.register("alice", "alice@example.com", STRONG)


def test_sessions_expire_and_logout_ends_them(auth, clock):
    token = registerAndVerify(auth, "alice", "alice@example.com", STRONG)
    auth.logout(token)
    assert auth.username(token) is None
    token = auth.login("alice", STRONG)
    clock.now += 3601
    assert auth.username(token) is None


def test_unknown_or_missing_token(auth):
    assert auth.username(None) is None
    assert auth.username("nope") is None


def test_every_way_of_signing_in_runs_the_on_signed_in_hook(clock):
    seen = []
    svc = AuthService(
        UserManager(FakeUsers(), FakeHasher()), InMemorySessionStore(3600, clock),
        SlidingWindowLimiter(5, 60, clock=clock), SlidingWindowLimiter(5, 60, clock=clock),
        emailSender=FakeEmailSender(), onSignedIn=seen.append,
    )
    registerAndVerify(svc, "alice", "alice@example.com", STRONG)  # verifyRegistration runs the hook too
    svc.login("alice", STRONG)
    assert seen == ["alice", "alice"]


def test_a_failed_login_does_not_run_the_hook(clock):
    seen = []
    svc = AuthService(
        UserManager(FakeUsers(), FakeHasher()), InMemorySessionStore(3600, clock),
        SlidingWindowLimiter(5, 60, clock=clock), SlidingWindowLimiter(5, 60, clock=clock),
        onSignedIn=seen.append,
    )
    with pytest.raises(UnauthorizedError):
        svc.login("nobody", "x")
    assert seen == []


NEW_STRONG = "N3w#Strong1"


def test_password_reset_changes_the_password_and_logs_out_every_session(auth, clock):
    registerAndVerify(auth, "alice", "alice@example.com", STRONG)
    stillSignedIn = auth.login("alice", STRONG)

    clock.now += 61  # past the RQ7 cooldown shared with the registration code just issued
    auth.requestPasswordReset("alice@example.com")  # identifier can be the email, not just the username
    code = _codeSentTo(auth.emailSender, "alice@example.com")
    auth.resetPassword("alice", code, NEW_STRONG)

    assert auth.username(stillSignedIn) is None  # RQ3: every session is logged out, not just a new one
    with pytest.raises(UnauthorizedError):
        auth.login("alice", STRONG)  # the old password no longer works
    assert auth.username(auth.login("alice", NEW_STRONG)) == "alice"


def test_password_reset_with_wrong_code_does_not_change_the_password(auth, clock):
    registerAndVerify(auth, "alice", "alice@example.com", STRONG)
    clock.now += 61
    auth.requestPasswordReset("alice")
    code = _codeSentTo(auth.emailSender, "alice@example.com")
    wrong = "000000" if code != "000000" else "111111"
    with pytest.raises(Exception, match="Wrong verification code"):
        auth.resetPassword("alice", wrong, NEW_STRONG)
    with pytest.raises(UnauthorizedError):
        auth.login("alice", NEW_STRONG)
    assert auth.username(auth.login("alice", STRONG)) == "alice"


def test_password_reset_request_for_an_unknown_account_sends_nothing_and_does_not_raise(auth):
    auth.requestPasswordReset("nobody@example.com")  # no exception, and nothing to assert was sent
    assert auth.emailSender.sent == []


def test_password_reset_confirm_for_an_unknown_account_fails_like_a_wrong_code(auth):
    with pytest.raises(Exception, match="Wrong verification code"):
        auth.resetPassword("nobody", "123456", NEW_STRONG)


class FakeLoginLog:
    def __init__(self):
        self.entries = []

    def record(self, username, ip, success):
        self.entries.append((username, ip, success))


def test_every_login_attempt_is_logged_with_its_ip(clock):
    log = FakeLoginLog()
    auth = AuthService(
        UserManager(FakeUsers(), FakeHasher(), clock=lambda: datetime.fromtimestamp(clock.now, tz=timezone.utc)),
        InMemorySessionStore(3600, clock),
        SlidingWindowLimiter(5, 60, clock=clock),
        SlidingWindowLimiter(2, 60, clock=clock),
        emailSender=FakeEmailSender(),
        loginLog=log,
    )
    registerAndVerify(auth, "alice", "alice@example.com", STRONG)
    log.entries.clear()
    with pytest.raises(UnauthorizedError):
        auth.login("alice", "wrong", "10.0.0.5")
    auth.login("alice@example.com", STRONG, "10.0.0.6")
    assert log.entries == [("alice", "10.0.0.5", False), ("alice", "10.0.0.6", True)]


def test_a_failing_login_log_never_blocks_signing_in(auth):
    class BrokenLog:
        def record(self, username, ip, success):
            raise OSError("read-only file system")

    auth.loginLog = BrokenLog()
    registerAndVerify(auth, "alice", "alice@example.com", STRONG)
    assert auth.username(auth.login("alice", STRONG, "10.0.0.5")) == "alice"
