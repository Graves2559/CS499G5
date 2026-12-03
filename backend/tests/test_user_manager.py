import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from CommonErrors.Errors import ConflictError, TooManyRequestsError, UnauthorizedError, ValidationError
from Fakes import Clock, FakeHasher, FakeUsers
from UserLogin.application.UserManager import UserManager
from UserLogin.domain.User import User

STRONG = "Str0ng#Pass"


@pytest.fixture
def users():
    return FakeUsers()


@pytest.fixture
def hasher():
    return FakeHasher()


@pytest.fixture
def manager(users, hasher):
    return UserManager(users, hasher)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def tickingManager(users, hasher, clock):
    '''A manager whose clock can be advanced (clock.now += ...), for tests exercising RQ7's resend
    cooldown/lockout without real sleeps.'''
    return UserManager(users, hasher, clock=lambda: datetime.fromtimestamp(clock.now, tz=timezone.utc))


def test_register_stores_the_account_with_a_password_hash(manager, users):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    assert user.hasPassword()
    assert users.get("alice") is user


def test_begin_registration_does_not_create_the_account_until_verified(manager, users):
    manager.beginRegistration("alice", "alice@example.com", STRONG)
    assert users.get("alice") is None  # RQ1 (strict): not in `users` yet
    assert "alice" in users.pending


def test_complete_registration_creates_the_account_and_clears_the_pending_row(manager, users):
    code = manager.beginRegistration("alice", "alice@example.com", STRONG)
    user = manager.completeRegistration("alice", code)
    assert users.get("alice") is user
    assert user.hasPassword()
    assert "alice" not in users.pending


def test_wrong_code_does_not_create_the_account(manager, users):
    code = manager.beginRegistration("alice", "alice@example.com", STRONG)
    wrong = "000000" if code != "000000" else "111111"
    with pytest.raises(ValidationError, match="Wrong verification code"):
        manager.completeRegistration("alice", wrong)
    assert users.get("alice") is None  # still nothing in `users`
    assert "alice" in users.pending  # the pending registration survives a wrong guess, for a retry


def test_a_wrong_guess_then_the_correct_code_still_completes_registration():
    '''Regression test: a real Postgres pending_registrations row has NOT NULL columns for the code/expiry,
    so completeRegistration must not try to persist the "cleared" (all-None) state that a *successful*
    verify leaves behind -- only a genuinely wrong guess needs to persist anything (the incremented attempt
    count). RowBackedFakeUsers (not FakeUsers) is used here since it rebuilds a fresh User on every call,
    the same way the real adapter does, so this exercises the actual code path that re-fetches between calls.'''
    manager = UserManager(RowBackedFakeUsers(), FakeHasher())
    code = manager.beginRegistration("alice", "alice@example.com", STRONG)
    wrong = "000000" if code != "000000" else "111111"
    with pytest.raises(ValidationError, match="Wrong verification code"):
        manager.completeRegistration("alice", wrong)
    user = manager.completeRegistration("alice", code)  # must not raise
    assert manager.users.get("alice").getEmail() == user.getEmail() == "alice@example.com"


def test_begin_registration_rejects_an_email_already_pending_under_a_different_username(manager):
    manager.beginRegistration("alice", "alice@example.com", STRONG)
    with pytest.raises(ConflictError):
        manager.beginRegistration("alice2", "alice@example.com", STRONG)  # same email, different username


def test_begin_registration_allows_retrying_the_same_username(tickingManager, users, clock):
    '''A typo'd email, or just clicking "sign up" again -- overwrites the earlier pending attempt rather
    than conflicting, since nothing was ever actually created for it. The RQ7 cooldown still applies (this
    is a resend in all but name), so the retry needs to be past it.'''
    tickingManager.beginRegistration("alice", "alice@typo.com", STRONG)
    clock.now += 61
    code = tickingManager.beginRegistration("alice", "alice@example.com", STRONG)  # corrected email
    user = tickingManager.completeRegistration("alice", code)
    assert user.getEmail() == "alice@example.com"
    assert users.get("alice") is user


def test_begin_registration_rejects_a_username_or_email_already_confirmed(manager):
    manager.registerUser("bob", "bob@example.com", STRONG)
    with pytest.raises(ConflictError):
        manager.beginRegistration("anyone", "bob@example.com", STRONG)
    with pytest.raises(ConflictError):
        manager.beginRegistration("bob", "new@example.com", STRONG)


def test_resend_registration_code_returns_a_fresh_code_for_the_same_email(tickingManager, users, clock):
    tickingManager.beginRegistration("alice", "alice@example.com", STRONG)
    clock.now += 61
    email, code = tickingManager.resendRegistrationCode("alice")
    assert email == "alice@example.com"
    user = tickingManager.completeRegistration("alice", code)
    assert users.get("alice") is user


def test_resend_registration_code_for_an_unknown_username_fails(manager):
    with pytest.raises(ValidationError, match="No pending registration"):
        manager.resendRegistrationCode("nobody")


@pytest.mark.parametrize("username,email,message", [
    ("a b", "x@example.com", "Username must be"),
    ("ab", "x@example.com", "Username must be"),
    ("alice", "not-an-email", "valid email"),
])
def test_register_rejects_malformed_input(manager, username, email, message):
    with pytest.raises(ValidationError, match=message):
        manager.registerUser(username, email, STRONG)


def test_register_rejects_weak_password(manager):
    with pytest.raises(ValidationError, match="strength"):
        manager.registerUser("alice", "alice@example.com", "weak")


def test_register_rejects_duplicates_ignoring_case(manager):
    manager.registerUser("alice", "alice@example.com", STRONG)
    with pytest.raises(ConflictError, match="Username already exists"):
        manager.registerUser("ALICE", "other@example.com", STRONG)
    with pytest.raises(ConflictError, match="already in use"):
        manager.registerUser("alice2", "Alice@Example.com", STRONG)


def test_authenticate_by_username_or_email(manager):
    manager.registerUser("alice", "alice@example.com", STRONG)
    assert manager.authenticateUser("alice", STRONG).getUsername() == "alice"
    assert manager.authenticateUser("ALICE@example.com", STRONG).getUsername() == "alice"


def test_authenticate_fails_the_same_way_for_wrong_password_and_unknown_user(manager, hasher):
    manager.registerUser("alice", "alice@example.com", STRONG)
    hasher.verifyCalls = 0
    assert manager.authenticateUser("alice", "wrong") is None
    assert manager.authenticateUser("nobody", "wrong") is None
    assert hasher.verifyCalls == 2  # an unknown user costs a hash check too, so timing does not reveal accounts


def test_seed_user_skips_password_rule_and_is_idempotent(manager, users):
    manager.seedUser("adminUsername", "admin@example.com", "password")
    manager.seedUser("adminUsername", "admin@example.com", "different")
    assert manager.authenticateUser("adminUsername", "password") is not None
    assert len(users.users) == 1


def test_edit_password_requires_current_and_strong_new(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    with pytest.raises(UnauthorizedError):
        manager.editUserPassword(user, "wrong", "N3w#Password")
    with pytest.raises(ValidationError):
        manager.editUserPassword(user, STRONG, "weak")
    manager.editUserPassword(user, STRONG, "N3w#Password")
    assert manager.authenticateUser("alice", "N3w#Password") is not None
    assert manager.authenticateUser("alice", STRONG) is None


def test_email_is_bound_only_when_the_code_is_correct(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    code = manager.requestEmailVerification(user, "alice@gmail.com")
    assert user.getEmail() == "alice@example.com"
    manager.verifyEmail(user, code)
    assert user.getEmail() == "alice@gmail.com" and user.getPendingEmail() is None


def test_wrong_code_reports_an_error_and_does_not_bind(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    code = manager.requestEmailVerification(user, "alice@gmail.com")
    wrong = "000000" if code != "000000" else "111111"
    with pytest.raises(ValidationError, match="Wrong verification code"):
        manager.verifyEmail(user, wrong)
    assert user.getEmail() == "alice@example.com"
    manager.verifyEmail(user, code)
    assert user.getEmail() == "alice@gmail.com"


def test_code_is_discarded_after_too_many_wrong_guesses(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    code = manager.requestEmailVerification(user, "alice@gmail.com")
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        with pytest.raises(ValidationError, match="Wrong verification code"):
            manager.verifyEmail(user, wrong)
    with pytest.raises(ValidationError, match="No code is waiting"):
        manager.verifyEmail(user, code)


def test_expired_code_is_rejected():
    user = User("alice", "alice@example.com")
    now = datetime.now(timezone.utc)
    code = user.requestEmailVerification("alice@gmail.com", now)
    with pytest.raises(ValidationError, match="expired"):
        user.verifyEmail(code, now + timedelta(minutes=11))
    assert user.getEmail() == "alice@example.com"


def test_cannot_start_binding_an_email_used_by_another_account(manager):
    manager.registerUser("bob", "bob@gmail.com", STRONG)
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    with pytest.raises(ConflictError):
        manager.requestEmailVerification(user, "bob@gmail.com")


class RowBackedFakeUsers:
    '''Unlike FakeUsers (which keeps live User objects by reference, so in-memory state "survives" purely by
    object identity), this stores plain rows and builds a brand-new User from them on every get() -- exactly
    like the real Postgres-backed UserDatabaseAdapter. Used to prove pending-verification state (the code,
    its expiry, and the wrong-guess count) actually survives across what would be separate HTTP requests in
    production, not just within a single Python object's lifetime.'''

    def __init__(self):
        self.rows = {}
        self.pendingRows = {}

    def get(self, username):
        row = self.rows.get(username)
        if row is None:
            return None
        user = User(username, row["email"])
        if row["passwordHash"]:
            user.setPasswordHash(*row["passwordHash"])
        if row["pending"] is not None:
            user.loadPendingVerification(*row["pending"])
        return user

    def findUsername(self, identifier):
        key = identifier.lower()
        for username, row in self.rows.items():
            if (row["email"].lower() if "@" in key else username.lower()) == key:
                return username
        return None

    def add(self, user):
        if self.findUsername(user.getUsername()) or self.findUsername(user.getEmail()):
            raise ConflictError("That username or email is already in use.")
        self.rows[user.getUsername()] = {
            "email": user.getEmail(), "passwordHash": user.getPasswordHash() if user.hasPassword() else None,
            "pending": user.getPendingVerification(),
        }

    def update(self, username, email=None, encryptChoice=None, onHold=None):
        if email is not None:
            self.rows[username]["email"] = email

    def updatePassword(self, user):
        self.rows[user.getUsername()]["passwordHash"] = user.getPasswordHash()

    def syncPendingVerification(self, user):
        self.rows[user.getUsername()]["pending"] = user.getPendingVerification()

    def syncPhoneVerification(self, user):
        pass

    def updateSecurityQuestionAttempts(self, username, attempts):
        pass

    def replaceSecurityQuestions(self, username, questions, verifier):
        pass

    def delete(self, username):
        self.rows.pop(username, None)

    def addPendingRegistration(self, user):
        self.pendingRows[user.getUsername()] = {
            "email": user.getEmail(), "passwordHash": user.getPasswordHash(),
            "pending": user.getPendingVerification(),
        }

    def getPendingRegistration(self, username):
        row = self.pendingRows.get(username)
        if row is None:
            return None
        user = User(username, row["email"])
        user.setPasswordHash(*row["passwordHash"])
        user.loadPendingVerification(*row["pending"])
        return user

    def findPendingUsername(self, identifier):
        now = datetime.now(timezone.utc)
        key = identifier.lower()
        for username, row in self.pendingRows.items():
            expiry = row["pending"][2] if row["pending"] else None
            if expiry is None or expiry <= now:
                continue
            if (row["email"].lower() if "@" in key else username.lower()) == key:
                return username
        return None

    def syncPendingRegistration(self, user):
        self.pendingRows[user.getUsername()]["pending"] = user.getPendingVerification()

    def deletePendingRegistration(self, username):
        self.pendingRows.pop(username, None)


def test_verification_survives_being_refetched_like_separate_requests_would():
    '''The real bug this guards against: a Postgres-backed User is rebuilt from scratch on every request, so
    the code from requestEmailVerification must be persisted, not just held in the in-memory User object --
    otherwise verifyEmail on the next request would always see "nothing pending", no matter the code.'''
    manager = UserManager(RowBackedFakeUsers(), FakeHasher())
    manager.registerUser("alice", "alice@example.com", STRONG)

    requester = manager.users.get("alice")  # simulates the HTTP request that asks for a code
    code = manager.requestEmailVerification(requester, "alice@gmail.com")

    verifier = manager.users.get("alice")  # simulates the separate HTTP request that submits the code
    assert verifier is not requester
    manager.verifyEmail(verifier, code)
    assert manager.users.get("alice").getEmail() == "alice@gmail.com"


def test_wrong_guess_count_survives_being_refetched_too():
    manager = UserManager(RowBackedFakeUsers(), FakeHasher())
    manager.registerUser("alice", "alice@example.com", STRONG)
    code = manager.requestEmailVerification(manager.users.get("alice"), "alice@gmail.com")
    wrong = "000000" if code != "000000" else "111111"

    for _ in range(5):
        with pytest.raises(ValidationError, match="Wrong verification code"):
            manager.verifyEmail(manager.users.get("alice"), wrong)  # a fresh User object every time
    with pytest.raises(ValidationError, match="No code is waiting"):
        manager.verifyEmail(manager.users.get("alice"), code)  # the 5 guesses above discarded it for real


def test_security_questions_are_verified_case_and_whitespace_insensitively(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    manager.setupSecurityQuestions(user, {"First pet?": "Rex", "Favorite color?": "Blue"})
    assert manager.verifySecurityAnswers(user, {"First pet?": "  rex ", "Favorite color?": "BLUE"})


def test_security_questions_reject_a_wrong_or_missing_answer(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    manager.setupSecurityQuestions(user, {"First pet?": "Rex", "Favorite color?": "Blue"})
    assert not manager.verifySecurityAnswers(user, {"First pet?": "Rex", "Favorite color?": "Green"})
    assert not manager.verifySecurityAnswers(user, {"First pet?": "Rex"})  # missing the second question


def test_no_security_questions_configured_vacuously_verifies(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    assert manager.verifySecurityAnswers(user, {})


def test_setup_security_questions_requires_at_least_one(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    with pytest.raises(ValidationError, match="At least one security question"):
        manager.setupSecurityQuestions(user, {})


def test_setup_security_questions_replaces_the_previous_set(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    manager.setupSecurityQuestions(user, {"First pet?": "Rex"})
    manager.setupSecurityQuestions(user, {"Favorite color?": "Blue"})
    assert list(user.getSecurityQuestions().keys()) == ["Favorite color?"]


def test_rq8_combined_verifier_is_the_double_hash_of_the_fixed_order_concatenation(manager, hasher):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    manager.setupSecurityQuestions(user, {"B question": "answerB", "A question": "answerA"})
    expected = hashlib.sha256(
        user.getSecurityQuestions()["A question"]["answerHash"] +  # fixed (sorted) order, not insertion order
        user.getSecurityQuestions()["B question"]["answerHash"]
    ).digest()
    assert user.getSecurityAnswersVerifier() == expected


def test_rq8_one_wrong_answer_fails_the_whole_combined_check(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    manager.setupSecurityQuestions(user, {"First pet?": "Rex", "Favorite color?": "Blue", "City?": "Reno"})
    # Two of three correct is still a full failure -- RQ8 is one combined verifier, not per-question credit.
    assert not manager.verifySecurityAnswers(
        user, {"First pet?": "Rex", "Favorite color?": "Blue", "City?": "wrong"})


def test_binding_a_phone_number_requires_the_correct_code(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    code = manager.requestPhoneVerification(user, "+15551234567")
    with pytest.raises(ValidationError, match="Wrong verification code"):
        manager.verifyPhoneNumber(user, "000000")
    manager.verifyPhoneNumber(user, code)
    assert user.getPhoneNumber() == "+15551234567"


def test_requesting_a_phone_identity_code_without_a_bound_phone_fails(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    with pytest.raises(ValidationError, match="No phone number is bound"):
        manager.requestPhoneIdentityCode(user)


def test_verify_identity_with_phone_code_does_not_touch_security_question_attempts(tickingManager, clock):
    user = tickingManager.registerUser("alice", "alice@example.com", STRONG)
    tickingManager.setupSecurityQuestions(user, {"First pet?": "Rex"})
    bindCode = tickingManager.requestPhoneVerification(user, "+15551234567")
    tickingManager.verifyPhoneNumber(user, bindCode)
    clock.now += 61
    identityCode = tickingManager.requestPhoneIdentityCode(user)
    tickingManager.verifyIdentity(user, phoneCode=identityCode)
    assert user.getSecurityQuestionAttempts() == 0


def test_verify_identity_dead_end_without_security_questions_or_phone(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    with pytest.raises(ValidationError, match="cannot be recovered"):
        manager.verifyIdentity(user)


def test_place_and_lift_account_hold(manager):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    assert not user.isOnHold()
    manager.placeAccountOnHold(user)
    assert user.isOnHold()
    manager.liftAccountHold(user)
    assert not user.isOnHold()
