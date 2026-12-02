'''
HelpDesk.py

Sub-facade for the symmetric-key reset cases: owns the LOGIC for Cases 1-3 (delegating the actual
wrap/unwrap/rotate work to KeyManager) plus generating a backup recovery code. It does NOT persist anything
or check RQ4's confirmation code itself -- EncryptionManager (the outer facade) owns persistence through
KeyRecordRepository and the confirmation gate, calling into HelpDesk for the crypto decisions and then
persisting whatever KeyRecord comes back. Mirrors the reference journaling program's Transformer/HelpDesk.py.
'''
import secrets
from typing import Tuple

from Security.application.KeyManager import KeyManager
from Security.domain.KeyRecord import KeyRecord

RECOVERY_CODE_BYTES = 16  # ~128 bits of entropy, matching the reference


class HelpDesk:
    def __init__(self, keyManager: KeyManager):
        self.keyManager = keyManager

    # Case 1: the user still knows their current passphrase. Re-wraps the SAME dataKey under the new
    # passphrase -- the key version (and every file encrypted under it) is unchanged.
    def changePassphrase(self, keyRecord: KeyRecord, oldPassphrase: str, newPassphrase: str) -> KeyRecord:
        return self.keyManager.rewrapWithNewPassphrase(keyRecord, oldPassphrase, newPassphrase)

    # Recovery code set-up: generated while the passphrase is still known, the user is responsible for
    # storing it themselves. Returns the plaintext code -- show it to the user exactly once, never log or
    # store it.
    def generateRecoveryCode(self, keyRecord: KeyRecord, passphrase: str) -> str:
        recoveryCode = secrets.token_urlsafe(RECOVERY_CODE_BYTES)
        self.keyManager.attachRecoveryCode(keyRecord, passphrase, recoveryCode)
        return recoveryCode

    # Case 2: the passphrase is lost, but the one-time recovery code is available. One-time use: the
    # recovery envelope is invalidated as soon as this succeeds.
    def recoverWithRecoveryCode(self, keyRecord: KeyRecord, recoveryCode: str, newPassphrase: str) -> KeyRecord:
        return self.keyManager.rewrapWithRecoveryCode(keyRecord, recoveryCode, newPassphrase)

    # Case 3 (last resort): both the passphrase and the recovery code are lost. Provisions a brand-new
    # dataKey (and a fresh recovery code) under the new passphrase. The caller (EncryptionManager) must have
    # already discarded every previous KeyRecord before calling this.
    def wipeAndReprovision(self, username: str, newPassphrase: str) -> Tuple[KeyRecord, str]:
        newRecord = self.keyManager.generateKeyRecord(username, newPassphrase)
        recoveryCode = self.generateRecoveryCode(newRecord, newPassphrase)
        return newRecord, recoveryCode
