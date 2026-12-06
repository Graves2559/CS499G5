'''
KeyService.py

Use cases for a user's symmetric-key lifecycle, security questions, phone verification, and account holds.
Composes UserLogin's Accounts port (security questions, phone, hold state) with the SymmetricKeyVault port
(Security's EncryptionManager) -- this is the one place in WI29_Server allowed to depend on both.

RQ4/RQ5/RQ6: resetting the symmetric key, lifting an account hold, and resetting security questions all share
the same identity gate -- a confirmation code sent to the bound email, PLUS proof of identity via security
questions (falling back to a phone verification code if they are forgotten or locked out). Resetting the
symmetric key no longer asks for the old key or a recovery code at all (see resetSymmetricKey): knowing a
secret is a weaker guarantee than this combined gate, and this way there is no dead end just because the key
itself was forgotten -- only if identity cannot be proven at all is nothing possible ("you are done").

generateRecoveryCode is NOT gated this way: it only adds a backup envelope while the passphrase is still
known, it does not reset anything. changePassphrase/recoverWithRecoveryCode (Cases 1/2, knowledge-of-secret
based) remain available at the application layer for callers that still want them, but are no longer the
primary (or UI-exposed) way to reset -- resetSymmetricKey is.
'''
from typing import List, Optional

from CommonErrors.Errors import UnauthorizedError
from WI29_Server.application.Ports import Account, Accounts, SymmetricKeyVault


class KeyService:
    def __init__(self, accounts: Accounts, vault: SymmetricKeyVault):
        self.accounts = accounts
        self.vault = vault

    def requestResetConfirmation(self, username: str) -> str:
        return self.vault.requestResetConfirmation(username)

    def hasKey(self, username: str) -> bool:
        return self.vault.hasKey(username)

    # Explicitly creates the user's first symmetric key. Not RQ4-gated: there is nothing yet to protect by
    # requiring a confirmation code. Raises ConflictError if a key already exists -- use resetSymmetricKey to
    # replace an existing key instead.
    def createKey(self, user: Account, passphrase: str):
        self.vault.createKey(user.getUsername(), passphrase)

    def setupSecurityQuestions(self, user: Account, questionAnswers: dict):
        self.accounts.setupSecurityQuestions(user, questionAnswers)

    def hasSecurityQuestions(self, user: Account) -> bool:
        return self.accounts.hasSecurityQuestions(user)

    def securityQuestionTexts(self, user: Account) -> List[str]:
        return self.accounts.getSecurityQuestionTexts(user)

    # What the client should offer before an identity-gated action: whether security questions are still a
    # usable option (configured and not locked out), whether a phone number is bound as the fallback, and
    # the account's current hold status (RQ12).
    def identityOptions(self, user: Account) -> dict:
        return {
            "securityQuestionsUsable": self.accounts.hasUsableSecurityQuestions(user),
            "hasPhoneNumber": bool(user.getPhoneNumber()),
            "onHold": user.isOnHold(),
        }

    def requestPhoneVerification(self, user: Account, phoneNumber: str) -> str:
        return self.accounts.requestPhoneVerification(user, phoneNumber)

    def verifyPhoneNumber(self, user: Account, code: str):
        self.accounts.verifyPhoneNumber(user, code)

    def requestPhoneIdentityCode(self, user: Account) -> str:
        return self.accounts.requestPhoneIdentityCode(user)

    # RQ12: places the account on (half) hold. No identity gate -- the user does this to themselves,
    # typically the moment they suspect their account (not necessarily their email) is compromised; the
    # 3x-confirmation UX lives in the frontend.
    def placeAccountOnHold(self, user: Account):
        self.accounts.placeAccountOnHold(user)

    # RQ5: lifts the hold once the bound email AND identity (security questions, or phone if forgotten) are
    # both confirmed. Raises ValidationError/UnauthorizedError from either gate on failure.
    def liftAccountHold(self, user: Account, confirmationCode: str, securityAnswers: Optional[dict] = None,
                        phoneCode: Optional[str] = None):
        self.accounts.verifyIdentity(user, securityAnswers, phoneCode)
        self.vault.confirmReset(user.getUsername(), confirmationCode)
        self.accounts.liftAccountHold(user)

    # RQ9: if the security questions are remembered, re-answering them (plus the email code) is enough. If
    # forgotten, the phone fallback can be used instead -- UNLESS the account is on hold, in which case this
    # is a dead end ("else it cannot be changed") until the hold itself is lifted first.
    def resetSecurityQuestions(self, user: Account, confirmationCode: str, newQuestionAnswers: dict,
                               securityAnswers: Optional[dict] = None, phoneCode: Optional[str] = None):
        if phoneCode is not None and user.isOnHold():
            raise UnauthorizedError(
                "Cannot use your phone to reset security questions while the account is on hold."
            )
        self.accounts.verifyIdentity(user, securityAnswers, phoneCode)
        self.vault.confirmReset(user.getUsername(), confirmationCode)
        self.accounts.setupSecurityQuestions(user, newQuestionAnswers)

    # RQ4/RQ5/RQ6: the only way to reset the symmetric key -- no longer asks for the old key or a recovery
    # code (see the module docstring). Always wipes and reprovisions (same irreversible effect as the old
    # Case 3): every previously encrypted file becomes permanently unrecoverable, which is why the frontend
    # must warn 3 times before calling this. Raises UnauthorizedError if the account is on hold (RQ12) --
    # lift the hold first.
    def resetSymmetricKey(self, user: Account, confirmationCode: str, newPassphrase: str,
                          securityAnswers: Optional[dict] = None, phoneCode: Optional[str] = None) -> str:
        if user.isOnHold():
            raise UnauthorizedError("This account is on hold. Lift the hold before resetting your symmetric key.")
        self.accounts.verifyIdentity(user, securityAnswers, phoneCode)
        _, recoveryCode = self.vault.wipeAndReprovision(user.getUsername(), confirmationCode, newPassphrase)
        return recoveryCode

    # ===== Lower-level, knowledge-of-secret based routes: kept for callers that still want them, but no
    # longer exposed by the UI's reset flow (see module docstring). =====

    # Case 1: the user still knows their current passphrase.
    def changePassphrase(self, user: Account, confirmationCode: str, oldPassphrase: str, newPassphrase: str,
                          candidateAnswers: Optional[dict] = None):
        self._requireSecurityAnswers(user, candidateAnswers)
        self.vault.changePassphrase(user.getUsername(), confirmationCode, oldPassphrase, newPassphrase)

    def generateRecoveryCode(self, user: Account, passphrase: str) -> str:
        return self.vault.generateRecoveryCode(user.getUsername(), passphrase)

    # Case 2: the passphrase is lost, but the one-time recovery code is available.
    def recoverWithRecoveryCode(self, user: Account, confirmationCode: str, recoveryCode: str, newPassphrase: str):
        self.vault.recoverWithRecoveryCode(user.getUsername(), confirmationCode, recoveryCode, newPassphrase)

    def _requireSecurityAnswers(self, user: Account, candidateAnswers: Optional[dict]):
        if not self.accounts.verifySecurityAnswers(user, candidateAnswers or {}):
            raise UnauthorizedError("Security question answers are incorrect.")
