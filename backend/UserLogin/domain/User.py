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

from CommonErrors.Errors import ValidationError
from UserLogin.domain.VerificationCode import VerificationCode


class User:
    MAX_SECURITY_QUESTION_ATTEMPTS = 10  # RQ6: past this, the security-question option is removed entirely

    def __init__(self, username: str, email: str):
        self.username = username
        self.email = email

        # Pending email-binding code (RQ1/RQ7). A single reusable VerificationCode slot -- phone
        # verification/replacement (RQ6/RQ10) gets its own separate instance below.
        self._emailVerification = VerificationCode()

        # RQ6: binds a phone number as the fallback identity proof when security questions are forgotten (or
        # their attempts are exhausted). The same slot is reused both to bind a NEW number (target = the new
        # number) and to re-verify the ALREADY-bound number as a one-off identity check (requestPhoneCode
        # below issues to self.phoneNumber, not a new target) -- mirrors how verifyPendingCode confirms
        # control of an email without rebinding it.
        self.phoneNumber: Optional[str] = None
        self._phoneVerification = VerificationCode()

        # RQ6: tracks WRONG security-question attempts across the account's lifetime (not just one session)
        # -- once MAX_SECURITY_QUESTION_ATTEMPTS is reached, the security-question option is removed and only
        # the phone fallback remains.
        self._securityQuestionAttempts = 0

        # RQ12 (half hold): while True, decrypting files, resetting the symmetric key, and changing the bound
        # email are blocked; encrypting files, changing the phone number, and changing the password remain
        # allowed. Lifted only via UserManager.liftAccountHold's identity gate (RQ5/RQ6).
        self.onHold = False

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

    def getPhoneNumber(self) -> Optional[str]:
        return self.phoneNumber

    def getPendingPhoneVerification(self) -> Optional[tuple]:
        '''Mirrors getPendingVerification, for the repository to persist the phone VerificationCode slot.'''
        v = self._phoneVerification
        if v.target is None and v.lastSentAt is None and v.codesIssued == 0:
            return None
        return (v.target, v.codeHash, v.expiry, v.attempts, v.lastSentAt, v.codesIssued, v.windowStartedAt)

    def loadPendingPhoneVerification(self, pendingPhone: Optional[str], codeHash: bytes, expiry: Optional[datetime],
                                      attempts: int, lastSentAt: Optional[datetime] = None, codesIssued: int = 0,
                                      windowStartedAt: Optional[datetime] = None):
        '''Restores pending phone-verification state loaded from storage. Only the repository calls this.'''
        self._phoneVerification = VerificationCode(
            target=pendingPhone, codeHash=codeHash, expiry=expiry, attempts=attempts,
            lastSentAt=lastSentAt, codesIssued=codesIssued, windowStartedAt=windowStartedAt,
        )

    # RQ6: starts binding `phoneNumber` and returns the code the caller must text to it. Raises
    # TooManyRequestsError for the RQ7 resend cooldown/24h lockout (shared policy with email).
    def requestPhoneVerification(self, phoneNumber: str, now: Optional[datetime] = None) -> str:
        return self._phoneVerification.issue(phoneNumber, now)

    # Binds the pending phone number when `code` is correct.
    def verifyPhoneNumber(self, code: str, now: Optional[datetime] = None) -> str:
        self.phoneNumber = self._phoneVerification.verify(code, now)
        return self.phoneNumber

    # RQ5/RQ6/RQ9/RQ12: re-sends a code to the ALREADY-bound phone number, as a one-off identity proof (not
    # changing which number is bound) -- used when security questions are forgotten/locked out, in place of
    # answering them, to reset the symmetric key, lift an account hold, or reset security questions.
    def requestPhoneIdentityCode(self, now: Optional[datetime] = None) -> str:
        if not self.phoneNumber:
            raise ValidationError("No phone number is bound to this account.")
        return self._phoneVerification.issue(self.phoneNumber, now)

    # Confirms an identity-proof phone code without changing the bound number (mirrors verifyPendingCode).
    def verifyPhoneIdentityCode(self, code: str, now: Optional[datetime] = None) -> str:
        return self._phoneVerification.verify(code, now)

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

    def hasSecurityQuestions(self) -> bool:
        return bool(self.securityQuestions)

    def getSecurityQuestionAttempts(self) -> int:
        return self._securityQuestionAttempts

    def loadSecurityQuestionAttempts(self, attempts: int):
        '''Only the repository calls this, restoring the lifetime wrong-attempt count.'''
        self._securityQuestionAttempts = attempts

    # RQ6: once this is True, the security-question option is removed entirely -- only the phone fallback
    # (requestPhoneIdentityCode/verifyPhoneIdentityCode) can still prove identity.
    def securityQuestionsLockedOut(self) -> bool:
        return self._securityQuestionAttempts >= self.MAX_SECURITY_QUESTION_ATTEMPTS

    def recordSecurityAnswerFailure(self):
        self._securityQuestionAttempts += 1

    # RQ9: a fresh start once security questions are successfully (re)configured.
    def resetSecurityQuestionAttempts(self):
        self._securityQuestionAttempts = 0

    def isOnHold(self) -> bool:
        return self.onHold

    def loadOnHold(self, onHold: bool):
        self.onHold = onHold

    def placeOnHold(self):
        self.onHold = True

    def liftHold(self):
        self.onHold = False

    # RQ8: the single combined verifier -- H(H(q1+a1) || H(q2+a2) || ... || H(qk+ak)) -- that
    # verifySecurityAnswers compares against, rather than checking each question independently.
    def setSecurityAnswersVerifier(self, verifier: bytes):
        self._securityAnswersVerifier = verifier

    def getSecurityAnswersVerifier(self) -> bytes:
        return self._securityAnswersVerifier
