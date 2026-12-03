'''
User.py

Domain entity: user information within the journaling program. Knows nothing about databases or hashing
algorithms -- it only holds the (already hashed) password, which the application layer sets and verifies.
'''

# RQ1: The email is required for account recovery and communication, and must be unique and verified.
# RQ: The username cannot change after registration (every other table references it).
# RQ11: The plaintext password is never stored; only a salted hash is kept.
# RQ: An email is bound to the account only after the user enters the verification code sent to it.
# RQ6/RQ14: A phone number is optional, but without one the account cannot be placed on hold (there is no
# phone fallback to lift it) -- see canBePlacedOnHold.
# RQ10 Case A: replacing an already-bound phone number goes through a 2- or 4-week probation period that
# cannot be cancelled once scheduled; binding a first phone number (none was bound before) is immediate.

from datetime import datetime, timedelta, timezone
from typing import Optional

from CommonErrors.Errors import ValidationError
from UserLogin.domain.VerificationCode import VerificationCode


class User:
    def __init__(self, username: str, email: str):
        self.username = username
        self.email = email
        self._pendingEmail: Optional[str] = None
        self._emailCode = VerificationCode()

        self.phone: Optional[str] = None
        self._pendingPhone: Optional[str] = None
        self._phoneCode = VerificationCode()
        # RQ10 Case A: a verified replacement phone number waits here until its probation period elapses.
        self._scheduledPhone: Optional[str] = None
        self._scheduledPhoneEffectiveAt: Optional[datetime] = None

        # Should not be stored inside the DB. Unlocks the encrypted data key.
        self.rawSymmetricKey = ""

        self._passwordSalt = b""
        self._passwordHash = b""

        # question -> {"salt": bytes, "answerHash": bytes}. Empty until the user opts in.
        self.securityQuestions: dict = {}
        self.encryptChoice = True

    def __repr__(self):
        return f"User(username={self.username!r}, email={self.email!r})"

    def getUsername(self) -> str:
        return self.username

    # ===================== Email (RQ1, RQ7) =====================
    def getEmail(self) -> str:
        return self.email

    def setEmail(self, email: str):
        self.email = email

    def getPendingEmail(self) -> Optional[str]:
        return self._pendingEmail

    # The repository calls these two to carry the pending-verification state across requests: unlike the rest
    # of User, it is not reconstructed by the repository's get() from the hash/security-question columns --
    # a real (stateless, one-object-per-request) repository must read/write it as its own columns, or the
    # code would always appear to expire/disappear the moment the next request builds a fresh User.
    def getPendingVerification(self) -> Optional[tuple]:
        '''(pendingEmail, codeHash, expiry, attempts), or None when nothing is pending. Mirrors exactly what
        requestEmailVerification/verifyEmail just left behind, for the repository to persist as-is.'''
        code = self._emailCode.snapshot()
        if self._pendingEmail is None or code is None:
            return None
        return (self._pendingEmail, *code)

    def loadPendingVerification(self, pendingEmail: str, codeHash: bytes, expiry: datetime, attempts: int):
        '''Restores pending-verification state loaded from storage. Only the repository calls this.'''
        self._pendingEmail = pendingEmail
        self._emailCode.restore(codeHash, expiry, attempts)

    # Starts binding `email` and returns the code the caller must send to that address. Any earlier pending
    # code is discarded. Raises TooManyRequestsError under RQ7's resend cooldown / 24h lockout.
    def requestEmailVerification(self, email: str, now: Optional[datetime] = None) -> str:
        code = self._emailCode.request(now)
        self._pendingEmail = email
        return code

    # Binds the pending email when `code` is correct. Raises ValidationError when the code is wrong, expired,
    # or there is nothing to verify. The pending email is dropped whenever the code itself is (on success,
    # on expiry, and once the attempt limit is hit) -- not on a plain wrong guess, which can still be retried.
    def verifyEmail(self, code: str, now: Optional[datetime] = None) -> str:
        if self._pendingEmail is None:
            raise ValidationError("No email is waiting to be verified. Request a verification code first.")
        try:
            self._emailCode.confirm(code, now)
        except ValidationError:
            if not self._emailCode.pending:
                self._pendingEmail = None
            raise
        self.email = self._pendingEmail
        self._pendingEmail = None
        return self.email

    # ===================== Phone (RQ6, RQ10, RQ14) =====================
    # Applies a due RQ10 probation change first, so callers always see the current, effective number.
    def getPhone(self, now: Optional[datetime] = None) -> Optional[str]:
        self._applyScheduledPhoneIfDue(now)
        return self.phone

    def getPendingPhone(self) -> Optional[str]:
        return self._pendingPhone

    def getScheduledPhone(self) -> Optional[str]:
        return self._scheduledPhone

    def getScheduledPhoneEffectiveAt(self) -> Optional[datetime]:
        return self._scheduledPhoneEffectiveAt

    # RQ6: account holds can only be lifted with a phone-verification fallback, so a user with no bound
    # phone cannot be placed on hold in the first place.
    def canBePlacedOnHold(self, now: Optional[datetime] = None) -> bool:
        return self.getPhone(now) is not None

    # Starts binding `phone`. Any earlier pending code is discarded. Raises TooManyRequestsError under
    # RQ7's resend cooldown / 24h lockout.
    def requestPhoneVerification(self, phone: str, now: Optional[datetime] = None) -> str:
        code = self._phoneCode.request(now)
        self._pendingPhone = phone
        return code

    # Confirms the pending phone. If this is the user's first phone number, it is bound immediately.
    # Otherwise (RQ10 Case A) it is scheduled to replace the current one after `probationWeeks` (2 or 4) --
    # irreversible once scheduled. Returns the bound phone (first time) or None (replacement scheduled).
    def verifyPhone(self, code: str, probationWeeks: int = 2, now: Optional[datetime] = None) -> Optional[str]:
        if self._pendingPhone is None:
            raise ValidationError("No phone number is waiting to be verified. Request a verification code first.")
        now = now or datetime.now(timezone.utc)
        try:
            self._phoneCode.confirm(code, now)
        except ValidationError:
            if not self._phoneCode.pending:
                self._pendingPhone = None
            raise
        newPhone = self._pendingPhone
        self._pendingPhone = None
        if self.phone is None:
            self.phone = newPhone
            return self.phone
        self._scheduledPhone = newPhone
        self._scheduledPhoneEffectiveAt = now + timedelta(weeks=probationWeeks)
        return None

    # For UserDatabaseAdapter to restore persisted state after loading a User; not meant for general use.
    def loadScheduledPhone(self, scheduledPhone: Optional[str], effectiveAt: Optional[datetime]):
        self._scheduledPhone = scheduledPhone
        self._scheduledPhoneEffectiveAt = effectiveAt

    def _applyScheduledPhoneIfDue(self, now: Optional[datetime] = None):
        if self._scheduledPhone is None:
            return
        now = now or datetime.now(timezone.utc)
        if now >= self._scheduledPhoneEffectiveAt:
            self.phone = self._scheduledPhone
            self._scheduledPhone = None
            self._scheduledPhoneEffectiveAt = None

    def getEncryptChoice(self) -> bool:
        return self.encryptChoice

    def setEncryptChoice(self, encryptChoice: bool):
        self.encryptChoice = encryptChoice

    def setPrivateKey(self, phrase: str):
        self.rawSymmetricKey = phrase

    def getPrivateKey(self) -> str:
        return self.rawSymmetricKey

    def setPasswordHash(self, salt: bytes, passwordHash: bytes):
        self._passwordSalt = salt
        self._passwordHash = passwordHash

    def getPasswordHash(self) -> tuple:
        return self._passwordSalt, self._passwordHash

    def hasPassword(self) -> bool:
        return bool(self._passwordHash)

    def setSecurityAnswerHash(self, question: str, salt: bytes, answerHash: bytes):
        self.securityQuestions[question] = {"salt": salt, "answerHash": answerHash}

    def getSecurityQuestions(self) -> dict:
        return self.securityQuestions
