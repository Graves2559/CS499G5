import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from CommonErrors.Errors import ConflictError, UnauthorizedError, ValidationError
from Fakes import FakeHasher, FakeUsers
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


def test_register_stores_the_account_with_a_password_hash(manager, users):
    user = manager.registerUser("alice", "alice@example.com", STRONG)
    assert user.hasPassword()
    assert users.get("alice") is user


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

    def update(self, username, email=None, encryptChoice=None):
        if email is not None:
            self.rows[username]["email"] = email

    def updatePassword(self, user):
        self.rows[user.getUsername()]["passwordHash"] = user.getPasswordHash()

    def syncPendingVerification(self, user):
        self.rows[user.getUsername()]["pending"] = user.getPendingVerification()

    def replaceSecurityQuestions(self, username, questions, verifier):
        pass

    def delete(self, username):
        self.rows.pop(username, None)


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
