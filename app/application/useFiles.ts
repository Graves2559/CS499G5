import { useEffect, useState } from "react";
import type { FileEntry } from "../types";
import { DEFAULT_ENTRIES, uniqueName } from "../domain/files";
import type { FilesGateway } from "./ports";

// The user's folders and files. Signed in, the server keeps them (and this hook mirrors them); signed out,
// they are temporary and live only in this page. Components call these actions and never touch the network.
export function useFiles(gateway: FilesGateway, signedIn: boolean, reportError: (message: string) => void) {
  const [entries, setEntries] = useState<FileEntry[]>(DEFAULT_ENTRIES);
  const [hasSymmetricKey, setHasSymmetricKey] = useState<boolean | null>(null);
  // Held in memory only (never persisted) for the rest of this browser session once known, so encrypting or
  // decrypting a file after the first time does not ask for it again -- "easily encryptable, without
  // needing [to re-enter] an explicit encryption key" every time. Lost on refresh/sign-out, same as the
  // zero-knowledge design intends (the server never sees or stores it either).
  const [symmetricKey, setSymmetricKeyState] = useState<string | null>(null);

  useEffect(() => {
    if (!signedIn) { setEntries(DEFAULT_ENTRIES); setHasSymmetricKey(null); setSymmetricKeyState(null); return; }
    let cancelled = false;
    gateway.listEntries().then(list => { if (!cancelled) setEntries(list); }).catch(() => {});
    gateway.hasSymmetricKey().then(hasKey => { if (!cancelled) setHasSymmetricKey(hasKey); }).catch(() => {});
    return () => { cancelled = true; };
  }, [gateway, signedIn]);

  const message = (failure: unknown, fallback: string) => failure instanceof Error ? failure.message : fallback;

  // When signed in, the server keeps the file. If saving fails, the local copy is dropped and the error is shown.
  // An encrypted file stays encrypted when it is replaced: the key held this session is sent along (the server
  // refuses to overwrite an encrypted file without it, rather than silently storing it unencrypted).
  function saveToServer(id: string, parentId: string, name: string, content: Blob, removeOnFail: boolean) {
    if (!signedIn) return;
    gateway.putFile(id, parentId, name, content, keyForEntry(id)).catch(failure => {
      if (removeOnFail) setEntries(current => current.filter(entry => entry.id !== id));
      reportError(message(failure, "Could not save to the server."));
    });
  }

  function keyForEntry(id: string): string | undefined {
    return entries.find(entry => entry.id === id)?.encrypted ? symmetricKey ?? undefined : undefined;
  }

  function recordTextLocally(parentId: string, value: string, name = parentId === "input" ? "input.txt" : "summary.txt") {
    const id = `${parentId}-text`;
    const now = new Date().toISOString();
    setEntries(current => current.some(entry => entry.id === id)
      ? current.map(entry => entry.id === id ? { ...entry, text: value, dateModified: now } : entry)
      : [...current, { id, parentId, name, kind: "file", description: "", text: value, dateModified: now }]);
  }

  return {
    entries,
    signedIn,
    hasSymmetricKey,
    symmetricKey,

    // Returns the id of the saved entry (the existing one when this very file is already stored there).
    storeFile(parentId: string, file: File): string {
      const existing = entries.find(entry => entry.parentId === parentId && entry.file === file);
      if (existing) return existing.id;
      const id = crypto.randomUUID();
      const name = uniqueName(entries, parentId, file.name);
      setEntries(current => [...current, { id, parentId, name, kind: "file", description: "", file, dateModified: new Date().toISOString() }]);
      saveToServer(id, parentId, name, file, true);
      return id;
    },

    storeText(parentId: string, value: string) {
      recordTextLocally(parentId, value);
      const name = parentId === "input" ? "input.txt" : "summary.txt";
      saveToServer(`${parentId}-text`, parentId, name, new Blob([value], { type: "text/plain" }), false);
    },

    // Mirrors storeText's local bookkeeping only, for text the server already saved itself (e.g. the AI
    // process endpoint writes its own output file) -- calling storeText too would save it a second time.
    recordServerText(parentId: string, value: string, name?: string) {
      recordTextLocally(parentId, value, name);
    },

    // The actions below throw an Error with a message to show when the server refuses.
    async createFolder(parentId: string | null, name: string, description: string) {
      const id = crypto.randomUUID();
      if (signedIn) await gateway.createFolder({ id, parentId, name, description });
      setEntries(current => [...current, { id, parentId, name, kind: "folder", description }]);
    },

    async updateDetails(entry: FileEntry, name: string, description: string) {
      const protectedFolder = entry.id === "input" || entry.id === "output";
      if (signedIn) await gateway.updateEntry(entry.id, { name: protectedFolder ? undefined : name, description });
      setEntries(current => current.map(item => item.id !== entry.id ? item : {
        ...item,
        name: protectedFolder ? item.name : name,
        description,
        dateModified: item.kind === "file" && (item.name !== name || item.description !== description) ? new Date().toISOString() : item.dateModified,
      }));
    },

    async toggleFavorite(entry: FileEntry) {
      const favorite = !entry.favorite;
      if (signedIn) await gateway.updateEntry(entry.id, { favorite });
      setEntries(current => current.map(item => item.id === entry.id ? { ...item, favorite } : item));
    },

    // Files only -- folders (including Input, Output and Favorites) cannot be deleted.
    async deleteFile(entry: FileEntry) {
      if (signedIn) await gateway.deleteFile(entry.id);
      setEntries(current => current.filter(item => item.id !== entry.id));
    },

    // An encrypted file is always read back through the server with the key (decoded on the way out, and it
    // stays encrypted there) -- the copy this page may still hold from before it was encrypted is not used.
    async contentOf(entry: FileEntry, key = symmetricKey ?? undefined): Promise<Blob> {
      if (entry.encrypted) {
        if (!key) throw new Error("Enter your symmetric key to read this file.");
        return gateway.fileContent(entry.id, key);
      }
      return entry.file ?? (entry.text !== undefined ? new Blob([entry.text], { type: "text/plain" }) : gateway.fileContent(entry.id));
    },

    // The content exactly as stored, with NO decryption -- for an encrypted file this is the real AES-GCM
    // ciphertext, never the plaintext (even if this session's cached File object was uploaded before it was
    // encrypted -- that copy is stale plaintext and is deliberately never used here). Downloading always uses
    // this: the actual file on disk stays genuinely encrypted, whether or not anyone has ever entered the
    // key this session. Decrypt the file first (which does need the key) for a usable, decrypted download.
    async rawContentOf(entry: FileEntry): Promise<Blob> {
      if (entry.encrypted) return gateway.fileContent(entry.id);
      return entry.file ?? (entry.text !== undefined ? new Blob([entry.text], { type: "text/plain" }) : gateway.fileContent(entry.id));
    },

    // The key to send along when saving into this entry, if it is encrypted and the key is known this session.
    keyForEntry,

    // Whether the account has a symmetric key, asked of the server (the cached value can be unknown or stale).
    async checkSymmetricKey(): Promise<boolean> {
      const hasKey = await gateway.hasSymmetricKey();
      setHasSymmetricKey(hasKey);
      return hasKey;
    },

    // Signed-in only: encryption happens server-side against the file already saved there, sealed under the
    // account's stored public key -- no symmetric key needed. Only the very first encryption passes one (it
    // creates the account key), which is why the button for it must flip to "Reset key".
    async encryptFile(entry: FileEntry, symmetricKey?: string) {
      await gateway.encryptFile(entry.id, symmetricKey);
      setEntries(current => current.map(item => item.id === entry.id ? { ...item, encrypted: true } : item));
      setHasSymmetricKey(true);
      if (symmetricKey) setSymmetricKeyState(symmetricKey);
    },

    async decryptFile(entry: FileEntry, symmetricKey: string) {
      await gateway.decryptFile(entry.id, symmetricKey);
      setEntries(current => current.map(item => item.id === entry.id ? { ...item, encrypted: false } : item));
      setHasSymmetricKey(true);
      setSymmetricKeyState(symmetricKey);
    },

    // Only call this when hasSymmetricKey is false -- creating a key when one already exists throws.
    async createSymmetricKey(passphrase: string) {
      await gateway.createSymmetricKey(passphrase);
      setHasSymmetricKey(true);
      setSymmetricKeyState(passphrase);
    },

    // Remembers a symmetric key already proven correct (e.g. just entered once, or freshly reset), so later
    // encrypt/decrypt calls this session can skip asking for it again.
    rememberSymmetricKey(key: string) {
      setSymmetricKeyState(key);
    },

    forgetSymmetricKey() {
      setSymmetricKeyState(null);
    },
  };
}

export type Files = ReturnType<typeof useFiles>;
