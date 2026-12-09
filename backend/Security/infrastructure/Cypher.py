'''
Cypher.py

Implements the Cypher port: AES-256-GCM for encryption, Argon2id for deriving a wrapping key from a
passphrase/recovery code. Mirrors the reference journaling program's Transformer/Cypher.py.
'''
import os

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from CommonErrors.Errors import CorruptedDataError

NONCE_SIZE = 12   # 12 bytes for AES-GCM nonce
SALT_SIZE = 16    # 16 bytes for salt
KEY_SIZE = 32     # 32 bytes for an AES-256 key

# Argon2id parameters (RFC 9106-ish interactive settings): slow and memory-hard enough to make brute-forcing
# a wrong passphrase expensive, without being so slow it blocks ordinary requests.
_ARGON2_TIME_COST = 3
_ARGON2_MEMORY_COST = 65536  # 64 MiB, in KiB
_ARGON2_PARALLELISM = 4


class Cypher:
    # Encrypts: generates a fresh nonce, runs AES-GCM, and returns nonce + ciphertext + tag concatenated so
    # decrypt() only needs the key (and the same `aad`) to reverse it.
    def encrypt(self, plaintext: bytes, key: bytes, aad: bytes = None) -> bytes:
        nonce = os.urandom(NONCE_SIZE)
        return nonce + AESGCM(key).encrypt(nonce, plaintext, aad)

    # Raises CorruptedDataError on a wrong key or tampered/corrupted data (AES-GCM's authentication tag
    # fails to verify) -- this is the one place that distinguishes "wrong secret" from "bug", so it must
    # never leak which of the two actually happened.
    def decrypt(self, data: bytes, key: bytes, aad: bytes = None) -> bytes:
        nonce, body = data[:NONCE_SIZE], data[NONCE_SIZE:]
        try:
            return AESGCM(key).decrypt(nonce, body, aad)
        except InvalidTag:
            raise CorruptedDataError("Wrong passphrase/key, or the data was tampered with.")

    def generateSalt(self) -> bytes:
        return os.urandom(SALT_SIZE)

    def generateDataKey(self) -> bytes:
        return os.urandom(KEY_SIZE)

    # Derives a wrapping key from a secret and a salt via Argon2id -- deterministic (same secret + salt
    # always derives the same key), so the only way to get the right wrapping key back is to know `secret`.
    def deriveWrappingKey(self, secret: str, salt: bytes) -> bytes:
        return self._argon2id(secret, salt)

    def hashSecret(self, secret: str, salt: bytes) -> bytes:
        return self._argon2id(secret, salt)

    def _argon2id(self, secret: str, salt: bytes) -> bytes:
        return hash_secret_raw(
            secret=secret.encode("utf-8"),
            salt=salt,
            time_cost=_ARGON2_TIME_COST,
            memory_cost=_ARGON2_MEMORY_COST,
            parallelism=_ARGON2_PARALLELISM,
            hash_len=KEY_SIZE,
            type=Type.ID,  # Argon2id
        )

    # ===================== Asymmetric sealing (X25519 + HKDF + AES-GCM) =====================
    # Lets anyone holding only the PUBLIC key encrypt something that only the private key can open -- this is
    # what makes encrypting a file possible without the user's symmetric key being known (the public key is
    # stored server-side in plaintext; the private key only ever exists wrapped under the symmetric key).

    def generateKeyPair(self) -> tuple:
        privateKey = X25519PrivateKey.generate()
        privateBytes = privateKey.private_bytes(
            serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption(),
        )
        publicBytes = privateKey.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw,
        )
        return privateBytes, publicBytes

    # Ephemeral-static Diffie-Hellman: a fresh ephemeral keypair per seal, so two seals of the same plaintext
    # never look alike. Output: ephemeral public key (32 bytes) + AES-GCM blob.
    def sealFor(self, publicKey: bytes, plaintext: bytes) -> bytes:
        ephemeral = X25519PrivateKey.generate()
        kek = self._sealKey(ephemeral.exchange(X25519PublicKey.from_public_bytes(publicKey)))
        ephemeralPublic = ephemeral.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw,
        )
        return ephemeralPublic + self.encrypt(plaintext, kek)

    # Raises CorruptedDataError on the wrong private key or tampered/corrupted data (AES-GCM tag check).
    def openWith(self, privateKey: bytes, sealed: bytes) -> bytes:
        ephemeralPublic, body = sealed[:KEY_SIZE], sealed[KEY_SIZE:]
        try:
            shared = X25519PrivateKey.from_private_bytes(privateKey).exchange(
                X25519PublicKey.from_public_bytes(ephemeralPublic))
        except ValueError:
            raise CorruptedDataError("Wrong passphrase/key, or the data was tampered with.")
        return self.decrypt(body, self._sealKey(shared))

    @staticmethod
    def _sealKey(sharedSecret: bytes) -> bytes:
        return HKDF(algorithm=SHA256(), length=KEY_SIZE, salt=None, info=b"WI29 dataKey seal").derive(sharedSecret)

    def derivePublicKey(self, privateKey: bytes) -> bytes:
        return X25519PrivateKey.from_private_bytes(privateKey).public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw,
        )
