'''
ChatService.py

Use cases for a user's saved chats: list, reopen, save (create or update) and delete. The rules live here (valid id,
title, size and a cap on how many chats a user keeps); where they are stored is hidden behind the ChatRepository port.
'''
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List

from CommonErrors.Errors import NotFoundError
from WI29_Server.application.Ports import ChatRepository
from WI29_Server.domain.Chats import MAX_CHATS_PER_USER, Chat, cleanTitle, requireChatSize, requireValidChatId


def _nowIso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ChatService:
    def __init__(self, chats: ChatRepository, now: Callable[[], str] = _nowIso):
        self.chats = chats
        self.now = now

    # Newest first; the chats' data is left out (use get to open one).
    def list(self, username: str) -> List[Chat]:
        return sorted(self.chats.list(username), key=lambda chat: chat.updatedAt, reverse=True)

    def get(self, username: str, chatId: str) -> Chat:
        requireValidChatId(chatId)
        chat = self.chats.find(username, chatId)
        if chat is None:
            raise NotFoundError("Chat not found.")
        return chat

    # Creates the chat, or replaces the title and data of an existing one (keeping when it was created).
    def save(self, username: str, chatId: str, title: str, data: Dict[str, Any]) -> Chat:
        requireValidChatId(chatId)
        requireChatSize(data)
        existing = self.chats.find(username, chatId)
        now = self.now()
        chat = Chat(chatId, cleanTitle(title), existing.createdAt if existing else now, now, data)
        self.chats.upsert(username, chat)
        self._dropOldest(username)
        return chat

    def delete(self, username: str, chatId: str):
        requireValidChatId(chatId)
        self.chats.delete(username, chatId)

    def _dropOldest(self, username: str):
        for chat in self.list(username)[MAX_CHATS_PER_USER:]:
            self.chats.delete(username, chat.id)
