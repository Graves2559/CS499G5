'''
KeyManager.py

Core use case: wrapping/unwrapping the account secret inside a KeyRecord's envelope(s), encrypting/decrypting
content, and rotating to a new KeyRecord. Pure logic -- no database, no persistence; the facade
(EncryptionManager) owns that.

Current records hold an X25519 keypair: the PRIVATE key is the wrapped secret, the PUBLIC key is stored in
plaintext. Encrypting content needs only the public key -- a fresh dataKey per file is sealed under it -- so
encryption never needs the user's passphrase. Decrypting unwraps the private key with the passphrase first.
Legacy records (publicKey None) hold a single account dataKey instead and need the passphrase both ways.
'''
from datetime import datetime, timezone
from typing import Optional, Tuple

from CommonErrors.Errors import CorruptedDataError
from Security.application.Ports import Cypher
from Security.domain.KeyRecord import KeyRecord, KeyStatus

# Content encrypted the envelope way starts with this marker: MAGIC + sealed dataKey (fixed size) + ciphertext.
ENVELOPE_MAGIC = b"WI29ENV1"
_SEALED_DATA_KEY_SIZE = 32 + 12 + 32 + 16  # ephemeral public key + nonce + encrypted dataKey + GCM tag


class KeyManager:
    def __init__(self, cypher: Cypher):
        self.cypher = cypher

    # ===================== Wrapping/unwrapping the account secret =====================
    # Envelope encryption: the secret (the private key; the dataKey on legacy records) is encrypted (wrapped)
    # under a key derived from `secret` (the user's passphrase, or a one-time recovery code). An attacker who
    # only has the ciphertext content cannot decrypt it without also knowing `secret`.
    def wrapDataKey(self, secret: str, dataKey: bytes) -> Tuple[bytes, bytes]:
        salt = self.cypher.generateSalt()
        wrappingKey = self.cypher.deriveWrappingKey(secret, salt)
        return salt, self.cypher.encrypt(dataKey, wrappingKey)

    # Raises CorruptedDataError on a wrong secret or a tampered/corrupted envelope.
    def unwrapDataKey(self, salt: bytes, encryptedKey: bytes, secret: str) -> bytes:
        wrappingKey = self.cypher.deriveWrappingKey(secret, salt)
        return self.cypher.decrypt(encryptedKey, wrappingKey)

    def unwrapWithPassphrase(self, keyRecord: KeyRecord, passphrase: str) -> bytes:
        return self.unwrapDataKey(keyRecord.salt, keyRecord.encryptedKey, passphrase)

    def unwrapWithRecoveryCode(self, keyRecord: KeyRecord, recoveryCode: str) -> bytes:
        if keyRecord.recoverySalt is None or keyRecord.recoveryEncryptedKey is None:
            raise CorruptedDataError("No recovery code was ever generated for this key.")
        return self.unwrapDataKey(keyRecord.recoverySalt, keyRecord.recoveryEncryptedKey, recoveryCode)

    # ===================== Encrypting/decrypting content =====================
    # Upgrades a legacy record to sealed encryption, once its passphrase has been proven: the legacy dataKey
    # (32 random bytes) doubles as an X25519 private key, so deriving and storing its public half is all it
    # takes -- old content keeps decrypting with the same secret, and new encryptions need no passphrase.
    # Returns True when the record changed (the caller must persist it). Raises CorruptedDataError on a
    # wrong passphrase, exactly like any other unwrap.
    def upgradeToSealed(self, keyRecord: KeyRecord, passphrase: str) -> bool:
        if keyRecord.publicKey is not None:
            return False
        dataKey = self.unwrapWithPassphrase(keyRecord, passphrase)
        keyRecord.publicKey = self.cypher.derivePublicKey(dataKey)
        return True

    # Needs only the record's PUBLIC key: a fresh dataKey encrypts the content, and is itself sealed so only
    # the private key (i.e. the passphrase) can get it back. Legacy records fall back to the account dataKey,
    # which is the one case that still needs the passphrase to encrypt.
    def encryptContent(self, keyRecord: KeyRecord, plaintext: bytes, passphrase: Optional[str] = None) -> bytes:
        if keyRecord.publicKey is None:
            if passphrase is None:
                raise CorruptedDataError("This key predates sealed encryption; the passphrase is required.")
            dataKey = self.unwrapWithPassphrase(keyRecord, passphrase)
            return self.cypher.encrypt(plaintext, dataKey)
        dataKey = self.cypher.generateDataKey()
        sealed = self.cypher.sealFor(keyRecord.publicKey, dataKey)
        return ENVELOPE_MAGIC + sealed + self.cypher.encrypt(plaintext, dataKey)

    # Raises CorruptedDataError on a wrong passphrase or tampered/corrupted ciphertext.
    def decryptContent(self, keyRecord: KeyRecord, passphrase: str, ciphertext: bytes) -> bytes:
        secret = self.unwrapWithPassphrase(keyRecord, passphrase)
        if keyRecord.publicKey is not None and ciphertext.startswith(ENVELOPE_MAGIC):
            headerEnd = len(ENVELOPE_MAGIC) + _SEALED_DATA_KEY_SIZE
            dataKey = self.cypher.openWith(secret, ciphertext[len(ENVELOPE_MAGIC):headerEnd])
            return self.cypher.decrypt(ciphertext[headerEnd:], dataKey)
        return self.cypher.decrypt(ciphertext, secret)  # legacy: the secret IS the dataKey

    # ===================== Generating/rotating a KeyRecord =====================
    # Generates a brand-new keypair and its first (passphrase) envelope. `previous`, if given, is retired
    # (its status flips to RETIRED) -- version numbers are continuous across rotations.
    def generateKeyRecord(self, username: str, passphrase: str, previous: Optional[KeyRecord] = None) -> KeyRecord:
        privateKey, publicKey = self.cypher.generateKeyPair()
        salt, encryptedKey = self.wrapDataKey(passphrase, privateKey)
        version = 1 if previous is None else previous.version + 1
        if previous is not None:
            previous.status = KeyStatus.RETIRED
            previous.retiredAt = datetime.now(timezone.utc)
        return KeyRecord(version, salt, encryptedKey, username=username, createdAt=datetime.now(timezone.utc),
                         publicKey=publicKey)

    # Re-wraps the SAME secret under a new passphrase (Case 1: the user still knows their current
    # passphrase). The key version and the encrypted file content are both unchanged.
    def rewrapWithNewPassphrase(self, keyRecord: KeyRecord, oldPassphrase: str, newPassphrase: str) -> KeyRecord:
        dataKey = self.unwrapWithPassphrase(keyRecord, oldPassphrase)
        keyRecord.salt, keyRecord.encryptedKey = self.wrapDataKey(newPassphrase, dataKey)
        return keyRecord

    # Re-wraps the SAME secret under a new passphrase using the recovery code instead (Case 2: the
    # passphrase is lost). One-time use: the caller must invalidate the recovery envelope after this.
    def rewrapWithRecoveryCode(self, keyRecord: KeyRecord, recoveryCode: str, newPassphrase: str) -> KeyRecord:
        dataKey = self.unwrapWithRecoveryCode(keyRecord, recoveryCode)
        keyRecord.salt, keyRecord.encryptedKey = self.wrapDataKey(newPassphrase, dataKey)
        keyRecord.recoverySalt = None
        keyRecord.recoveryEncryptedKey = None
        return keyRecord

    # Generates a brand-new, high-entropy one-time recovery code and adds its envelope to an existing
    # KeyRecord (wrapping the SAME secret as the passphrase envelope). Returns the plaintext code, which
    # must be shown to the user exactly once and never logged or stored.
    def attachRecoveryCode(self, keyRecord: KeyRecord, passphrase: str, recoveryCode: str) -> KeyRecord:
        dataKey = self.unwrapWithPassphrase(keyRecord, passphrase)
        keyRecord.recoverySalt, keyRecord.recoveryEncryptedKey = self.wrapDataKey(recoveryCode, dataKey)
        return keyRecord
