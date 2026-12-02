'''
EncryptedFile.py

Domain value: the result of encrypting content -- which KeyRecord version wrapped the dataKey used, and the
AES-GCM ciphertext itself (nonce + ciphertext + tag, see infrastructure/Cypher.py). Unlike the reference
journaling program's EncryptedFile (which subclasses its File/StorageNode and also carries a file's plaintext
metadata), this context only ever encrypts raw bytes -- a file's own metadata (name, folder, favorite, ...)
lives entirely in WI29_Server, reached only through its own ports.
'''
from dataclasses import dataclass


@dataclass(frozen=True)
class EncryptedFile:
    keyVersion: int
    ciphertext: bytes

    # Lets callers unpack this as (keyVersion, ciphertext) -- the shape the SymmetricKeyVault port promises.
    def __iter__(self):
        return iter((self.keyVersion, self.ciphertext))
