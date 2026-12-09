'''
PostgresChatRepository.py

Implements the ChatRepository port in the indexDB Postgres database (the chats table). The table is created on
first use, so a database that was initialised before chats existed picks it up without being recreated.

A short-lived connection per operation keeps this safe under FastAPI's thread pool.
'''
from typing import List, Optional

import psycopg
from psycopg.types.json import Jsonb

from WI29_Server.domain.Chats import Chat

_SCHEMA = """
    CREATE TABLE IF NOT EXISTS chats (
        username   TEXT NOT NULL,
        chat_id    TEXT NOT NULL,
        title      TEXT NOT NULL,
        data       JSONB NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (username, chat_id)
    )
"""


class PostgresChatRepository:
    def __init__(self, conninfo: str):
        self.conninfo = conninfo
        self._ready = False

    def _connect(self):
        conn = psycopg.connect(self.conninfo, autocommit=True)
        if not self._ready:
            try:
                conn.execute(_SCHEMA)
            except Exception:
                conn.close()
                raise
            self._ready = True
        return conn

    def list(self, username: str) -> List[Chat]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT chat_id, title, created_at, updated_at FROM chats WHERE username = %s", (username,),
            ).fetchall()
        return [Chat(*row) for row in rows]

    def find(self, username: str, chatId: str) -> Optional[Chat]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT chat_id, title, created_at, updated_at, data FROM chats WHERE username = %s AND chat_id = %s",
                (username, chatId),
            ).fetchone()
        return Chat(*row) if row else None

    def upsert(self, username: str, chat: Chat) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO chats (username, chat_id, title, data, created_at, updated_at) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (username, chat_id) DO UPDATE "
                "SET title = EXCLUDED.title, data = EXCLUDED.data, updated_at = EXCLUDED.updated_at",
                (username, chat.id, chat.title, Jsonb(chat.data), chat.createdAt, chat.updatedAt),
            )

    def delete(self, username: str, chatId: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM chats WHERE username = %s AND chat_id = %s", (username, chatId))
