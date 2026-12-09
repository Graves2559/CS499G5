import { Plus, Trash2 } from "lucide-react";
import type { Chats } from "../application/useChats";

// The "Recent" list: every saved chat, newest first. Opening one brings its input and results back.
export default function ChatSidebar({ chats, onNew, onOpen }: { chats: Chats; onNew: () => void; onOpen: (id: string) => void }) {
  return <aside className="sidebar" aria-label="Recent chats">
    <div className="sidebar-heading"><h2>Recent</h2><button className="pill" onClick={onNew}><Plus size={13} />New chat</button></div>
    {chats.chats.length === 0
      ? <p className="chat-empty">Your chats will appear here.</p>
      : <ul className="chat-list">{chats.chats.map(chat => <li key={chat.id} className={chat.id === chats.activeId ? "chat-item active" : "chat-item"}>
          <button className="chat-open" aria-current={chat.id === chats.activeId ? "true" : undefined} title={chat.title} onClick={() => onOpen(chat.id)}>{chat.title}</button>
          <button className="icon-button chat-delete" aria-label={`Delete chat ${chat.title}`} title="Delete chat" onClick={() => { void chats.remove(chat.id); }}><Trash2 size={14} /></button>
        </li>)}</ul>}
  </aside>;
}
