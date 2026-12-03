'''
EncryptionManager.py

Facade (use case) for a user's encryption: encrypting/decrypting content, rotating the symmetric key, and
the 3 cases for resetting it when the passphrase is lost (gated by RQ4's email confirmation code). Owns
persistence through KeyRecordRepository; the actual crypto decisions live in KeyManager and HelpDesk, which
this never bypasses.

Security questions live in UserLogin (they gate account recovery, not encryption) -- verifying them, like
sending the RQ4 confirmation code to the user's bound email, is the caller's job (see
WI29_Server/application/KeyService.py, which composes this with UserLogin's Accounts port).
'''
from typing import Tuple

from CommonErrors.Errors import ConflictError, CorruptedDataError, NotFoundError
from Security.application.HelpDesk import HelpDesk
from Security.application.KeyManager import KeyManager
from Security.application.Ports import Cypher, KeyRecordRepository, ResetConfirmations
from Security.domain.EncryptedFile import EncryptedFile
from Security.domain.KeyRecord import KeyRecord


class EncryptionManager:
    def __init__(self, keyRecords: KeyRecordRepository, cypher: Cypher, resetConfirmations: ResetConfirmations):
        self.keyRecords = keyRecords
        self.keyManager = KeyManager(cypher)
        self.helpDesk = HelpDesk(self.keyManager)
        self.resetConfirmations = resetConfirmations

    def hasKey(self, username: str) -> bool:
        return self.keyRecords.getCurrent(username) is not None

    # Explicitly creates this user's first symmetric key. Raises ConflictError if one already exists --
    # ensureKey() alone would silently keep the existing key and ignore the new passphrase, which would be
    # confusing for an explicit "create my key" action; use changePassphrase (Case 1) or the reset flow to
    # replace an existing key instead.
    def createKey(self, username: str, passphrase: str) -> KeyRecord:
        if self.hasKey(username):
            raise ConflictError("A symmetric key already exists for this account.")
        return self.ensureKey(username, passphrase)

    # ===================== SECTION 1: encrypting/decrypting content =====================
    # Creates the user's first KeyRecord if they don't have one yet.
    def ensureKey(self, username: str, passphrase: str) -> KeyRecord:
        current = self.keyRecords.getCurrent(username)
        if current is None:
            current = self.keyManager.generateKeyRecord(username, passphrase)
            self.keyRecords.add(current)
        return current

    # Returns an EncryptedFile(keyVersion, ciphertext) -- unpacks just like (keyVersion, ciphertext) too.
    # keyVersion must be stored alongside the ciphertext so decryptContent knows which KeyRecord wrapped the
    # dataKey that encrypted it.
    def encryptContent(self, username: str, passphrase: str, plaintext: bytes) -> EncryptedFile:
        keyRecord = self.ensureKey(username, passphrase)
        dataKey = self.keyManager.unwrapWithPassphrase(keyRecord, passphrase)
        return EncryptedFile(keyRecord.version, self.keyManager.cypher.encrypt(plaintext, dataKey))

    # Raises CorruptedDataError on a wrong passphrase or tampered/corrupted ciphertext (also raised if
    # keyVersion no longer exists, e.g. after Case 3's wipe).
    def decryptContent(self, username: str, passphrase: str, keyVersion: int, ciphertext: bytes) -> bytes:
        keyRecord = self.keyRecords.get(username, keyVersion)
        if keyRecord is None:
            raise CorruptedDataError("No key found for this content's key version.")
        dataKey = self.keyManager.unwrapWithPassphrase(keyRecord, passphrase)
        return self.keyManager.cypher.decrypt(ciphertext, dataKey)

    # ===================== SECTION 2: rotating the symmetric key =====================
    # RQ: every 180 days (NIST), or on demand. Generates a new KeyRecord and retires the old one; existing
    # content is NOT touched here -- the caller (WI29_Server, which owns that content) re-encrypts each item
    # by decrypting under the old keyVersion and re-encrypting through encryptContent, so the dataKey itself
    # never leaves this facade.
    def rotateKey(self, username: str, passphrase: str) -> KeyRecord:
        previous = self.keyRecords.getCurrent(username)
        newRecord = self.keyManager.generateKeyRecord(username, passphrase, previous)
        self.keyRecords.add(newRecord)
        if previous is not None:
            self.keyRecords.update(previous)
        return newRecord

    # ===================== SECTION 3: RQ4 confirmation + resetting the symmetric key (via HelpDesk) ========
    # RQ4: must be requested and confirmed before any of the 3 cases below. Returns the plaintext code --
    # emailing it to the user's bound email is the caller's job.
    def requestResetConfirmation(self, username: str) -> str:
        return self.resetConfirmations.request(username)

    # Public entry point for callers (WI29_Server's KeyService) that need this same "bound email" proof for
    # something that is not itself a key operation -- lifting an account hold (RQ5) or resetting security
    # questions (RQ9). _requireConfirmed below remains the one used internally by the key-reset cases.
    def confirmReset(self, username: str, code: str) -> None:
        self._requireConfirmed(username, code)

    def _requireConfirmed(self, username: str, confirmationCode: str):
        self.resetConfirmations.confirm(username, confirmationCode)

    def _requireCurrentKey(self, username: str) -> KeyRecord:
        keyRecord = self.keyRecords.getCurrent(username)
        if keyRecord is None:
            raise NotFoundError("No symmetric key exists yet for this user.")
        return keyRecord

    # Case 1: the user still knows their current passphrase.
    def changePassphrase(self, username: str, confirmationCode: str, oldPassphrase: str, newPassphrase: str) -> KeyRecord:
        self._requireConfirmed(username, confirmationCode)
        keyRecord = self._requireCurrentKey(username)
        self.helpDesk.changePassphrase(keyRecord, oldPassphrase, newPassphrase)
        self.keyRecords.update(keyRecord)
        return keyRecord

    # Not gated by RQ4: this only adds a backup envelope while the passphrase is still known, it does not
    # reset anything.
    def generateRecoveryCode(self, username: str, passphrase: str) -> str:
        keyRecord = self._requireCurrentKey(username)
        recoveryCode = self.helpDesk.generateRecoveryCode(keyRecord, passphrase)
        self.keyRecords.update(keyRecord)
        return recoveryCode

    # Case 2: the passphrase is lost, but the one-time recovery code is available.
    def recoverWithRecoveryCode(self, username: str, confirmationCode: str, recoveryCode: str, newPassphrase: str) -> KeyRecord:
        self._requireConfirmed(username, confirmationCode)
        keyRecord = self._requireCurrentKey(username)
        self.helpDesk.recoverWithRecoveryCode(keyRecord, recoveryCode, newPassphrase)
        self.keyRecords.update(keyRecord)
        return keyRecord

    # Case 3 (last resort): both the passphrase and the recovery code are lost. The caller MUST have already
    # deleted every one of this user's encrypted files before calling this -- their old dataKey becomes
    # permanently unrecoverable the moment this runs, so anything still wrapped under it is unrecoverable
    # garbage. Returns (the new KeyRecord, the new recovery code to show once).
    def wipeAndReprovision(self, username: str, confirmationCode: str, newPassphrase: str) -> Tuple[KeyRecord, str]:
        self._requireConfirmed(username, confirmationCode)
        self.keyRecords.deleteAll(username)
        newRecord, recoveryCode = self.helpDesk.wipeAndReprovision(username, newPassphrase)
        self.keyRecords.add(newRecord)
        return newRecord, recoveryCode
