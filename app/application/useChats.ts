import { useState } from "react";
import { NEW_CHAT_TITLE, byRecent, isBlank, newChat, type Chat, type ChatSession } from "../domain/chats";

// The "Recent" chats and which one is active. Kept only in memory for this browser tab -- persisting them to
// the server (so they survive a refresh or follow the account to another device) is a planned follow-up, not
// done yet. Components call these actions and never touch the network or storage.
export function useChats() {
  const [chats, setChats] = useState<Chat[]>(() => [newChat()]);
  const [activeId, setActiveId] = useState(() => chats[0]?.id ?? "");

  // Folds `current` (the screen's live state) back into the chat it belongs to before switching away from it.
  const keep = (list: Chat[], current: ChatSession) =>
    list.map(chat => chat.id === activeId ? { ...chat, session: current } : chat);

  return {
    chats: byRecent(chats),
    activeId,

    // Called after Run: stores the result, names the chat from its first input (once, the first time it
    // produces something), and moves it to the top.
    commit(current: ChatSession, title: string) {
      const active = chats.find(chat => chat.id === activeId);
      if (!active) return;
      const updated: Chat = {
        ...active, session: current,
        title: active.title === NEW_CHAT_TITLE ? title : active.title,
        updatedAt: new Date().toISOString(),
      };
      setChats(list => list.map(chat => chat.id === activeId ? updated : chat));
    },

    // Starts a fresh chat, unless the current one is still blank (no point in two blank chats at once).
    create(current: ChatSession): ChatSession | null {
      if (isBlank(current)) return null;
      const fresh = newChat(current.input, current.outputType);
      setChats(list => [fresh, ...keep(list, current)]);
      setActiveId(fresh.id);
      return fresh.session;
    },

    select(id: string, current: ChatSession): ChatSession | null {
      const target = chats.find(chat => chat.id === id);
      if (!target || id === activeId) return null;
      setChats(list => keep(list, current));
      setActiveId(id);
      return target.session;
    },

    // Removing the active chat switches to the next most recent one, starting a fresh chat if none are left.
    remove(id: string, current: ChatSession): ChatSession | null {
      const remaining = chats.filter(chat => chat.id !== id);
      if (remaining.length === 0) {
        const fresh = newChat();
        setChats([fresh]); setActiveId(fresh.id);
        return fresh.session;
      }
      setChats(keep(remaining, current));
      if (id !== activeId) return null;
      const next = byRecent(remaining)[0];
      setActiveId(next.id);
      return next.session;
    },

    reset(): ChatSession {
      const fresh = newChat();
      setChats([fresh]); setActiveId(fresh.id);
      return fresh.session;
    },
  };
}

export type Chats = ReturnType<typeof useChats>;
