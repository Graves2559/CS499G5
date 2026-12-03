import re
from datetime import datetime, timedelta, timezone

import pytest

from CommonErrors.Errors import TooManyRequestsError, UnauthorizedError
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
    return AuthService(
        UserManager(FakeUsers(), FakeHasher()),
        InMemorySessionStore(3600, clock),
        SlidingWindowLimiter(5, 60, clock=clock),
        SlidingWindowLimiter(2, 60, clock=clock),
        emailSender=FakeEmailSender(),
        resendLimiter=SlidingWindowLimiter(3, 60, clock=clock),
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


def test_resend_sends_a_fresh_code_to_the_same_email(auth):
    auth.register("alice", "alice@example.com", STRONG)
    firstCode = _codeSentTo(auth.emailSender, "alice@example.com")
    auth.resendVerificationCode("alice", datetime.now(timezone.utc) + timedelta(seconds=61))  # past RQ7's cooldown
    secondCode = _codeSentTo(auth.emailSender, "alice@example.com")
    assert len(auth.emailSender.sent) == 2
    with pytest.raises(Exception, match="Wrong verification code"):
        auth.verifyRegistration("alice", firstCode)  # the resend discarded the earlier code
    token = auth.verifyRegistration("alice", secondCode)
    assert auth.username(token) == "alice"


def test_resend_is_throttled(auth):
    auth.register("alice", "alice@example.com", STRONG)
    start = datetime.now(timezone.utc)
    for i in range(1, 4):
        auth.resendVerificationCode("alice", start + timedelta(seconds=61 * i))  # past RQ7's cooldown each time
    with pytest.raises(TooManyRequestsError):
        auth.resendVerificationCode("alice", start + timedelta(seconds=61 * 4))


def test_login_with_username_or_email(auth):
    auth.register("alice", "alice@example.com", STRONG)
    assert auth.username(auth.login("alice", STRONG)) == "alice"
    assert auth.username(auth.login("alice@example.com", STRONG)) == "alice"


def test_wrong_password_is_unauthorized_and_unknown_user_looks_the_same(auth):
    auth.register("alice", "alice@example.com", STRONG)
    for who in ("alice", "nobody"):
        with pytest.raises(UnauthorizedError, match="Incorrect username or password"):
            auth.login(who, "wrong")


def test_login_is_throttled_after_five_failures_and_recovers(auth, clock):
    auth.register("alice", "alice@example.com", STRONG)
    for _ in range(5):
        with pytest.raises(UnauthorizedError):
            auth.login("alice", "wrong")
    with pytest.raises(TooManyRequestsError):
        auth.login("alice", STRONG)  # even the right password is refused while throttled
    clock.now += 61
    assert auth.username(auth.login("alice", STRONG)) == "alice"


def test_a_successful_login_resets_the_failures(auth):
    auth.register("alice", "alice@example.com", STRONG)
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
