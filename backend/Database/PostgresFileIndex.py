'''
PostgresFileIndex.py

Implements the FileIndex port in the indexDB Postgres database (index_entries table, see
Database/init/04-journal-db-schema.sql). Only metadata lives here; the file content is in MongoDB and linked
by index_entries.media_id.

A short-lived connection per operation keeps this safe under FastAPI's thread pool.
'''
from typing import List, Optional

import psycopg
from psycopg.errors import ForeignKeyViolation, UniqueViolation

from CommonErrors.Errors import ConflictError, NotFoundError
from WI29_Server.domain.Files import FileEntry


class PostgresFileIndex:
    _COLUMNS = ("entry_id, parent_folder_id, name, description, content_type, size_bytes, is_favorite, "
                "date_modified, media_id, key_version")

    def __init__(self, connectionString: str):
        self.connectionString = connectionString

    def _connect(self):
        return psycopg.connect(self.connectionString, autocommit=True)

    def list(self, username: str) -> List[FileEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {self._COLUMNS} FROM index_entries WHERE username = %s", (username,)
            ).fetchall()
        return [FileEntry(*row) for row in rows]

    def find(self, username: str, entryId: str) -> Optional[FileEntry]:
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {self._COLUMNS} FROM index_entries WHERE username = %s AND entry_id = %s",
                (username, entryId),
            ).fetchone()
        return FileEntry(*row) if row else None

    def upsert(self, username: str, entry: FileEntry) -> None:
        with self._connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO index_entries (entry_id, username, name, parent_folder_id, description, "
                    "media_id, content_type, size_bytes, date_modified, key_version) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (username, entry_id) DO UPDATE SET media_id = EXCLUDED.media_id, "
                    "content_type = EXCLUDED.content_type, size_bytes = EXCLUDED.size_bytes, "
                    "date_modified = EXCLUDED.date_modified, key_version = EXCLUDED.key_version",
                    (entry.id, username, entry.name, entry.parentId, entry.description, entry.mediaId,
                     entry.contentType, entry.size, entry.dateModified, entry.keyVersion),
                )
            except UniqueViolation:
                raise ConflictError("duplicate")
            except ForeignKeyViolation:
                raise NotFoundError("parent folder")

    def update(self, username: str, entryId: str, name: str, description: str,
               favorite: Optional[bool], dateModified: Optional[str]) -> None:
        with self._connect() as conn:
            try:
                conn.execute(
                    "UPDATE index_entries SET name = %s, description = %s, "
                    "is_favorite = COALESCE(%s::boolean, is_favorite), date_modified = COALESCE(%s::text, date_modified) "
                    "WHERE username = %s AND entry_id = %s",
                    (name, description, favorite, dateModified, username, entryId),
                )
            except UniqueViolation:
                raise ConflictError("duplicate")

    def nameTaken(self, username: str, parentId: Optional[str], name: str, exceptId: Optional[str]) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM index_entries WHERE username = %s AND parent_folder_id IS NOT DISTINCT FROM %s "
                "AND lower(name) = lower(%s) AND entry_id IS DISTINCT FROM %s",
                (username, parentId, name, exceptId),
            ).fetchone()
        return row is not None
