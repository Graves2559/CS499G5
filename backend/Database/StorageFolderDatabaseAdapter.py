'''
StorageFolderDatabaseAdapter.py

Implements the FolderRepository port in the indexDB Postgres database (storage_folders table, see
Database/init/05-storage-folders-schema.sql).

A short-lived connection per operation keeps this safe under FastAPI's thread pool.
'''
from typing import List, Optional

import psycopg
from psycopg.errors import ForeignKeyViolation, UniqueViolation

from CommonErrors.Errors import ConflictError, NotFoundError
from WI29_Server.domain.Files import Folder


class StorageFolderDatabaseAdapter:
    def __init__(self, connectionString: str):
        self.connectionString = connectionString

    def _connect(self):
        return psycopg.connect(self.connectionString, autocommit=True)

    def ensureDefault(self, username: str, folder: Folder) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO storage_folders (folder_id, username, name, description) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (username, folder_id) DO NOTHING",
                (folder.id, username, folder.name, folder.description),
            )

    def list(self, username: str) -> List[Folder]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT folder_id, parent_folder_id, name, description FROM storage_folders WHERE username = %s",
                (username,),
            ).fetchall()
        return [Folder(*row) for row in rows]

    def find(self, username: str, folderId: str) -> Optional[Folder]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT folder_id, parent_folder_id, name, description FROM storage_folders "
                "WHERE username = %s AND folder_id = %s",
                (username, folderId),
            ).fetchone()
        return Folder(*row) if row else None

    def add(self, username: str, folder: Folder) -> None:
        with self._connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO storage_folders (folder_id, username, name, parent_folder_id, description) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (folder.id, username, folder.name, folder.parentId, folder.description),
                )
            except UniqueViolation:
                raise ConflictError("duplicate")
            except ForeignKeyViolation:
                raise NotFoundError("parent folder")

    def update(self, username: str, folderId: str, name: str, description: str) -> None:
        with self._connect() as conn:
            try:
                conn.execute(
                    "UPDATE storage_folders SET name = %s, description = %s WHERE username = %s AND folder_id = %s",
                    (name, description, username, folderId),
                )
            except UniqueViolation:
                raise ConflictError("duplicate")

    def nameTaken(self, username: str, parentId: Optional[str], name: str, exceptId: Optional[str]) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM storage_folders WHERE username = %s AND parent_folder_id IS NOT DISTINCT FROM %s "
                "AND lower(name) = lower(%s) AND folder_id IS DISTINCT FROM %s",
                (username, parentId, name, exceptId),
            ).fetchone()
        return row is not None
