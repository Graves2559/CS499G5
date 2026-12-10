'''
Ports.py

The interfaces the use cases depend on. The infrastructure layer implements them (Postgres, MongoDB, in-memory
stores); the application layer never imports an implementation. Tests use small in-memory fakes.
'''
from typing import Any, Callable, List, Optional, Protocol, Tuple

from WI29_Server.domain.Chats import Chat
from WI29_Server.domain.Files import FileEntry, Folder


class Account(Protocol):
    def getUsername(self) -> str: ...

    def getEmail(self) -> str: ...

    def getEncryptChoice(self) -> bool: ...

    def getPhoneNumber(self) -> Optional[str]: ...

    def isOnHold(self) -> bool: ...


class Accounts(Protocol):
    '''What the sign-in use cases need from the accounts system (implemented by UserLogin's UserManager).'''

    def checkNewAccount(self, username: str, email: str) -> None:
        '''Raises ValidationError / ConflictError when the username or email cannot be used.'''

    def seedUser(self, username: str, email: str, password: str) -> None: ...

    def authenticateUser(self, identifier: str, password: str) -> Optional[Account]: ...

    def getUser(self, username: str) -> Optional[Account]: ...

    def setEncryptChoice(self, user: Account, encryptChoice: bool) -> None: ...

    # RQ1 (strict): stores a PENDING registration (not a real account yet) and returns the code to email.
    # Raises ValidationError/ConflictError exactly like the old instant registerUser did. `deliver(code)` sends
    # the code before anything is stored; if it raises, nothing is stored.
    def beginRegistration(self, username: str, email: str, password: str,
                          deliver: Optional[Callable[[str], None]] = None) -> str: ...

    # RQ1 (strict): confirms the code and creates the account for the first time. Raises ValidationError on a
    # wrong/expired code, or when there is no such pending registration.
    def completeRegistration(self, username: str, code: str) -> Account: ...

    # Returns (email, code) for a pending registration, to email a fresh code (e.g. "Resend code").
    # `deliver(email, code)` sends it before the new code is saved; if it raises, the old state is kept.
    def resendRegistrationCode(self, username: str,
                               deliver: Optional[Callable[[str, str], None]] = None) -> Tuple[str, str]: ...

    # RQ5/RQ8: sets up (or replaces) a user's security-question answers; verifies a set of candidate answers
    # (vacuously true if the user has none configured).
    def setupSecurityQuestions(self, user: Account, questionAnswers: dict) -> None: ...

    def verifySecurityAnswers(self, user: Account, candidateAnswers: dict) -> bool: ...

    def hasSecurityQuestions(self, user: Account) -> bool: ...

    # The configured question TEXTS only (never answers/hashes).
    def getSecurityQuestionTexts(self, user: Account) -> List[str]: ...

    # RQ6: True only if security questions are configured AND not locked out (< 10 wrong lifetime attempts).
    def hasUsableSecurityQuestions(self, user: Account) -> bool: ...

    # RQ6: binds a phone number as the fallback identity proof, returning the code to text to it.
    def requestPhoneVerification(self, user: Account, phoneNumber: str) -> str: ...

    def verifyPhoneNumber(self, user: Account, code: str) -> None: ...

    # RQ5/RQ6/RQ9/RQ12: re-sends a code to the already-bound phone number as a one-off identity proof.
    # Raises ValidationError if no phone number is bound.
    def requestPhoneIdentityCode(self, user: Account) -> str: ...

    # RQ5/RQ6: the shared identity-proof gate (security questions, falling back to phone). Raises
    # UnauthorizedError on a wrong answer/code, ValidationError when neither option is available.
    def verifyIdentity(self, user: Account, securityAnswers: Optional[dict] = None,
                       phoneCode: Optional[str] = None) -> None: ...

    def placeAccountOnHold(self, user: Account) -> None: ...

    def liftAccountHold(self, user: Account) -> None: ...

    # RQ3: looks up the account by username or email and emails it a reset code (via Optional[tuple] rather
    # than raising, so AuthService can stay silent about whether the identifier matched an account). Returns
    # None if it didn't.
    def requestPasswordReset(self, identifier: str) -> Optional[Tuple[Account, str]]: ...

    # RQ3: verifies the code and sets newPassword -- no current password needed, since this is specifically
    # the "I forgot my password" flow. Returns the username, so the caller can log every session out (RQ3:
    # a successful reset logs out everyone on the account). Raises ValidationError on a wrong/expired code,
    # or when identifier does not match an account (the same message either way -- RQ3 does not say accounts
    # must be enumerable, so this stays as silent about it as login already is).
    def resetPassword(self, identifier: str, code: str, newPassword: str) -> str: ...


class EmailSender(Protocol):
    '''Sends a single plain-text email. Implemented by ConsoleEmailSender (dev: prints instead of sending) and
    SmtpEmailSender (real SMTP).'''

    def send(self, to: str, subject: str, body: str) -> None: ...


class SmsSender(Protocol):
    '''Sends a single text message (RQ6 phone verification/identity codes). Implemented by ConsoleSmsSender
    (dev: prints instead of sending) -- a real provider (e.g. Twilio) is a drop-in replacement, mirroring
    EmailSender/SmtpEmailSender.'''

    def send(self, to: str, body: str) -> None: ...


class FolderRepository(Protocol):
    def ensureDefault(self, username: str, folder: Folder) -> None:
        '''Adds the folder if the user does not have one with this id yet.'''

    def list(self, username: str) -> List[Folder]: ...

    def find(self, username: str, folderId: str) -> Optional[Folder]: ...

    def add(self, username: str, folder: Folder) -> None:
        '''Raises ConflictError (duplicate id or name) or NotFoundError (parent folder missing).'''

    def update(self, username: str, folderId: str, name: str, description: str) -> None:
        '''Raises ConflictError on a duplicate name.'''

    def nameTaken(self, username: str, parentId: Optional[str], name: str, exceptId: Optional[str]) -> bool:
        '''Case-insensitive, among the folders directly inside parentId (None = top level).'''


class FileIndex(Protocol):
    def list(self, username: str) -> List[FileEntry]: ...

    def find(self, username: str, entryId: str) -> Optional[FileEntry]: ...

    def upsert(self, username: str, entry: FileEntry) -> None:
        '''Inserts the entry, or for an existing id replaces only its content fields (media id, type, size, date).
        Raises ConflictError (duplicate name) or NotFoundError (parent folder missing).'''

    def update(self, username: str, entryId: str, name: str, description: str,
               favorite: Optional[bool], dateModified: Optional[str]) -> None:
        '''favorite / dateModified of None mean "leave unchanged". Raises ConflictError on a duplicate name.'''

    def nameTaken(self, username: str, parentId: Optional[str], name: str, exceptId: Optional[str]) -> bool: ...

    def delete(self, username: str, entryId: str) -> None:
        '''Removes the index row; does nothing if the entry does not exist.'''


class ContentStore(Protocol):
    def put(self, username: str, entryId: str, content: bytes, contentType: str) -> str:
        '''Stores the bytes and returns their media id.'''

    def get(self, mediaId: str) -> bytes:
        '''Raises NotFoundError if the content is gone.'''

    def delete(self, mediaId: str) -> None: ...


class ChatRepository(Protocol):
    def list(self, username: str) -> List[Chat]:
        '''Every chat of the user without its data (an empty dict) -- use find to read one in full.'''

    def find(self, username: str, chatId: str) -> Optional[Chat]: ...

    def upsert(self, username: str, chat: Chat) -> None:
        '''Inserts the chat, or replaces the title, data and updatedAt of the one with this id.'''

    def delete(self, username: str, chatId: str) -> None:
        '''Does nothing if the chat does not exist.'''


class SessionStore(Protocol):
    def create(self, username: str) -> str:
        '''Returns a new unguessable session token.'''

    def username(self, token: Optional[str]) -> Optional[str]: ...

    def delete(self, token: Optional[str]) -> None: ...

    # RQ3: a password reset logs out every session for this account, not just the one making the request.
    def deleteAllForUser(self, username: str) -> None: ...


class AttemptLimiter(Protocol):
    def blocked(self, key: str) -> bool: ...

    def record(self, key: str) -> None: ...

    def reset(self, key: str) -> None: ...


class LoginLog(Protocol):
    def record(self, username: str, ip: str, success: bool) -> None: ...


class SymmetricKeyVault(Protocol):
    '''What FileService/KeyService need from a user's zero-knowledge symmetric-key encryption (implemented
    structurally by Security's EncryptionManager -- Security.application.KeyRecord.KeyRecord satisfies the
    `Any` return types here, but this context never imports that class directly, only through this port).'''

    def hasKey(self, username: str) -> bool: ...

    # True when encrypting content needs no symmetric key at all (a key exists and supports sealed
    # encryption); decrypting always needs the key.
    def canEncryptWithoutKey(self, username: str) -> bool: ...

    # Raises CommonErrors.Errors.ConflictError if the user already has a key.
    def createKey(self, username: str, passphrase: str) -> Any: ...

    # Returns (keyVersion, ciphertext). symmetricKey is only needed to create the account's first key (or on
    # a legacy record) -- pass None otherwise. Raises ValidationError when it is needed but missing.
    def encryptContent(self, username: str, symmetricKey: Optional[str], plaintext: bytes) -> Tuple[int, bytes]: ...

    # Raises CommonErrors.Errors.CorruptedDataError on a wrong symmetricKey or tampered/corrupted ciphertext.
    def decryptContent(self, username: str, symmetricKey: str, keyVersion: int, ciphertext: bytes) -> bytes: ...

    def rotateKey(self, username: str, symmetricKey: str) -> Any: ...

    # RQ4: must be requested and confirmed before any of the 3 reset cases below.
    def requestResetConfirmation(self, username: str) -> str: ...

    # Confirms a pending RQ4 code without performing any key operation -- used to gate lifting an account
    # hold (RQ5) and resetting security questions (RQ9), which need this same "bound email" proof but are
    # not themselves key operations. Raises ValidationError on a wrong/expired code.
    def confirmReset(self, username: str, code: str) -> Any: ...

    def changePassphrase(self, username: str, confirmationCode: str, oldPassphrase: str, newPassphrase: str) -> Any: ...

    def generateRecoveryCode(self, username: str, passphrase: str) -> str: ...

    def recoverWithRecoveryCode(self, username: str, confirmationCode: str, recoveryCode: str, newPassphrase: str) -> Any: ...

    # Caller must delete every one of this user's encrypted files BEFORE calling this.
    def wipeAndReprovision(self, username: str, confirmationCode: str, newPassphrase: str) -> Tuple[Any, str]: ...

    # Case 3 (know neither secret): provisions a new key, RETAINING the old records -- files already
    # encrypted stay encrypted under their respective old key. Returns (new record, new recovery code).
    def provisionNewKey(self, username: str, confirmationCode: str, newPassphrase: str) -> Tuple[Any, str]: ...
