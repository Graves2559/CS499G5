'''
ChatRoutes.py

HTTP routes for a signed-in user's saved chats (all need the session cookie):
    GET    /api/chats         the user's chats, newest first (id, title and dates only)
    GET    /api/chats/{id}    one chat in full
    PUT    /api/chats/{id}    {title, data}   creates the chat, or replaces an existing one
    DELETE /api/chats/{id}
'''
from typing import List

from fastapi import APIRouter, Depends

from WI29_Server.application.AuthService import AuthService
from WI29_Server.application.ChatService import ChatService
from WI29_Server.domain.Chats import Chat
from WI29_Server.interface.Schemas import ChatBody
from WI29_Server.interface.Session import makeCurrentUser


def chatToJson(chat: Chat, withData: bool = False) -> dict:
    summary = {"id": chat.id, "title": chat.title, "createdAt": chat.createdAt, "updatedAt": chat.updatedAt}
    return {**summary, "data": chat.data} if withData else summary


def buildChatRouter(auth: AuthService, chats: ChatService) -> APIRouter:
    router = APIRouter()
    currentUser = makeCurrentUser(auth)

    @router.get("/api/chats")
    def listChats(username: str = Depends(currentUser)) -> List[dict]:
        return [chatToJson(chat) for chat in chats.list(username)]

    @router.get("/api/chats/{chat_id}")
    def getChat(chat_id: str, username: str = Depends(currentUser)) -> dict:
        return chatToJson(chats.get(username, chat_id), withData=True)

    @router.put("/api/chats/{chat_id}")
    def saveChat(chat_id: str, body: ChatBody, username: str = Depends(currentUser)) -> dict:
        return chatToJson(chats.save(username, chat_id, body.title, body.data))

    @router.delete("/api/chats/{chat_id}")
    def deleteChat(chat_id: str, username: str = Depends(currentUser)):
        chats.delete(username, chat_id)
        return {"id": chat_id}

    return router
