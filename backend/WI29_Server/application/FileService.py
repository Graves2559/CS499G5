'''
FileService.py

Use cases for a user's folders and files. The rules live here (unique names, protected folders, favorites only
on files, size and type checks); where the data is stored is hidden behind the ports.
'''
from datetime import datetime, timezone
from typing import Callable, List, Optional, Tuple, Union

from CommonErrors.Errors import (
    ConflictError, CorruptedDataError, NotFoundError, PayloadTooLargeError, UnsupportedMediaError, ValidationError,
)
from WI29_Server.application.Ports import ContentStore, FileIndex, FolderRepository, SymmetricKeyVault
from WI29_Server.domain.Files import (
    DEFAULT_FOLDERS, MAX_DESCRIPTION_LENGTH, MAX_FILE_BYTES, PROTECTED_FOLDERS, FileEntry, Folder,
    detectContentType, requireValidId, requireValidName,
)

_NAME_TAKEN = "An item with this name already exists in this folder."
_NEEDS_KEY = "Enter your symmetric key."
_ALREADY_ENCRYPTED = "This file is already encrypted. Decrypt it first to use a different key."
_NOT_ENCRYPTED = "This file is not encrypted."
_REPLACE_ENCRYPTED = ("This file is encrypted, so it cannot be overwritten without your symmetric key. "
                      "Decrypt it first, or save it again with your key.")


def _nowIso() -> str:
    return datetime.now(timezone.utc).isoformat()


class FileService:
    def __init__(self, folders: FolderRepository, files: FileIndex, content: ContentStore,
                 now: Callable[[], str] = _nowIso, vault: Optional[SymmetricKeyVault] = None):
        self.folders = folders
        self.files = files
        self.content = content
        self.now = now
        self.vault = vault

    def ensureDefaultFolders(self, username: str):
        for folderId, (name, description) in DEFAULT_FOLDERS.items():
            self.folders.ensureDefault(username, Folder(folderId, None, name, description))

    # Every user always has the default folders, so listing creates any that are missing.
    def listEntries(self, username: str) -> List[Union[Folder, FileEntry]]:
        self.ensureDefaultFolders(username)
        return [*self.folders.list(username), *self.files.list(username)]

    def createFolder(self, username: str, folderId: str, parentId: Optional[str], name: str, description: str):
        requireValidId(folderId)
        requireValidName(name)
        self._requireNameFree(username, parentId, name, exceptId=None)
        try:
            self.folders.add(username, Folder(folderId, parentId, name, description))
        except ConflictError:
            raise ConflictError("An item with this name or id already exists in this folder.")
        except NotFoundError:
            raise NotFoundError("Parent folder not found.")

    # Only files can be favorites (like the Favorites folder in StorageManager). Editing a file's name or
    # description updates its date modified; toggling a favorite does not.
    def updateEntry(self, username: str, entryId: str, name: Optional[str], description: Optional[str],
                    favorite: Optional[bool] = None):
        if name is not None:
            requireValidName(name)

        folder = self.folders.find(username, entryId)
        if folder is not None:
            if favorite is not None:
                raise ValidationError("Only files can be favorites.")
            if entryId in PROTECTED_FOLDERS:
                name = None  # the Input and Output folder names are fixed
            newName = name if name is not None else folder.name
            newDescription = description if description is not None else folder.description
            self._requireRenameFree(username, folder.parentId, folder.name, newName, entryId)
            try:
                self.folders.update(username, entryId, newName, newDescription)
            except ConflictError:
                raise ConflictError(_NAME_TAKEN)
            return

        entry = self.files.find(username, entryId)
        if entry is None:
            raise NotFoundError("Item not found.")
        newName = name if name is not None else entry.name
        newDescription = description if description is not None else entry.description
        self._requireRenameFree(username, entry.parentId, entry.name, newName, entryId)
        edited = newName != entry.name or newDescription != entry.description
        try:
            self.files.update(username, entryId, newName, newDescription, favorite,
                              self.now() if edited else None)
        except ConflictError:
            raise ConflictError(_NAME_TAKEN)

    # Creates the file, or replaces its content if this id already exists for the user. Returns (size, type).
    # `symmetricKey`, when given, encrypts the content at rest (RQ: "Image & video encryption" setting) --
    # the dataKey and the passphrase itself never touch the database, only the ciphertext and the key
    # version used (see Security.application.EncryptionManager). Replacing a file that is already encrypted
    # keeps it encrypted (no key needed -- encryption seals under the stored public key), so an overwrite can
    # never silently store it in plaintext.
    def putFile(self, username: str, entryId: str, parentId: str, name: str, description: str,
                content: bytes, symmetricKey: Optional[str] = None) -> Tuple[int, str]:
        requireValidId(entryId)
        if len(content) > MAX_FILE_BYTES:
            raise PayloadTooLargeError("File is larger than 25MB.")
        contentType = detectContentType(content)  # decided from the plaintext bytes, before any encryption
        if contentType is None:
            raise UnsupportedMediaError("Only PNG, JPG, PDF and text files are supported.")
        requireValidName(name)

        existing = self.files.find(username, entryId)
        self._requireReplaceable(username, existing, symmetricKey)
        if existing is None:
            self._requireNameFree(username, parentId, name, exceptId=None)
        oldMediaId = existing.mediaId if existing else None

        size = len(content)
        encrypt = bool(symmetricKey) or (existing is not None and existing.keyVersion is not None)
        keyVersion, toStore = self._encryptIfRequested(username, symmetricKey, content, encrypt)

        # The two stores cannot share a transaction: content goes in first and is removed again if the index
        # write fails; the old content is only removed after the new index row is saved.
        newMediaId = self.content.put(username, entryId, toStore, contentType)
        entry = FileEntry(entryId, parentId, name, description[:MAX_DESCRIPTION_LENGTH], contentType,
                          size, False, self.now(), newMediaId, keyVersion)
        try:
            self.files.upsert(username, entry)
        except ConflictError:
            self.content.delete(newMediaId)
            raise ConflictError(_NAME_TAKEN)
        except NotFoundError:
            self.content.delete(newMediaId)
            raise NotFoundError("Parent folder not found.")
        except Exception:
            self.content.delete(newMediaId)
            raise
        if oldMediaId:
            self._deleteQuietly(oldMediaId)
        return size, contentType

    # Deletes a FILE and its stored content. Folders (including Input/Output/Favorites) cannot be deleted --
    # this only ever looks in the file index, so a folder id is simply "not found".
    def deleteFile(self, username: str, entryId: str):
        entry = self.files.find(username, entryId)
        if entry is None:
            raise NotFoundError("File not found.")
        self.files.delete(username, entryId)
        if entry.mediaId:
            self._deleteQuietly(entry.mediaId)

    # For callers that do slow work before saving (e.g. the AI process route): fails early, before that work,
    # if saving into this entry would be refused because it is encrypted and cannot stay encrypted.
    def requireReplaceable(self, username: str, entryId: str, symmetricKey: Optional[str] = None):
        self._requireReplaceable(username, self.files.find(username, entryId), symmetricKey)

    # Replacing an encrypted file keeps it encrypted without the key (sealed under the stored public key);
    # only a legacy (pre-sealed) key still requires it, so plaintext is never stored silently either way.
    def _requireReplaceable(self, username: str, existing: Optional[FileEntry], symmetricKey: Optional[str]):
        if existing is None or existing.keyVersion is None or symmetricKey:
            return
        if self.vault is None or not self.vault.canEncryptWithoutKey(username):
            raise ConflictError(_REPLACE_ENCRYPTED)

    # Returns (content, content type, name). When the stored content is encrypted and `symmetricKey` is
    # given, this decrypts and returns the original plaintext (raises CorruptedDataError on the wrong
    # passphrase). Without a key, this returns the content EXACTLY as stored -- the real AES-GCM ciphertext
    # for an encrypted file, reported as application/octet-stream since it is no longer a valid file of its
    # original type. This is what a plain download gets; decrypting a file (making it usable again) is the
    # separate, explicit decryptFile action below.
    def getContent(self, username: str, entryId: str, symmetricKey: Optional[str] = None) -> Tuple[bytes, str, str]:
        entry = self.files.find(username, entryId)
        if entry is None or entry.mediaId is None:
            raise NotFoundError("File not found.")
        try:
            data = self.content.get(entry.mediaId)
        except NotFoundError:
            raise NotFoundError("File content not found.")
        if entry.keyVersion is None:
            return data, entry.contentType or "application/octet-stream", entry.name
        if not symmetricKey:
            return data, "application/octet-stream", entry.name
        data = self.vault.decryptContent(username, symmetricKey, entry.keyVersion, data)
        return data, entry.contentType or "application/octet-stream", entry.name

    # Encrypts this file's content in place. Needs NO symmetric key when the account already has one (the
    # file's own dataKey is sealed under the stored public key); `symmetricKey` is only needed the very first
    # time, to create the account key (see EncryptionManager.ensureKey), or on a legacy (pre-sealed) key.
    # Raises ValidationError if the file is already encrypted, or the key is needed but missing.
    def encryptFile(self, username: str, entryId: str, symmetricKey: Optional[str] = None):
        entry = self._requireOwnFile(username, entryId)
        if entry.keyVersion is not None:
            raise ValidationError(_ALREADY_ENCRYPTED)
        if not symmetricKey and not self.vault.canEncryptWithoutKey(username):
            raise ValidationError(_NEEDS_KEY)
        plaintext = self.content.get(entry.mediaId)
        keyVersion, ciphertext = self.vault.encryptContent(username, symmetricKey, plaintext)
        self._replaceContent(username, entry, ciphertext, keyVersion)

    # Decrypts this file's content in place, restoring it to plaintext. The symmetric key is always required
    # here. Raises ValidationError if the file is not currently encrypted, CorruptedDataError (via the
    # vault) on the wrong symmetricKey.
    def decryptFile(self, username: str, entryId: str, symmetricKey: str):
        if not symmetricKey:
            raise ValidationError(_NEEDS_KEY)
        entry = self._requireOwnFile(username, entryId)
        if entry.keyVersion is None:
            raise ValidationError(_NOT_ENCRYPTED)
        ciphertext = self.content.get(entry.mediaId)
        plaintext = self.vault.decryptContent(username, symmetricKey, entry.keyVersion, ciphertext)
        self._replaceContent(username, entry, plaintext, None)

    def _requireOwnFile(self, username: str, entryId: str) -> FileEntry:
        if self.vault is None:
            raise ValidationError("Encryption is not available.")
        entry = self.files.find(username, entryId)
        if entry is None or entry.mediaId is None:
            raise NotFoundError("File not found.")
        return entry

    def _replaceContent(self, username: str, entry: FileEntry, data: bytes, keyVersion: Optional[int]):
        newMediaId = self.content.put(username, entry.id, data, entry.contentType)
        self.files.upsert(username, FileEntry(entry.id, entry.parentId, entry.name, entry.description,
                                              entry.contentType, entry.size, entry.favorite,
                                              entry.dateModified, newMediaId, keyVersion))
        self._deleteQuietly(entry.mediaId)

    # RQ: every 180 days (NIST), or on demand -- generates a brand-new dataKey and re-encrypts every one of
    # this user's encrypted files under it. The passphrase itself is unchanged; see KeyService for changing
    # the passphrase instead (Case 1), which re-wraps the existing dataKey and never touches file content.
    def rotateEncryptionKey(self, username: str, symmetricKey: str):
        if self.vault is None:
            raise ValidationError("Encryption is not available.")
        self.vault.rotateKey(username, symmetricKey)
        self._reencryptAll(username, symmetricKey)

    # Case 1 of the key-reset routes: the current symmetric key IS known. Confirms it (and RQ4's email code),
    # moves the account onto `newKey`, and re-encrypts EVERY encrypted file so all of them are decryptable
    # with the new key alone. Returns the new key's one-time recovery (master) code.
    def resetKeyWithCurrentKey(self, username: str, confirmationCode: str, currentKey: str, newKey: str) -> str:
        if self.vault is None:
            raise ValidationError("Encryption is not available.")
        # Re-wraps the account secret under newKey (verifying currentKey), so the old files decrypt with
        # newKey below; then a fresh key record takes over and every file is re-encrypted onto it.
        self.vault.changePassphrase(username, confirmationCode, currentKey, newKey)
        self.vault.rotateKey(username, newKey)
        self._reencryptAll(username, newKey)
        return self.vault.generateRecoveryCode(username, newKey)

    # Case 2 of the key-reset routes: the current key is lost but the one-time recovery (master) code is
    # known. Same effect as Case 1 -- every encrypted file ends up under `newKey` -- and a NEW recovery code
    # replaces the used-up one.
    def resetKeyWithRecoveryCode(self, username: str, confirmationCode: str, recoveryCode: str, newKey: str) -> str:
        if self.vault is None:
            raise ValidationError("Encryption is not available.")
        self.vault.recoverWithRecoveryCode(username, confirmationCode, recoveryCode, newKey)
        self.vault.rotateKey(username, newKey)
        self._reencryptAll(username, newKey)
        return self.vault.generateRecoveryCode(username, newKey)

    # Files whose key version cannot be opened with `symmetricKey` (e.g. still under an old key orphaned by a
    # Case-3 reset) are left untouched -- they stay encrypted under their respective key.
    def _reencryptAll(self, username: str, symmetricKey: str):
        for entry in self.files.list(username):
            if entry.keyVersion is None:
                continue
            ciphertext = self.content.get(entry.mediaId)
            try:
                plaintext = self.vault.decryptContent(username, symmetricKey, entry.keyVersion, ciphertext)
            except CorruptedDataError:
                continue
            newVersion, newCiphertext = self.vault.encryptContent(username, symmetricKey, plaintext)
            newMediaId = self.content.put(username, entry.id, newCiphertext, entry.contentType)
            self.files.upsert(username, FileEntry(entry.id, entry.parentId, entry.name, entry.description,
                                                   entry.contentType, entry.size, entry.favorite,
                                                   entry.dateModified, newMediaId, newVersion))
            self._deleteQuietly(entry.mediaId)

    def _encryptIfRequested(self, username: str, symmetricKey: Optional[str], content: bytes,
                            encrypt: bool) -> Tuple[Optional[int], bytes]:
        if not encrypt:
            return None, content
        if self.vault is None:
            raise ValidationError("Encryption is not available.")
        return self.vault.encryptContent(username, symmetricKey or None, content)

    # Folders and files share one namespace inside a parent folder.
    def _requireNameFree(self, username: str, parentId: Optional[str], name: str, exceptId: Optional[str]):
        if self.folders.nameTaken(username, parentId, name, exceptId) or \
                self.files.nameTaken(username, parentId, name, exceptId):
            raise ConflictError(_NAME_TAKEN)

    def _requireRenameFree(self, username: str, parentId: Optional[str], oldName: str, newName: str, entryId: str):
        if newName.lower() != oldName.lower():
            self._requireNameFree(username, parentId, newName, exceptId=entryId)

    def _deleteQuietly(self, mediaId: str):
        try:
            self.content.delete(mediaId)
        except Exception:
            pass
