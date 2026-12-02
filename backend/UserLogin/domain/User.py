'''
User.py

Domain entity: user information within the journaling program. Knows nothing about databases or hashing
algorithms -- it only holds the (already hashed) password, which the application layer sets and verifies.
'''

# RQ: The email is required for account recovery and communication, and must be unique.
# RQ: The username cannot change after registration (every other table references it).
# RQ: The plaintext password is never stored; only a salted hash is kept.
# RQ1: An email is bound to the account only after the user enters the verification code sent to it.
# RQ7: A verification code expires after 10 minutes, allows a few wrong guesses, has a resend cooldown, and
#      locks out further codes after too many have been issued -- see VerificationCode.py.

from datetime import datetime
from typing import Optional

from UserLogin.domain.VerificationCode import VerificationCode


class User:
    def __init__(self, username: str, email: str):
        self.username = username
        self.email = email

        # Pending email-binding code (RQ1/RQ7). A single reusable VerificationCode slot -- phone
        # verification/replacement (RQ6/RQ10) will get its own separate instance later.
        self._emailVerification = VerificationCode()

        # Should not be stored inside the DB. Unlocks the encrypted data key.
        self.rawSymmetricKey = ""

        self._passwordSalt = b""
        self._passwordHash = b""

        # question -> {"salt": bytes, "answerHash": bytes}. Empty until the user opts in.
        self.securityQuestions: dict = {}
        # RQ8's combined double-hash (see setSecurityAnswersVerifier). Empty until security questions exist.
        self._securityAnswersVerifier = b""
        self.encryptChoice = True

    def __repr__(self):
        return f"User(username={self.username!r}, email={self.email!r})"

    def getUsername(self) -> str:
        return self.username

    def getEmail(self) -> str:
        return self.email

    def setEmail(self, email: str):
        self.email = email

    def getPendingEmail(self) -> Optional[str]:
        return self._emailVerification.target

    # The repository calls these two to carry the pending-verification state across requests: unlike the rest
    # of User, it is not reconstructed by the repository's get() from the hash/security-question columns --
    # a real (stateless, one-object-per-request) repository must read/write it as its own columns, or the
    # code would always appear to expire/disappear (and the RQ7 cooldown/lockout would never actually apply)
    # the moment the next request builds a fresh User.
    def getPendingVerification(self) -> Optional[tuple]:
        '''(pendingEmail, codeHash, expiry, attempts, lastSentAt, codesIssued, windowStartedAt), or None when
        nothing is pending AND no cooldown/lockout state needs to be remembered. Mirrors exactly what
        requestEmailVerification/verifyEmail just left behind, for the repository to persist as-is.'''
        v = self._emailVerification
        if v.target is None and v.lastSentAt is None and v.codesIssued == 0:
            return None
        return (v.target, v.codeHash, v.expiry, v.attempts, v.lastSentAt, v.codesIssued, v.windowStartedAt)

    def loadPendingVerification(self, pendingEmail: Optional[str], codeHash: bytes, expiry: Optional[datetime],
                                attempts: int, lastSentAt: Optional[datetime] = None, codesIssued: int = 0,
                                windowStartedAt: Optional[datetime] = None):
        '''Restores pending-verification state loaded from storage. Only the repository calls this.'''
        self._emailVerification = VerificationCode(
            target=pendingEmail, codeHash=codeHash, expiry=expiry, attempts=attempts,
            lastSentAt=lastSentAt, codesIssued=codesIssued, windowStartedAt=windowStartedAt,
        )

    # Starts binding `email` and returns the code the caller must send to that address (RQ1). Any earlier
    # pending code is discarded. Raises TooManyRequestsError for the RQ7 resend cooldown/24h lockout.
    def requestEmailVerification(self, email: str, now: Optional[datetime] = None) -> str:
        return self._emailVerification.issue(email, now)

    # Confirms the pending code without rebinding the email (RQ3's password reset needs confirmation of
    # control over the bound email, but is not changing it). Raises ValidationError on a wrong/expired code.
    def verifyPendingCode(self, code: str, now: Optional[datetime] = None) -> str:
        return self._emailVerification.verify(code, now)

    # Binds the pending email when `code` is correct. Raises ValidationError when the code is wrong, expired,
    # or there is nothing to verify; the pending email is dropped once it expires or the guesses run out.
    def verifyEmail(self, code: str, now: Optional[datetime] = None) -> str:
        self.email = self.verifyPendingCode(code, now)
        return self.email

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

    # RQ8: the single combined verifier -- H(H(q1+a1) || H(q2+a2) || ... || H(qk+ak)) -- that
    # verifySecurityAnswers compares against, rather than checking each question independently.
    def setSecurityAnswersVerifier(self, verifier: bytes):
        self._securityAnswersVerifier = verifier

    def getSecurityAnswersVerifier(self) -> bytes:
        return self._securityAnswersVerifier
