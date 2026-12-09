import { useCallback, useEffect, useRef, useState } from "react";
import type { Chat, ChatData, ChatSummary } from "../types";
import type { ChatsGateway } from "./ports";

// The "Recent" chats and which one is open. Signed in, the server keeps them; signed out, this browser does
// (the page passes the matching gateway). A chat is saved after every run, so closing or refreshing the page
// never loses it. Components call these actions and never touch the network or storage.
export function useChats(gateway: ChatsGateway, reportError: (message: string) => void) {
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  // Only the newest list request may update the screen (switching account quickly returns out of order).
  const latest = useRef(0);

  useEffect(() => {
    const request = ++latest.current;
    setChats([]);
    setActiveId(null);
    gateway.listChats().then(list => { if (request === latest.current) setChats(list); }).catch(() => {});
  }, [gateway]);

  const message = (failure: unknown, fallback: string) => failure instanceof Error ? failure.message : fallback;

  const upsert = useCallback((saved: ChatSummary) => {
    setChats(current => [saved, ...current.filter(chat => chat.id !== saved.id)]);
  }, []);

  return {
    chats,
    activeId,

    // Leaves the open chat; the next save starts a new one.
    startNew() { setActiveId(null); },

    // Saves the open chat, or creates it on the first save. Failing to save is reported but never blocks the app.
    async save(title: string, data: ChatData) {
      const id = activeId ?? crypto.randomUUID();
      setActiveId(id);
      try { upsert(await gateway.saveChat(id, title, data)); }
      catch (failure) { reportError(message(failure, "Could not save this chat.")); }
    },

    async open(id: string): Promise<Chat | null> {
      try {
        const chat = await gateway.getChat(id);
        setActiveId(id);
        return chat;
      } catch (failure) {
        reportError(message(failure, "Could not open this chat."));
        return null;
      }
    },

    async remove(id: string) {
      try {
        await gateway.deleteChat(id);
        setChats(current => current.filter(chat => chat.id !== id));
        if (activeId === id) setActiveId(null);
      } catch (failure) { reportError(message(failure, "Could not delete this chat.")); }
    },
  };
}

export type Chats = ReturnType<typeof useChats>;
