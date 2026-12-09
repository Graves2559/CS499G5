'''
FileRoutes.py

HTTP routes for a signed-in user's folders and files (all need the session cookie):
    GET   /api/entries             folders and files (metadata only)
    POST  /api/folders             {id, parentId, name, description}
    PATCH /api/entries/{id}        {name?, description?, favorite?}   (favorite: files only)
    PUT   /api/files/{id}          multipart: parentId, name, description, file (create or replace)
    DELETE /api/files/{id}         deletes the file (files only -- folders cannot be deleted)
    GET   /api/files/{id}/content  the file content: with X-Symmetric-Key, the decrypted plaintext for an
                                   encrypted file; without it, the content exactly as stored (the real
                                   AES-GCM ciphertext if encrypted, so a plain download is the genuinely
                                   encrypted bytes, not a decrypted copy)
    POST  /api/files/{id}/encrypt  {symmetricKey}   encrypts this file's content in place
    POST  /api/files/{id}/decrypt  {symmetricKey}   decrypts this file's content in place
'''
from typing import List, Optional, Union
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Header, Response, UploadFile

from CommonErrors.Errors import UnauthorizedError
from WI29_Server.application.AuthService import AuthService
from WI29_Server.application.FileService import FileService
from WI29_Server.domain.Files import MAX_FILE_BYTES, FileEntry, Folder
from WI29_Server.interface.Schemas import EncryptFileBody, EntryPatch, FolderBody, RotateKeyBody
from WI29_Server.interface.Session import makeCurrentUser

SYMMETRIC_KEY_HEADER = "X-Symmetric-Key"


def entryToJson(entry: Union[Folder, FileEntry]) -> dict:
    if isinstance(entry, Folder):
        return {"id": entry.id, "parentId": entry.parentId, "name": entry.name, "kind": "folder",
                "description": entry.description}
    return {"id": entry.id, "parentId": entry.parentId, "name": entry.name, "kind": "file",
            "description": entry.description, "mimeType": entry.contentType, "size": entry.size,
            "favorite": entry.favorite, "dateModified": entry.dateModified, "encrypted": entry.keyVersion is not None}


def buildFileRouter(auth: AuthService, files: FileService) -> APIRouter:
    router = APIRouter()
    currentUser = makeCurrentUser(auth)

    # RQ12 (half hold): decrypting files is blocked while the account is on hold -- encrypting is still fine.
    def requireNotOnHold(username: str):
        account = auth.getUser(username)
        if account is not None and account.isOnHold():
            raise UnauthorizedError("This account is on hold. Decryption is blocked until the hold is lifted.")

    @router.get("/api/entries")
    def listEntries(username: str = Depends(currentUser)) -> List[dict]:
        return [entryToJson(entry) for entry in files.listEntries(username)]

    @router.post("/api/folders")
    def createFolder(body: FolderBody, username: str = Depends(currentUser)):
        files.createFolder(username, body.id, body.parentId, body.name, body.description)
        return {"id": body.id}

    @router.patch("/api/entries/{entry_id}")
    def updateEntry(entry_id: str, body: EntryPatch, username: str = Depends(currentUser)):
        files.updateEntry(username, entry_id, body.name, body.description, body.favorite)
        return {"id": entry_id}

    # symmetricKey, when given (encryption is opt-in per upload), encrypts the content at rest.
    @router.put("/api/files/{entry_id}")
    def putFile(entry_id: str, parentId: str = Form(...), name: str = Form(...), description: str = Form(""),
                file: UploadFile = File(...), symmetricKey: Optional[str] = Form(None),
                username: str = Depends(currentUser)):
        content = file.file.read(MAX_FILE_BYTES + 1)  # one byte over the limit is enough to reject it
        size, contentType = files.putFile(username, entry_id, parentId, name, description, content, symmetricKey)
        return {"id": entry_id, "size": size, "mimeType": contentType}

    # Deletes a file and its content. Folders (including Input, Output and Favorites) cannot be deleted.
    @router.delete("/api/files/{entry_id}")
    def deleteFile(entry_id: str, username: str = Depends(currentUser)):
        files.deleteFile(username, entry_id)
        return {"id": entry_id}

    # The symmetric key travels as a header, never a query parameter (query strings end up in server/proxy
    # logs). Optional: without it, an encrypted file's content comes back exactly as stored -- the real
    # ciphertext, not a decrypted copy (see FileService.getContent) -- which is what a plain download gets.
    @router.get("/api/files/{entry_id}/content")
    def getContent(entry_id: str, username: str = Depends(currentUser),
                   symmetricKey: Optional[str] = Header(None, alias=SYMMETRIC_KEY_HEADER)):
        if symmetricKey:
            requireNotOnHold(username)
        content, contentType, name = files.getContent(username, entry_id, symmetricKey)
        return Response(content, media_type=contentType, headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        })

    # Encrypting needs no key once the account has one (each file's dataKey is sealed under the account's
    # stored public key); the key in the body is only needed the very first time, to create the account key
    # (it is generated client-side and shown to the user once). Rejected (ValidationError) if the file is
    # already encrypted. Not blocked by an account hold -- RQ12: "even when placed on hold, encrypting files
    # are still fine."
    @router.post("/api/files/{entry_id}/encrypt")
    def encryptFile(entry_id: str, body: EncryptFileBody, username: str = Depends(currentUser)):
        files.encryptFile(username, entry_id, body.symmetricKey)
        return {"id": entry_id, "encrypted": True}

    # Rejected (ValidationError) if the file is not encrypted, CorruptedDataError on the wrong symmetricKey.
    # RQ12: blocked while the account is on hold, same as reading encrypted content above.
    @router.post("/api/files/{entry_id}/decrypt")
    def decryptFile(entry_id: str, body: RotateKeyBody, username: str = Depends(currentUser)):
        requireNotOnHold(username)
        files.decryptFile(username, entry_id, body.symmetricKey)
        return {"id": entry_id, "encrypted": False}

    return router
