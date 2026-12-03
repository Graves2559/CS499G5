'''
VerificationCode.py

Reusable verification-code policy (RQ7): a single pending code slot with all of RQ7's rules enforced
together, independent of whether the code reaches the user by email or phone text:
    - expires after 10 minutes
    - up to 5 wrong guesses before the code is discarded
    - a 60-second cooldown between issuing a new code (no spamming "resend")
    - after 10 codes have been issued, a 24-hour lockout before another may be requested

Used by User's email binding (RQ1) today, and meant to be reused by phone verification/replacement
(RQ6/RQ10) later -- a phone number is just a different `target` string to the same policy.
'''
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from CommonErrors.Errors import TooManyRequestsError, ValidationError

CODE_LENGTH = 6
CODE_LIFETIME = timedelta(minutes=10)
MAX_ATTEMPTS = 5
RESEND_COOLDOWN = timedelta(seconds=60)
MAX_CODES_PER_WINDOW = 10
ISSUANCE_WINDOW = timedelta(hours=24)


@dataclass
class VerificationCode:
    target: Optional[str] = None  # the email/phone number being verified, or None if nothing is pending
    codeHash: bytes = b""
    expiry: Optional[datetime] = None
    attempts: int = 0
    lastSentAt: Optional[datetime] = None
    # A fixed 24h window rather than a true sliding log: once MAX_CODES_PER_WINDOW codes have gone out, no
    # more until ISSUANCE_WINDOW has elapsed since the first one in this burst -- simpler to persist as two
    # columns (count + start) than a growing timestamp list, and matches RQ7's "track the time duration after
    # 10 verification codes" wording.
    codesIssued: int = 0
    windowStartedAt: Optional[datetime] = None

    # Starts (or restarts) verifying `target`. Returns the code the caller must deliver out-of-band (email or
    # SMS) -- never show it to the requester directly. Raises TooManyRequestsError for the cooldown/lockout.
    def issue(self, target: str, now: Optional[datetime] = None) -> str:
        now = now or datetime.now(timezone.utc)
        if self.lastSentAt is not None and now - self.lastSentAt < RESEND_COOLDOWN:
            wait = int((RESEND_COOLDOWN - (now - self.lastSentAt)).total_seconds()) + 1
            raise TooManyRequestsError(f"Please wait {wait}s before requesting another code.")
        if self.windowStartedAt is not None and now - self.windowStartedAt >= ISSUANCE_WINDOW:
            self.codesIssued = 0
            self.windowStartedAt = None
        if self.codesIssued >= MAX_CODES_PER_WINDOW:
            raise TooManyRequestsError("Too many codes requested. Try again in 24 hours.")

        code = "".join(secrets.choice("0123456789") for _ in range(CODE_LENGTH))
        self.target = target
        self.codeHash = self._hash(code)
        self.expiry = now + CODE_LIFETIME
        self.attempts = 0
        self.lastSentAt = now
        if self.windowStartedAt is None:
            self.windowStartedAt = now
        self.codesIssued += 1
        return code

    # Returns `target` once `code` is correct; otherwise raises ValidationError (wrong, expired, or nothing
    # pending). The cooldown/lockout counters are untouched by verification -- only issue() affects them.
    def verify(self, code: str, now: Optional[datetime] = None) -> str:
        now = now or datetime.now(timezone.utc)
        if self.target is None:
            raise ValidationError("No code is waiting to be verified. Request a new one first.")
        if now > self.expiry:
            self._clearPending()
            raise ValidationError("The verification code has expired. Request a new one.")
        if not hmac.compare_digest(self._hash((code or "").strip()), self.codeHash):
            self.attempts += 1
            if self.attempts >= MAX_ATTEMPTS:
                self._clearPending()
                raise ValidationError("Wrong verification code. Too many attempts; request a new code.")
            raise ValidationError("Wrong verification code.")
        target = self.target
        self._clearPending()
        return target

    def _clearPending(self):
        # Only the pending code itself is cleared -- codesIssued/windowStartedAt/lastSentAt survive so the
        # cooldown/lockout can't be reset by simply using up (or waiting out) the current code.
        self.target = None
        self.codeHash = b""
        self.expiry = None
        self.attempts = 0

    @staticmethod
    def _hash(code: str) -> bytes:
        return hashlib.sha256(code.encode()).digest()
