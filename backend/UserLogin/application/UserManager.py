'''
UserManager.py

Use cases for user accounts: register, authenticate, edit, and remove. There is no Google sign-in (Security
README RQ2): every account signs in with its own username/email and password.
Depends only on the domain and on the ports in Ports.py.
'''
import hashlib
import hmac
from datetime import datetime, timezone
from typing import Callable, List, Optional, Tuple

from CommonErrors.Errors import ConflictError, UnauthorizedError, ValidationError
from UserLogin.application.Ports import PasswordHasher, UserRepository
from UserLogin.domain.Policies import requireStrongPassword, requireValidEmail, requireValidPhoneNumber, requireValidUsername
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

    # RQ1 (strict): does NOT create the account yet -- stores a pending registration and returns the code for
    # the caller to email. The account only actually exists (in `users`) once completeRegistration succeeds;
    # an abandoned or never-verified signup leaves nothing behind once its code expires.
    # `deliver(code)`, when given, sends the code BEFORE anything is saved: if it raises (e.g. the email could
    # not be sent), nothing is stored, so a failed delivery does not use up the resend cooldown.
    def beginRegistration(self, username: str, email: str, password: str,
                          deliver: Optional[Callable[[str], None]] = None) -> str:
        requireValidUsername(username)
        requireValidEmail(email)
        if self.users.findUsername(email) is not None:
            raise ConflictError("That username or email is already in use.")
        emailPendingOwner = self.users.findPendingUsername(email)
        if emailPendingOwner is not None and emailPendingOwner.lower() != username.lower():
            raise ConflictError("That username or email is already in use.")
        if self.users.findUsername(username) is not None:
            raise ConflictError("Username already exists.")
        requireStrongPassword(password)
        # Reuses an existing pending registration's own RQ7 cooldown/lockout history when retrying the same
        # username (e.g. a typo'd email) -- a fresh User() here would silently reset it on every retry.
        user = self.users.getPendingRegistration(username) or User(username, email)
        user.setEmail(email)
        user.setPasswordHash(*self.hasher.hash(password))
        code = user.requestEmailVerification(email, now=self.clock())
        if deliver:
            deliver(code)
        self.users.addPendingRegistration(user)
        return code

    # RQ1 (strict): confirms the code and creates the account for the very first time -- raises
    # ValidationError on a wrong/expired code, or when there is no such pending registration.
    def completeRegistration(self, username: str, code: str) -> User:
        user = self.users.getPendingRegistration(username.strip())
        if user is None:
            raise ValidationError("Wrong verification code.")
        try:
            user.verifyPendingCode(code, now=self.clock())
        except Exception:
            # A wrong guess must still count against the 5-attempt limit on the next request -- but on
            # success, skip this: verify() just cleared the pending code's fields to None, and the row is
            # about to be deleted outright below anyway, so there is nothing worth persisting.
            self.users.syncPendingRegistration(user)
            raise
        self.users.add(user)
        self.users.deletePendingRegistration(user.getUsername())
        return user

    # Returns (email, code) for a pending registration, so the caller can email a fresh one (e.g. "Resend
    # code"). Raises ValidationError if there is no such pending registration. As in beginRegistration,
    # `deliver(email, code)` runs before the new code is saved, and a failed delivery leaves the previous code,
    # attempts and cooldown exactly as they were.
    def resendRegistrationCode(self, username: str,
                               deliver: Optional[Callable[[str, str], None]] = None) -> Tuple[str, str]:
        user = self.users.getPendingRegistration(username.strip())
        if user is None:
            raise ValidationError("No pending registration for that account.")
        before = user.getPendingVerification()
        code = user.requestEmailVerification(user.getEmail(), now=self.clock())
        if deliver:
            try:
                deliver(user.getEmail(), code)
            except Exception:
                if before is not None:
                    user.loadPendingVerification(*before)
                raise
        self.users.syncPendingRegistration(user)
        return user.getEmail(), code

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
        user.resetSecurityQuestionAttempts()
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

    def hasSecurityQuestions(self, user: User) -> bool:
        return user.hasSecurityQuestions()

    # The configured question TEXTS only (never answers/hashes) -- lets the client render the right input
    # fields when prompting to re-answer them, without exposing anything about the answers themselves.
    def getSecurityQuestionTexts(self, user: User) -> List[str]:
        return sorted(user.getSecurityQuestions())

    # RQ6: True only if security questions are both configured AND still usable (< 10 wrong lifetime
    # attempts) -- once locked out, this is False even though questions still exist, since the phone
    # fallback is the only identity option left.
    def hasUsableSecurityQuestions(self, user: User) -> bool:
        return user.hasSecurityQuestions() and not user.securityQuestionsLockedOut()

    # RQ6: binds `phoneNumber` as the fallback identity proof, returning the code to text to it.
    def requestPhoneVerification(self, user: User, phoneNumber: str) -> str:
        requireValidPhoneNumber(phoneNumber)
        code = user.requestPhoneVerification(phoneNumber, now=self.clock())
        self.users.syncPhoneVerification(user)
        return code

    def verifyPhoneNumber(self, user: User, code: str):
        try:
            user.verifyPhoneNumber(code, now=self.clock())
        finally:
            self.users.syncPhoneVerification(user)

    # RQ5/RQ6/RQ9/RQ12: re-sends a code to the ALREADY-bound phone number as a one-off identity proof (used
    # in place of security questions when they are forgotten or locked out), for resetting the symmetric
    # key, lifting an account hold, or resetting security questions. Raises ValidationError if no phone
    # number is bound.
    def requestPhoneIdentityCode(self, user: User) -> str:
        code = user.requestPhoneIdentityCode(now=self.clock())
        self.users.syncPhoneVerification(user)
        return code

    # RQ5/RQ6: the shared identity-proof gate behind resetting the symmetric key, lifting an account hold,
    # and resetting security questions. Pass `phoneCode` to use the phone fallback explicitly (e.g. the user
    # chose "I don't remember my answers"); otherwise security questions are checked, if usable. A wrong
    # security-answer guess counts against RQ6's 10-attempt lifetime limit. Raises UnauthorizedError on a
    # wrong answer/code, or ValidationError when neither option is available at all (no security questions
    # usable and no phone bound) -- a dead end; this account cannot complete this action.
    def verifyIdentity(self, user: User, securityAnswers: Optional[dict] = None, phoneCode: Optional[str] = None):
        if phoneCode is not None:
            try:
                user.verifyPhoneIdentityCode(phoneCode, now=self.clock())
            finally:
                self.users.syncPhoneVerification(user)
            return
        if self.hasUsableSecurityQuestions(user):
            if self.verifySecurityAnswers(user, securityAnswers or {}):
                return
            user.recordSecurityAnswerFailure()
            self.users.updateSecurityQuestionAttempts(user.getUsername(), user.getSecurityQuestionAttempts())
            raise UnauthorizedError("Security question answers are incorrect.")
        if not user.getPhoneNumber():
            raise ValidationError(
                "Security questions are unavailable and no phone number is bound to this account. "
                "This account cannot be recovered this way."
            )
        raise ValidationError("Security questions are unavailable. Request a phone verification code instead.")

    def placeAccountOnHold(self, user: User):
        user.placeOnHold()
        self.users.update(user.getUsername(), onHold=True)

    # Only the state change itself -- the RQ4/RQ5 email-code + identity gating happens in KeyService, which
    # also composes Security's email-confirmation mechanism.
    def liftAccountHold(self, user: User):
        user.liftHold()
        self.users.update(user.getUsername(), onHold=False)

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
