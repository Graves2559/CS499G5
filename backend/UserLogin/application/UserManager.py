'''
UserManager.py

Use cases for user accounts: register, authenticate, edit, and remove. There is no Google sign-in (Security
README RQ2): every account signs in with its own username/email and password.
Depends only on the domain and on the ports in Ports.py.
'''
import hashlib
import hmac
from datetime import datetime, timezone
from typing import Callable, List, Optional

from CommonErrors.Errors import ConflictError, UnauthorizedError, ValidationError
from UserLogin.application.Ports import PasswordHasher, UserRepository
from UserLogin.domain.Policies import requireStrongPassword, requireValidEmail, requireValidUsername
from UserLogin.domain.User import User

# RQ: The username cannot change after registration.
# RQ: The email must be unique.


class UserManager:
    # clock is injectable (like SlidingWindowLimiter's) so tests can control RQ7's resend cooldown/24h lockout
    # without real sleeps; production uses the real wall clock.
    def __init__(self, users: UserRepository, hasher: PasswordHasher,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.users = users
        self.hasher = hasher
        self.clock = clock
        self._dummyHash = None

    # The checks that need no password: usernames and emails are well formed and not taken.
    def checkNewAccount(self, username: str, email: str):
        requireValidUsername(username)
        requireValidEmail(email)
        if self.users.findUsername(email) is not None:
            raise ConflictError("That username or email is already in use.")

    def registerUser(self, username: str, email: str, password: str) -> User:
        self.checkNewAccount(username, email)
        requireStrongPassword(password)
        if self.users.findUsername(username) is not None:
            raise ConflictError("Username already exists.")
        return self._create(username, email, password)

    # Creates an account if the username is free, without the password-strength rule (used to seed the admin).
    def seedUser(self, username: str, email: str, password: str):
        if self.users.get(username) is None:
            self._create(username, email, password)

    def _create(self, username: str, email: str, password: str) -> User:
        user = User(username, email)
        user.setPasswordHash(*self.hasher.hash(password))
        self.users.add(user)
        return user

    # Returns the User for a username or email and password, or None on any failure. The same result (and
    # about the same work) is returned for an unknown account and a wrong password, so callers cannot tell
    # which accounts exist.
    def authenticateUser(self, identifier: str, password: str) -> Optional[User]:
        username = self.users.findUsername(identifier.strip())
        user = self.users.get(username) if username else None
        if user is None or not user.hasPassword():
            self.hasher.verify(password, *self._dummy())
            return None
        salt, digest = user.getPasswordHash()
        return user if self.hasher.verify(password, salt, digest) else None

    def _dummy(self) -> tuple:
        if self._dummyHash is None:
            self._dummyHash = self.hasher.hash("not-a-real-password")
        return self._dummyHash

    def removeUser(self, user: User):
        self.users.delete(user.getUsername())

    def editUserPassword(self, user: User, currentPassword: str, newPassword: str):
        salt, digest = user.getPasswordHash()
        if not user.hasPassword() or not self.hasher.verify(currentPassword, salt, digest):
            raise UnauthorizedError("Current password is incorrect.")
        requireStrongPassword(newPassword)
        user.setPasswordHash(*self.hasher.hash(newPassword))
        self.users.updatePassword(user)

    # RQ3: looks up `identifier` (username or email) and, if it matches an account, issues a code to its
    # bound email and returns (user, code) for the caller to actually send; returns None otherwise so the
    # caller can stay silent about whether the account exists. Reuses the same VerificationCode slot as RQ1
    # (both ultimately confirm control of the bound email), so RQ7's cooldown/lockout apply across either.
    def requestPasswordReset(self, identifier: str) -> Optional[tuple]:
        username = self.users.findUsername(identifier.strip())
        user = self.users.get(username) if username else None
        if user is None:
            return None
        code = user.requestEmailVerification(user.getEmail(), now=self.clock())
        self.users.syncPendingVerification(user)
        return user, code

    # RQ3: verifies the code and sets newPassword -- no current password needed, since this is specifically
    # the "I forgot my password" flow. Returns the username so the caller can log every session out. Raises
    # ValidationError on a wrong/expired code, or (the same message, to stay as non-enumerable as login) when
    # identifier does not match any account.
    def resetPassword(self, identifier: str, code: str, newPassword: str) -> str:
        username = self.users.findUsername(identifier.strip())
        user = self.users.get(username) if username else None
        if user is None:
            raise ValidationError("Wrong verification code.")
        try:
            user.verifyPendingCode(code, now=self.clock())
        finally:
            self.users.syncPendingVerification(user)
        requireStrongPassword(newPassword)
        user.setPasswordHash(*self.hasher.hash(newPassword))
        self.users.updatePassword(user)
        return user.getUsername()

    def editUserEmail(self, user: User, newEmail: str):
        if not newEmail:
            raise ValidationError("Email is required.")
        self.users.update(user.getUsername(), email=newEmail)
        user.setEmail(newEmail)

    # Starts binding `email` to the account. Returns the verification code, which the caller must send to that
    # address and never show to the requester. Raises TooManyRequestsError for RQ7's resend cooldown/lockout.
    def requestEmailVerification(self, user: User, email: str) -> str:
        requireValidEmail(email)
        found = self.users.findUsername(email)
        if found is not None and found.lower() != user.getUsername().lower():
            raise ConflictError("That email is already in use.")
        code = user.requestEmailVerification(email, now=self.clock())
        self.users.syncPendingVerification(user)
        return code

    # Binds the pending email only when the code is correct; otherwise raises ValidationError.
    def verifyEmail(self, user: User, code: str):
        previous = user.getEmail()
        try:
            email = user.verifyEmail(code, now=self.clock())
        finally:
            # Persists the attempt either way: a wrong guess must count against the 5-attempt limit even
            # though `user` is a fresh object next request, and a correct one must clear the pending state.
            self.users.syncPendingVerification(user)
        try:
            self.users.update(user.getUsername(), email=email)
        except ConflictError:
            user.setEmail(previous)
            raise

    def setEncryptChoice(self, user: User, encryptChoice: bool):
        self.users.update(user.getUsername(), encryptChoice=encryptChoice)
        user.setEncryptChoice(encryptChoice)

    # RQ5/RQ9: sets up (or replaces) the user's security-question answers, gating the half-hold removal and
    # (Case 1 of) resetting the symmetric key. RQ8: each question+answer is hashed (salted, scrypt -- same as
    # passwords, RQ11), then those per-question hashes are concatenated in a fixed (sorted) order and hashed
    # again into ONE combined verifier -- verifySecurityAnswers checks the whole submitted set at once rather
    # than each question independently. Answers are never stored in the clear; the same question text
    # answered the same way always verifies, regardless of case/whitespace.
    def setupSecurityQuestions(self, user: User, questionAnswers: dict):
        if not questionAnswers:
            raise ValidationError("At least one security question is required.")
        user.getSecurityQuestions().clear()
        perQuestionHashes = []
        for question in sorted(questionAnswers):
            salt, answerHash = self.hasher.hash(_combinedQuestionAndAnswer(question, questionAnswers[question]))
            user.setSecurityAnswerHash(question, salt, answerHash)
            perQuestionHashes.append(answerHash)
        user.setSecurityAnswersVerifier(_combinedVerifier(perQuestionHashes))
        self.users.replaceSecurityQuestions(user.getUsername(), user.getSecurityQuestions(),
                                            user.getSecurityAnswersVerifier())

    # True only if every configured question is answered correctly, checked as a single combined submission
    # (RQ8) rather than question-by-question -- a wrong guess does not reveal which question was wrong. If
    # the user never set up any security questions, this gate is simply not in effect (vacuously true).
    def verifySecurityAnswers(self, user: User, candidateAnswers: dict) -> bool:
        questions = user.getSecurityQuestions()
        if not questions:
            return True
        perQuestionHashes = []
        for question in sorted(questions):
            candidate = candidateAnswers.get(question)
            if candidate is None:
                return False
            salt = questions[question]["salt"]
            perQuestionHashes.append(self.hasher.digestWithSalt(_combinedQuestionAndAnswer(question, candidate), salt))
        return hmac.compare_digest(_combinedVerifier(perQuestionHashes), user.getSecurityAnswersVerifier())

    # Profile information for the user. The password is never exposed.
    def getUser(self, username: str) -> Optional[User]:
        return self.users.get(username)


def _normalizeAnswer(answer: str) -> str:
    return answer.strip().lower()


# RQ8: "the question and answer combined together" -- a null byte can never appear in either, so this cannot
# collide two different (question, answer) pairs onto the same string.
def _combinedQuestionAndAnswer(question: str, answer: str) -> str:
    return f"{question}\x00{_normalizeAnswer(answer)}"


# RQ8: H(H(q1+a1) || H(q2+a2) || ... || H(qk+ak)), the one combined verifier for the whole set of questions.
def _combinedVerifier(perQuestionHashes: List[bytes]) -> bytes:
    return hashlib.sha256(b"".join(perQuestionHashes)).digest()
