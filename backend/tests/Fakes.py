'''
Fakes.py

Small in-memory implementations of the ports, so the use cases can be tested without Postgres, MongoDB or
Google.
'''
import itertools
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from CommonErrors.Errors import ConflictError, NotFoundError
from Security.domain.KeyRecord import KeyRecord, KeyStatus
from UserLogin.domain.User import User
from WI29_Server.domain.Chats import Chat
from WI29_Server.domain.Files import FileEntry, Folder


class FakeHasher:
    def __init__(self):
        self.verifyCalls = 0

    def hash(self, password: str) -> tuple:
        return b"salt", b"hash:" + password.encode()

    def verify(self, password: str, salt: bytes, digest: bytes) -> bool:
        self.verifyCalls += 1
        return digest == b"hash:" + password.encode()

    def digestWithSalt(self, value: str, salt: bytes) -> bytes:
        return b"hash:" + value.encode()


class FakeEmailSender:
    '''Records every send() instead of actually emailing anything. sent[-1].body holds the latest message, so
    tests can pull the verification code back out of it (e.g. via a regex) the same way a real inbox would.'''

    def __init__(self):
        self.sent: List[Tuple[str, str, str]] = []  # (to, subject, body), in send() order

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))


class FakeUsers:
    def __init__(self):
        self.users: Dict[str, User] = {}
        self.pending: Dict[str, User] = {}

    def get(self, username):
        return self.users.get(username)

    def findUsername(self, identifier):
        key = identifier.lower()
        for user in self.users.values():
            if (user.getEmail().lower() if "@" in key else user.getUsername().lower()) == key:
                return user.getUsername()
        return None

    def add(self, user):
        if self.findUsername(user.getUsername()) or self.findUsername(user.getEmail()):
            raise ConflictError("That username or email is already in use.")
        self.users[user.getUsername()] = user

    def update(self, username, email=None, encryptChoice=None, onHold=None):
        pass

    def syncPendingVerification(self, user):
        pass  # the User object already holds the pending state in memory; no separate persistence layer here

    def syncPhoneVerification(self, user):
        pass  # same reasoning as syncPendingVerification

    def updateSecurityQuestionAttempts(self, username, attempts):
        pass  # the User object already holds the counter in memory

    def addPendingRegistration(self, user):
        self.pending[user.getUsername()] = user  # overwrites any existing pending registration for this username

    def getPendingRegistration(self, username):
        return self.pending.get(username)

    def findPendingUsername(self, identifier):
        now = datetime.now(timezone.utc)
        key = identifier.lower()
        for user in self.pending.values():
            pending = user.getPendingVerification()
            if pending is None or pending[2] is None or pending[2] <= now:
                continue  # expired: free to claim again
            if (user.getEmail().lower() if "@" in key else user.getUsername().lower()) == key:
                return user.getUsername()
        return None

    def syncPendingRegistration(self, user):
        pass  # same in-memory object, same reasoning as syncPendingVerification

    def deletePendingRegistration(self, username):
        self.pending.pop(username, None)

    def replaceSecurityQuestions(self, username, questions, verifier):
        pass  # the User object already holds the hashes in memory; no separate persistence layer here

    def updatePassword(self, user):
        self.users[user.getUsername()] = user

    def delete(self, username):
        self.users.pop(username, None)


class FakeFolders:
    def __init__(self):
        self.rows: Dict[Tuple[str, str], Folder] = {}

    def ensureDefault(self, username, folder):
        self.rows.setdefault((username, folder.id), folder)

    def list(self, username) -> List[Folder]:
        return [f for (u, _), f in self.rows.items() if u == username]

    def find(self, username, folderId):
        return self.rows.get((username, folderId))

    def add(self, username, folder):
        if folder.parentId is not None and (username, folder.parentId) not in self.rows:
            raise NotFoundError("parent")
        if (username, folder.id) in self.rows:
            raise ConflictError("duplicate")
        self.rows[(username, folder.id)] = folder

    def update(self, username, folderId, name, description):
        old = self.rows[(username, folderId)]
        self.rows[(username, folderId)] = Folder(old.id, old.parentId, name, description)

    def nameTaken(self, username, parentId, name, exceptId):
        return any(u == username and f.parentId == parentId and f.name.lower() == name.lower() and f.id != exceptId
                   for (u, _), f in self.rows.items())


class FakeFileIndex:
    def __init__(self, folders: FakeFolders):
        self.folders = folders
        self.rows: Dict[Tuple[str, str], FileEntry] = {}
        self.failUpsertWith: Optional[Exception] = None

    def list(self, username):
        return [e for (u, _), e in self.rows.items() if u == username]

    def find(self, username, entryId):
        return self.rows.get((username, entryId))

    def upsert(self, username, entry):
        if self.failUpsertWith:
            raise self.failUpsertWith
        old = self.rows.get((username, entry.id))
        if old is None:
            if entry.parentId is not None and not self.folders.find(username, entry.parentId):
                raise NotFoundError("parent")
            self.rows[(username, entry.id)] = entry
        else:
            self.rows[(username, entry.id)] = FileEntry(old.id, old.parentId, old.name, old.description,
                                                        entry.contentType, entry.size, old.favorite,
                                                        entry.dateModified, entry.mediaId, entry.keyVersion)

    def update(self, username, entryId, name, description, favorite, dateModified):
        old = self.rows[(username, entryId)]
        self.rows[(username, entryId)] = FileEntry(
            old.id, old.parentId, name, description, old.contentType, old.size,
            old.favorite if favorite is None else favorite,
            old.dateModified if dateModified is None else dateModified, old.mediaId, old.keyVersion)

    def nameTaken(self, username, parentId, name, exceptId):
        return any(u == username and e.parentId == parentId and e.name.lower() == name.lower() and e.id != exceptId
                   for (u, _), e in self.rows.items())

    def delete(self, username, entryId):
        self.rows.pop((username, entryId), None)


class FakeContent:
    def __init__(self):
        self.blobs: Dict[str, bytes] = {}
        self._ids = itertools.count(1)

    def put(self, username, entryId, content, contentType):
        mediaId = f"m{next(self._ids)}"
        self.blobs[mediaId] = content
        return mediaId

    def get(self, mediaId):
        if mediaId not in self.blobs:
            raise NotFoundError("content")
        return self.blobs[mediaId]

    def delete(self, mediaId):
        self.blobs.pop(mediaId, None)


class FakeChats:
    def __init__(self):
        self.rows: Dict[Tuple[str, str], Chat] = {}

    def list(self, username):
        return [Chat(c.id, c.title, c.createdAt, c.updatedAt) for (u, _), c in self.rows.items() if u == username]

    def find(self, username, chatId):
        return self.rows.get((username, chatId))

    def upsert(self, username, chat):
        self.rows[(username, chat.id)] = chat

    def delete(self, username, chatId):
        self.rows.pop((username, chatId), None)


class FakeKeyRecords:
    def __init__(self):
        self.rows: Dict[Tuple[str, int], KeyRecord] = {}

    def add(self, keyRecord: KeyRecord):
        self.rows[(keyRecord.username, keyRecord.version)] = keyRecord

    def get(self, username, version):
        return self.rows.get((username, version))

    def getCurrent(self, username):
        for record in self.rows.values():
            if record.username == username and record.status == KeyStatus.ACTIVE:
                return record
        return None

    def getAll(self, username):
        return [record for record in self.rows.values() if record.username == username]

    def update(self, keyRecord: KeyRecord):
        self.rows[(keyRecord.username, keyRecord.version)] = keyRecord

    def deleteAll(self, username):
        self.rows = {key: record for key, record in self.rows.items() if record.username != username}


class Clock:
    def __init__(self, now: float = 1000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now
