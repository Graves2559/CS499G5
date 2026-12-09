'''
Chats.py

Domain model and rules for a user's saved chats (the "Recent" list): one chat is one run of the app -- its input,
the recognized text and the summary -- so it can be reopened later. Pure Python: no database or web framework.
'''
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict

from CommonErrors.Errors import PayloadTooLargeError, ValidationError

MAX_CHATS_PER_USER = 50
MAX_TITLE_LENGTH = 120
MAX_CHAT_BYTES = 512 * 1024

_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


@dataclass(frozen=True)
class Chat:
    id: str
    title: str
    createdAt: str
    updatedAt: str
    # Everything the client needs to show the chat again. The server treats it as an opaque JSON object.
    data: Dict[str, Any] = field(default_factory=dict)


def requireValidChatId(value: str):
    if not value or not _ID_PATTERN.match(value):
        raise ValidationError("Invalid chat id.")


def cleanTitle(title: str) -> str:
    cleaned = " ".join((title or "").split())[:MAX_TITLE_LENGTH]
    return cleaned or "Untitled chat"


def requireChatSize(data: Dict[str, Any]):
    if len(json.dumps(data).encode("utf-8")) > MAX_CHAT_BYTES:
        raise PayloadTooLargeError("This chat is too large to save.")
