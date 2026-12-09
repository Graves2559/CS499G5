// Infrastructure: the chats of someone who is not signed in. They are kept in this browser (localStorage), so a
// refresh does not lose them; signed in, the server keeps them instead (see api.ts).
import type { ChatsGateway } from "../application/ports";
import type { Chat } from "../types";

const STORAGE_KEY = "closedai.guestChats";
const MAX_CHATS = 50;

function load(): Chat[] {
  try {
    const stored = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "[]");
    return Array.isArray(stored) ? stored : [];
  } catch { return []; }
}

function store(chats: Chat[]) {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(chats)); }
  catch { throw new Error("This browser has no room left to save the chat."); }
}

export const guestChats: ChatsGateway = {
  async listChats() {
    return load().map(({ id, title, createdAt, updatedAt }) => ({ id, title, createdAt, updatedAt }))
      .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
  },
  async getChat(id) {
    const chat = load().find(item => item.id === id);
    if (!chat) throw new Error("Chat not found.");
    return chat;
  },
  async saveChat(id, title, data) {
    const chats = load();
    const now = new Date().toISOString();
    const existing = chats.find(item => item.id === id);
    const chat: Chat = { id, title: title.trim().slice(0, 120) || "Untitled chat", createdAt: existing?.createdAt ?? now, updatedAt: now, data };
    const kept = [chat, ...chats.filter(item => item.id !== id)].slice(0, MAX_CHATS);
    store(kept);
    return { id: chat.id, title: chat.title, createdAt: chat.createdAt, updatedAt: chat.updatedAt };
  },
  async deleteChat(id) { store(load().filter(item => item.id !== id)); },
};
