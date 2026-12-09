import { useEffect, useRef, useState } from "react";
import {
  CHATS_FOLDER, FILE_SLOTS, NEW_CHAT_TITLE, byRecent, chatFileName, fileRefs, isBlank, newChat, parseStored, storedFileName, toStored,
  type Chat, type ChatSession, type FileSlot,
} from "../domain/chats";
import type { FilesGateway } from "./ports";

// The chat history: one entry per chat tab. The page owns the live, on-screen state of the active chat and hands it
// in whenever the active chat changes, so nothing is lost when switching. Actions that change the active chat return
// the session the page should now show (or null when nothing changes).
//
// Signed in, each chat is saved through the existing files API (the same one useFiles uses) into the user's "Chats"
// folder: one JSON file per chat, plus the image/PDF files. No new backend routes are needed. Signed out, chats
// are temporary and live only in this page, like the Files view. A chat is saved when Run is clicked.
export function useChats(gateway: FilesGateway, signedIn: boolean, reportError: (message: string) => void) {
  const [chats, setChats] = useState<Chat[]>(() => [newChat()]);
  const [activeId, setActiveId] = useState(() => chats[0]?.id ?? "");
  const folderReady = useRef(false);               // the "Chats" folder is known to exist on the server
  const saved = useRef(new Set<string>());         // chat ids that have a saved file on the server
  const uploaded = useRef(new Map<string, File>()); // file entry id -> the File already uploaded, to skip re-uploading

  useEffect(() => {
    if (!signedIn) return;
    let cancelled = false;
    (async () => {
      const entries = await gateway.listEntries();
      folderReady.current = entries.some(entry => entry.id === CHATS_FOLDER);
      const stored = entries.filter(entry => entry.kind === "file" && entry.parentId === CHATS_FOLDER && entry.name.endsWith(".json"));
      const loaded = await Promise.all(stored.map(async entry => {
        try { return parseStored(await (await gateway.fileContent(entry.id)).text()); } catch { return null; }
      }));
      if (cancelled) return;
      const found = loaded.filter((chat): chat is Chat => chat !== null);
      found.forEach(chat => saved.current.add(chat.id));
      setChats(current => [...current, ...found.filter(chat => !current.some(existing => existing.id === chat.id))]);
    })().catch(() => {});
    return () => { cancelled = true; };
  }, [gateway, signedIn]);

  const keep = (list: Chat[], current: ChatSession) => list.map(chat => chat.id === activeId ? { ...chat, session: current } : chat);

  async function persist(chat: Chat, deleted: boolean) {
    if (!signedIn) return;
    try {
      if (!folderReady.current) {
        // If the folder already exists the server refuses; that is fine.
        await gateway.createFolder({ id: CHATS_FOLDER, parentId: null, name: "Chats", description: "Saved chat history" }).catch(() => {});
      }
      if (!deleted) {
        const refs = fileRefs(chat.id, chat.session);
        for (const slot of FILE_SLOTS) {
          const file = chat.session[slot];
          const ref = refs[slot];
          if (!file || !ref || "sameAs" in ref || uploaded.current.get(ref.id) === file) continue;
          await gateway.putFile(ref.id, CHATS_FOLDER, storedFileName(chat.id, slot, file.name), file);
          uploaded.current.set(ref.id, file);
        }
      }
      // There is no delete route, so a deleted chat is saved again with deleted: true and is skipped when loading.
      await gateway.putFile(chat.id, CHATS_FOLDER, chatFileName(chat), new Blob([JSON.stringify(toStored(chat, deleted))], { type: "text/plain" }));
      folderReady.current = true;
      saved.current.add(chat.id);
    } catch (failure) {
      reportError(failure instanceof Error ? failure.message : "Could not save this chat.");
    }
  }

  // Downloads the images/PDFs of a chat that was loaded from the server.
  async function withFiles(chat: Chat): Promise<ChatSession> {
    const refs = chat.refs;
    if (!refs) return chat.session;
    const files: Partial<Record<FileSlot, File>> = {};
    for (const slot of FILE_SLOTS) {
      const ref = refs[slot];
      if (!ref || "sameAs" in ref) continue;
      files[slot] = new File([await gateway.fileContent(ref.id)], ref.name, { type: ref.type });
      uploaded.current.set(ref.id, files[slot]);
    }
    for (const slot of FILE_SLOTS) {
      const ref = refs[slot];
      if (ref && "sameAs" in ref) files[slot] = files[ref.sameAs];
    }
    return { ...chat.session, imageFile: files.imageFile ?? null, pdfFile: files.pdfFile ?? null, outputImage: files.outputImage ?? null, outputPdf: files.outputPdf ?? null };
  }

  return {
    chats: byRecent(chats),
    activeId,

    // Called after Run: stores the result, names the chat from its first input, moves it to the top and saves it.
    commit(current: ChatSession, title: string) {
      const active = chats.find(chat => chat.id === activeId);
      if (!active) return;
      const updated: Chat = {
        ...active, session: current, refs: undefined,
        title: active.title === NEW_CHAT_TITLE ? title : active.title,
        updatedAt: new Date().toISOString(),
      };
      setChats(list => list.map(chat => chat.id === activeId ? updated : chat));
      void persist(updated, false);
    },

    create(current: ChatSession): ChatSession | null {
      //if (isBlank(current)) return null;
      const fresh = newChat();
      setChats(list => [fresh, ...keep(list, current)]);
      setActiveId(fresh.id);
      return fresh.session;
    },

    // Async because a chat loaded from the server fetches its files the first time it is opened.
    async select(id: string, current: ChatSession): Promise<ChatSession | null> {
      const target = chats.find(chat => chat.id === id);
      if (!target || id === activeId) return null;
      setChats(list => keep(list, current));
      setActiveId(id);
      try {
        const session = await withFiles(target);
        setChats(list => list.map(chat => chat.id === id ? { ...chat, session, refs: undefined } : chat));
        return session;
      } catch {
        reportError("Could not open this chat's files.");
        return target.session;
      }
    },

    remove(id: string, current: ChatSession): ChatSession | null {
      const target = chats.find(chat => chat.id === id);
      if (target && saved.current.has(id)) void persist(target, true);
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

    // Signing out: the previous user's chats must not stay on screen (they stay saved on the server).
    reset(): ChatSession {
      const fresh = newChat();
      setChats([fresh]); setActiveId(fresh.id);
      folderReady.current = false; saved.current.clear(); uploaded.current.clear();
      return fresh.session;
    },
  };
}

export type Chats = ReturnType<typeof useChats>;