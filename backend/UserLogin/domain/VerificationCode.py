'''
VerificationCode.py

Domain value: a single verification-code "slot" (RQ7). Generates a 6-digit code, keeps only its hash,
expires after 10 minutes, and allows a limited number of wrong guesses. Enforces a 60s cooldown between
resends and locks out further codes once 10 have been sent within a rolling 24h window. Reused for both
binding an email and binding a phone number on User.
'''
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from CommonErrors.Errors import TooManyRequestsError, ValidationError

CODE_LENGTH = 6
CODE_LIFETIME = timedelta(minutes=10)
MAX_ATTEMPTS = 5
RESEND_COOLDOWN = timedelta(seconds=60)
MAX_CODES_PER_WINDOW = 10
CODE_WINDOW = timedelta(hours=24)


class VerificationCode:
    def __init__(self):
        self._codeHash: Optional[bytes] = None
        self._expiry: Optional[datetime] = None
        self._attempts = 0
        # RQ7: resend cooldown and the 10-codes-per-24h lockout.
        self._lastSentAt: Optional[datetime] = None
        self._sentInWindow = 0
        self._windowStartedAt: Optional[datetime] = None

    @property
    def pending(self) -> bool:
        return self._codeHash is not None

    # Generates and returns a new plaintext code (never stored, only its hash is). Raises
    # TooManyRequestsError if the 60s resend cooldown or the 10-codes-per-24h limit is still in effect.
    def request(self, now: Optional[datetime] = None) -> str:
        now = now or datetime.now(timezone.utc)
        self._enforceSendLimits(now)
        code = "".join(secrets.choice("0123456789") for _ in range(CODE_LENGTH))
        self._codeHash = self._hash(code)
        self._expiry = now + CODE_LIFETIME
        self._attempts = 0
        self._recordSent(now)
        return code

    # Raises ValidationError when there is no pending code, it expired, or `code` is wrong. Clears the
    # pending code on success, on expiry, and once the attempt limit is hit (a fresh request() is required).
    def confirm(self, code: str, now: Optional[datetime] = None):
        now = now or datetime.now(timezone.utc)
        if self._codeHash is None:
            raise ValidationError("No code is pending. Request a verification code first.")
        if now > self._expiry:
            self.clear()
            raise ValidationError("The verification code has expired. Request a new one.")
        if not hmac.compare_digest(self._hash((code or "").strip()), self._codeHash):
            self._attempts += 1
            if self._attempts >= MAX_ATTEMPTS:
                self.clear()
                raise ValidationError("Wrong verification code. Too many attempts; request a new code.")
            raise ValidationError("Wrong verification code.")
        self.clear()

    # (codeHash, expiry, attempts) for the repository to persist, or None when no code is pending.
    def snapshot(self) -> Optional[tuple]:
        if self._codeHash is None:
            return None
        return (self._codeHash, self._expiry, self._attempts)

    # Restores a snapshot() loaded from storage. Only the repository calls this.
    def restore(self, codeHash: bytes, expiry: datetime, attempts: int):
        self._codeHash = codeHash
        self._expiry = expiry
        self._attempts = attempts

    def clear(self):
        self._codeHash = None
        self._expiry = None
        self._attempts = 0

    def _enforceSendLimits(self, now: datetime):
        if self._lastSentAt is not None and now - self._lastSentAt < RESEND_COOLDOWN:
            waitSeconds = int((RESEND_COOLDOWN - (now - self._lastSentAt)).total_seconds()) + 1
            raise TooManyRequestsError(f"Wait {waitSeconds}s before requesting another code.")
        if self._windowStartedAt is not None and now - self._windowStartedAt >= CODE_WINDOW:
            self._sentInWindow = 0
            self._windowStartedAt = None
        if self._sentInWindow >= MAX_CODES_PER_WINDOW:
            raise TooManyRequestsError("Too many verification codes requested. Try again in 24 hours.")

    def _recordSent(self, now: datetime):
        self._lastSentAt = now
        if self._windowStartedAt is None:
            self._windowStartedAt = now
        self._sentInWindow += 1

    @staticmethod
    def _hash(code: str) -> bytes:
        return hashlib.sha256(code.encode()).digest()
