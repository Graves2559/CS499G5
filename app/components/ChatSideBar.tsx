import { MessageSquare, Plus, X } from "lucide-react";
import type { Chat } from "../domain/chats";
import "./ChatSidebar.css";

type ChatSidebarProps = {
  chats: Chat[];
  activeId: string;
  onNew: () => void;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
};

export default function ChatSidebar({ chats, activeId, onNew, onSelect, onDelete }: ChatSidebarProps) {
  return (<aside className="sidebar chat-sidebar" aria-label="Recent chats">
    <div className="sidebar-heading"><h2>Recent</h2><button className="pill" type="button" onClick={onNew}><Plus size={13} />New chat</button></div>
    <ul className="chat-list">
      {chats.map(chat => <li key={chat.id} className={`chat-item${chat.id === activeId ? " active" : ""}`}>
        <button className="chat-tab" type="button" aria-current={chat.id === activeId ? "true" : undefined} title={chat.title} onClick={() => onSelect(chat.id)}>
          <MessageSquare size={14} /><span>{chat.title}</span>
        </button>
        <button className="chat-delete" type="button" aria-label={`Delete chat: ${chat.title}`} title="Delete chat" onClick={() => onDelete(chat.id)}><X size={14} /></button>
      </li>)}
    </ul>
  </aside>);
}