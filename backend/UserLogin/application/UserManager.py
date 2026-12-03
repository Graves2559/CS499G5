'''
UserManager.py

Use cases for user accounts: register, authenticate, edit, and remove. There is no Google sign-in (Security
README RQ2): every account signs in with its own username/email and password.
Depends only on the domain and on the ports in Ports.py.
'''
from datetime import datetime
from typing import Optional

from CommonErrors.Errors import ConflictError, UnauthorizedError, ValidationError
from UserLogin.application.Ports import EmailSender, PasswordHasher, SmsSender, UserRepository
from UserLogin.domain.Policies import (
    requireStrongPassword, requireValidEmail, requireValidPhone, requireValidProbationWeeks,
    requireValidUsername, normalizePhone,
)
from UserLogin.domain.User import User

# RQ: The username cannot change after registration.
# RQ: The email must be unique.


class UserManager:
    def __init__(self, users: UserRepository, hasher: PasswordHasher,
                 emailSender: Optional[EmailSender] = None, smsSender: Optional[SmsSender] = None):
        self.users = users
        self.hasher = hasher
        self.emailSender = emailSender
        self.smsSender = smsSender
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

    # Returns the User for a username, email or password, or None on any failure. The same result (and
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

    # ===================== RQ1/RQ7: binding an email, confirmed by a code sent to it =====================
    # Starts binding `email`: generates a code, emails it (when an EmailSender is configured), and returns
    # it too so callers (and tests) that don't have a real mailer can still complete the flow. `now`, when
    # given, is used instead of the real clock -- for tests exercising RQ7's cooldown/expiry/lockout.
    def requestEmailVerification(self, user: User, email: str, now: Optional[datetime] = None) -> str:
        requireValidEmail(email)
        found = self.users.findUsername(email)
        if found is not None and found.lower() != user.getUsername().lower():
            raise ConflictError("That email is already in use.")
        code = user.requestEmailVerification(email, now)
        self.users.syncPendingVerification(user)
        if self.emailSender:
            self.emailSender.send(email, "Your verification code",
                                  f"Your verification code is {code}. It expires in 10 minutes.")
        return code

    # Binds the pending email only when the code is correct; otherwise raises ValidationError.
    def verifyEmail(self, user: User, code: str, now: Optional[datetime] = None):
        previous = user.getEmail()
        try:
            email = user.verifyEmail(code, now)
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

    # ===================== RQ6/RQ10/RQ14: binding/replacing a phone, confirmed by a code sent to it ========
    # Starts binding/replacing `phone` (RQ14: optional -- never required). Texts the code (when an SmsSender
    # is configured) and returns it too, same reasoning as requestEmailVerification.
    def requestPhoneVerification(self, user: User, phone: str, now: Optional[datetime] = None) -> str:
        requireValidPhone(phone)
        normalized = normalizePhone(phone)
        found = self.users.findUsername(normalized)
        if found is not None and found.lower() != user.getUsername().lower():
            raise ConflictError("That phone number is already in use.")
        code = user.requestPhoneVerification(normalized, now)
        if self.smsSender:
            self.smsSender.send(normalized, f"Your verification code is {code}. It expires in 10 minutes.")
        return code

    # Confirms the pending phone. The first phone number a user binds takes effect immediately; replacing
    # an already-bound one (RQ10 Case A) is instead scheduled after `probationWeeks` (2 or 4) and cannot be
    # cancelled once scheduled.
    def verifyPhone(self, user: User, code: str, probationWeeks: int = 2, now: Optional[datetime] = None):
        requireValidProbationWeeks(probationWeeks)
        boundNow = user.verifyPhone(code, probationWeeks, now)
        if boundNow is not None:
            self.users.update(user.getUsername(), phone=boundNow)
        else:
            self.users.schedulePhoneChange(user.getUsername(), user.getScheduledPhone(),
                                           user.getScheduledPhoneEffectiveAt())

    # RQ5/RQ8/RQ9: sets up (or replaces) the user's security-question answers, gating the half-hold removal
    # and (Case 1 of) resetting the symmetric key. Answers are hashed (never stored in the clear); the same
    # question text answered the same way always verifies, regardless of case/whitespace.
    def setupSecurityQuestions(self, user: User, questionAnswers: dict):
        if not questionAnswers:
            raise ValidationError("At least one security question is required.")
        user.getSecurityQuestions().clear()
        for question, answer in questionAnswers.items():
            salt, answerHash = self.hasher.hash(_normalizeAnswer(answer))
            user.setSecurityAnswerHash(question, salt, answerHash)
        self.users.replaceSecurityQuestions(user.getUsername(), user.getSecurityQuestions())

    # True if every configured question is answered correctly (constant-time compare per question). If the
    # user never set up any security questions, this gate is simply not in effect (vacuously true).
    def verifySecurityAnswers(self, user: User, candidateAnswers: dict) -> bool:
        for question, record in user.getSecurityQuestions().items():
            candidate = candidateAnswers.get(question)
            if candidate is None or not self.hasher.verify(_normalizeAnswer(candidate), record["salt"], record["answerHash"]):
                return False
        return True

    # Profile information for the user. The password is never exposed. Applies a due RQ10 scheduled phone
    # change before returning, persisting it so the probation window survives restarts (see User.getPhone).
    def getUser(self, username: str) -> Optional[User]:
        user = self.users.get(username)
        if user is not None:
            hadScheduled = user.getScheduledPhone() is not None
            user.getPhone()  # applies the scheduled change if its probation period is over
            if hadScheduled and user.getScheduledPhone() is None:
                self.users.applyScheduledPhone(username, user.phone)
        return user


def _normalizeAnswer(answer: str) -> str:
    return answer.strip().lower()
