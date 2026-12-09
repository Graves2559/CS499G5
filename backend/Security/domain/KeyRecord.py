'''
KeyRecord.py

Domain value: a user's wrapped (encrypted) account secret and its metadata. Pure Python: no database, crypto
library or I/O. Mirrors the reference journaling program's KeyRecord (and backend/Database/init/
03-keyrecord-db-schema.sql here), but holds plain bytes instead of get/set methods.

RQ: The account secret is never stored in plaintext -- only the wrapped (encrypted) form lives here, under
either the passphrase-derived wrapping key (salt/encryptedKey) or the one-time recovery-code-derived wrapping
key (recoverySalt/recoveryEncryptedKey). Both envelopes wrap the SAME secret.

Two generations of records exist:
- publicKey set (current): the wrapped secret is the account's PRIVATE key; publicKey is its public half.
  Encrypting needs only publicKey (so it never asks for the passphrase); decrypting unwraps the private key
  with the passphrase first. Each file carries its own sealed dataKey (see KeyManager).
- publicKey None (legacy): the wrapped secret is the account dataKey itself, used directly for both
  directions -- which is why legacy records need the passphrase even to encrypt.
'''
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional


class KeyStatus(Enum):
    ACTIVE = "Current"
    RETIRED = "Retired"


@dataclass
class KeyRecord:
    version: int
    salt: bytes
    encryptedKey: bytes
    username: str = ""
    status: KeyStatus = KeyStatus.ACTIVE
    createdAt: Optional[datetime] = None
    retiredAt: Optional[datetime] = None
    # The same secret is also wrapped under a one-time recovery code (an independent envelope, same
    # secret), so either the passphrase or the recovery code alone can unwrap it. None until a recovery
    # code has actually been generated for this key.
    recoverySalt: Optional[bytes] = None
    recoveryEncryptedKey: Optional[bytes] = None
    # The public half of the account keypair (safe to store in plaintext); None on legacy records.
    publicKey: Optional[bytes] = None
