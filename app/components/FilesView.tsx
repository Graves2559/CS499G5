import { useEffect, useRef, useState } from "react";
import { Plus, X, FileText, Download, Folder, FolderPlus, LockKeyhole, MoreHorizontal, Pencil, ChevronRight, ArrowLeft, Star, ArrowUp, ArrowDown, Trash2, UnlockKeyhole } from "lucide-react";
import type { FileEntry } from "../types";
import type { Files } from "../application/useFiles";
import { FAVORITES_FOLDER, FAVORITES_ID, bytesOf, formatBytes, itemsIn, nameProblem, sortEntries, typeLabel, type SortMetric } from "../domain/files";
import { generateSymmetricKey } from "../domain/symmetricKey";
import { saveDownload } from "../infrastructure/download";

export default function FilesView({ files }: { files: Files }) {
  const { entries, signedIn } = files;
  const [folderId, setFolderId] = useState<string | null>(null);
  const [sortMetric, setSortMetric] = useState<SortMetric>("name");
  const [descending, setDescending] = useState(false);
  const [menu, setMenu] = useState<{ id: string; x: number; y: number } | null>(null);
  const [editId, setEditId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [keyAction, setKeyAction] = useState<{ entry: FileEntry; mode: "encrypt" | "decrypt" } | null>(null);
  const [keyValue, setKeyValue] = useState("");
  const [keyError, setKeyError] = useState("");
  const editorDialog = useRef<HTMLDialogElement>(null);
  const keyDialog = useRef<HTMLDialogElement>(null);
  const [newKey, setNewKey] = useState("");
  const [newKeySaved, setNewKeySaved] = useState(false);
  const [newKeyNotice, setNewKeyNotice] = useState("");
  const newKeyDialog = useRef<HTMLDialogElement>(null);
  const contextMenu = useRef<HTMLDivElement>(null);
  const menuTrigger = useRef<HTMLElement | null>(null);
  const withFavorites = [FAVORITES_FOLDER, ...entries];
  const inFavorites = folderId === FAVORITES_ID;
  const currentFolder = withFavorites.find(entry => entry.id === folderId);
  const menuEntry = withFavorites.find(entry => entry.id === menu?.id);
  const editingEntry = entries.find(entry => entry.id === editId);
  const protectedFolder = editId === "input" || editId === "output";
  const listed = inFavorites ? itemsIn(entries, FAVORITES_ID) : withFavorites.filter(entry => entry.parentId === folderId);
  const visibleEntries = sortEntries(listed, sortMetric, descending);
  const ancestors: FileEntry[] = [];
  let parent = currentFolder;
  while (parent) { ancestors.unshift(parent); parent = withFavorites.find(entry => entry.id === parent?.parentId); }

  useEffect(() => {
    if (!menu) return;
    contextMenu.current?.querySelector<HTMLButtonElement>("button")?.focus();
    const close = (event: PointerEvent) => { if (!contextMenu.current?.contains(event.target as Node)) setMenu(null); };
    document.addEventListener("pointerdown", close);
    const onResize = () => setMenu(null);
    window.addEventListener("resize", onResize);
    return () => { document.removeEventListener("pointerdown", close); window.removeEventListener("resize", onResize); };
  }, [menu]);

  function openMenu(entry: FileEntry, x: number, y: number, trigger: HTMLElement) {
    menuTrigger.current = trigger;
    setMenu({ id: entry.id, x: Math.max(8, Math.min(x, window.innerWidth - 220)), y: Math.max(8, Math.min(y, window.innerHeight - 160)) });
  }
  function edit(entry?: FileEntry) {
    setMenu(null); setEditId(entry?.id ?? null); setName(entry?.name ?? ""); setDescription(entry?.description ?? ""); setError("");
    editorDialog.current?.showModal();
  }
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleanName = name.trim();
    const problem = nameProblem(entries, editingEntry ? editingEntry.parentId : folderId, editId, cleanName);
    if (problem) { setError(problem); return; }
    try {
      if (editingEntry) await files.updateDetails(editingEntry, cleanName, description);
      else await files.createFolder(folderId, cleanName, description);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Could not save to the server."); return; }
    editorDialog.current?.close();
  }
  async function toggleFavorite(entry: FileEntry) {
    setMenu(null); setNotice("");
    try { await files.toggleFavorite(entry); }
    catch (failure) { setNotice(failure instanceof Error ? failure.message : "Could not update the favorite."); }
  }
  function modifiedText(entry: FileEntry) {
    return entry.dateModified ? `Modified ${new Date(entry.dateModified).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}` : "";
  }
  async function remove(entry: FileEntry) {
    setMenu(null); setNotice("");
    try { await files.deleteFile(entry); }
    catch (failure) { setNotice(failure instanceof Error ? failure.message : "Could not delete this file."); }
  }
  // Downloading NEVER decrypts: it always gets the file exactly as stored, so an encrypted file downloads as
  // its real ciphertext (proving it is genuinely encrypted), never a silently-decrypted copy. Use Decrypt
  // first (which does need the key) to get a usable, decrypted download instead.
  async function download(entry: FileEntry) {
    setMenu(null); setNotice("");
    try { saveDownload(await files.rawContentOf(entry), entry.name); }
    catch (failure) { setNotice(failure instanceof Error ? failure.message : "Could not download this file."); }
  }
  function showNewKey(key: string) {
    setNewKey(key); setNewKeySaved(false); setNewKeyNotice("");
    newKeyDialog.current?.showModal();
  }
  async function copyNewKey() {
    try { await navigator.clipboard.writeText(newKey); setNewKeyNotice("Copied. Save it somewhere safe."); }
    catch { setNewKeyNotice("Select the key and copy it manually."); }
  }
  // Encrypting NEVER asks for the key. The very first encryption creates the account key (generated here)
  // and shows it to the user once -- it is never stored anywhere else and the user needs it to decrypt.
  // After that the server seals each file under the account's stored public key, so no secret is involved.
  // Decrypting always requires typing the key in explicitly -- the prompt starts empty every time, even if a
  // key is already cached for the session.
  async function startKeyAction(entry: FileEntry, mode: "encrypt" | "decrypt") {
    setMenu(null);
    if (mode === "decrypt") {
      setKeyValue(""); setKeyError(""); setKeyAction({ entry, mode });
      keyDialog.current?.showModal();
      return;
    }
    setNotice("");
    let hasKey = files.hasSymmetricKey;
    if (hasKey === null) {
      try { hasKey = await files.checkSymmetricKey(); }
      catch { setNotice("Could not check your encryption key. Please try again."); return; }
    }
    const firstKey = hasKey ? undefined : generateSymmetricKey();
    try {
      await files.encryptFile(entry, firstKey);
      if (firstKey) showNewKey(firstKey);
    } catch (failure) {
      // One legacy case only: a key from before one-click encryption. Entering it once upgrades the
      // account server-side, and encrypting never asks again (on any device or session).
      if (failure instanceof Error && failure.message === "Enter your symmetric key.") {
        setKeyValue(""); setKeyError(""); setKeyAction({ entry, mode: "encrypt" });
        keyDialog.current?.showModal();
        return;
      }
      setNotice(failure instanceof Error ? failure.message : "Could not encrypt this file.");
    }
  }
  async function submitKey(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!keyAction) return;
    if (!keyValue.trim()) { setKeyError("Enter your symmetric key."); return; }
    try {
      if (keyAction.mode === "encrypt") await files.encryptFile(keyAction.entry, keyValue);
      else await files.decryptFile(keyAction.entry, keyValue);
      keyDialog.current?.close();
    } catch (failure) {
      setKeyError(failure instanceof Error ? failure.message : "Could not update encryption for this file.");
    }
  }
  function fileSize(entry: FileEntry) {
    return entry.kind === "folder" ? `${itemsIn(entries, entry.id).length} items` : formatBytes(bytesOf(entry));
  }
  const fileType = typeLabel;

  return <section className="files-view" aria-label="Files browser">
    <header className="files-heading"><h1>Files</h1><button className="pill primary-pill" disabled={inFavorites} title={inFavorites ? "Folders cannot be created in Favorites" : undefined} onClick={() => edit()}><FolderPlus size={17} />New folder</button></header>
    <div className="files-toolbar"><nav aria-label="Folder path"><button onClick={() => { setFolderId(null); setMenu(null); }}>Files</button>{ancestors.map(folder => <span key={folder.id}><ChevronRight size={14} /><button onClick={() => { setFolderId(folder.id); setMenu(null); }}>{folder.name}</button></span>)}</nav>
      <div className="sort-controls"><label htmlFor="files-sort">Sort by</label>
        <select id="files-sort" value={sortMetric} onChange={e => setSortMetric(e.target.value as SortMetric)}><option value="name">Name</option><option value="date">Date modified</option><option value="favorite">Favorite</option></select>
        <button className="icon-button" aria-label={descending ? "Sorted descending. Switch to ascending" : "Sorted ascending. Switch to descending"} title={descending ? "Descending" : "Ascending"} onClick={() => setDescending(current => !current)}>{descending ? <ArrowDown size={16} /> : <ArrowUp size={16} />}</button></div>
      {folderId && <button className="pill" onClick={() => { setFolderId(currentFolder?.parentId ?? null); setMenu(null); }}><ArrowLeft size={14} />Back</button>}</div>
    <div className="file-list" onScroll={() => setMenu(null)}>
      <div className="file-list-head"><span>Name</span><span>Type</span><span>Size / items</span><span /></div>
      {visibleEntries.map(entry => <div key={entry.id} className="file-row" onContextMenu={e => { e.preventDefault(); openMenu(entry, e.clientX, e.clientY, e.currentTarget.querySelector<HTMLButtonElement>(".file-name")!); }}>
        <button className="file-name" onClick={() => entry.kind === "folder" ? (setFolderId(entry.id), setMenu(null)) : edit(entry)}>{entry.kind === "folder" ? (entry.id === FAVORITES_ID ? <Star size={24} /> : <Folder size={24} />) : <FileText size={22} />}<span><strong>{entry.name}{entry.favorite && <Star className="fav-star" size={14} fill="currentColor" aria-label="Favorite" />}</strong>{entry.description && <small>{entry.description}</small>}{entry.kind === "file" && modifiedText(entry) && <small>{modifiedText(entry)}</small>}</span></button>
        <span className="file-type">{fileType(entry)}</span><span className="file-size">{fileSize(entry)}</span>
        <button className="icon-button" aria-label={`Actions for ${entry.name}`} aria-haspopup="menu" onClick={e => { const rect = e.currentTarget.getBoundingClientRect(); openMenu(entry, rect.right - 200, rect.bottom + 4, e.currentTarget); }}><MoreHorizontal size={20} /></button>
      </div>)}
      {!visibleEntries.length && <div className="files-empty"><Folder size={38} strokeWidth={1.2} /><h3>This folder is empty</h3><p>{inFavorites ? "Open a file's ••• menu and choose Add to favorites." : folderId === "input" ? "Uploaded images, PDFs, and submitted text appear here." : folderId === "output" ? "Run an input to save its result here." : "Create a folder to start organizing."}</p>{!inFavorites && <button className="pill" onClick={() => edit()}><Plus size={15} />New folder</button>}</div>}
    </div>
    <p className="files-footnote">Right-click an item or use its ••• menu to edit details. {signedIn ? "Files and folders are saved to your account." : "Files and folders are temporary and clear on refresh. Sign in to save them."}</p>
    {notice && <p className="upload-error" role="alert">{notice}</p>}
    {menu && menuEntry && <div className="file-context-menu" role="menu" aria-label={`Actions for ${menuEntry.name}`} ref={contextMenu} style={{ left: menu.x, top: menu.y }} onKeyDown={e => {
      const buttons = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>("button"));
      const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
      if (e.key === "Escape") { setMenu(null); menuTrigger.current?.focus(); }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); buttons[(index + (e.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length]?.focus(); }
      if (e.key === "Tab") setMenu(null);
    }}>
      {menuEntry.kind === "folder" && <button role="menuitem" onClick={() => { setFolderId(menuEntry.id); setMenu(null); }}><Folder size={16} />Open folder</button>}
      {menuEntry.id !== FAVORITES_ID && <button role="menuitem" onClick={() => edit(menuEntry)}><Pencil size={16} />Edit details</button>}
      {menuEntry.kind === "file" && <button role="menuitem" onClick={() => toggleFavorite(menuEntry)}><Star size={16} fill={menuEntry.favorite ? "currentColor" : "none"} />{menuEntry.favorite ? "Remove from favorites" : "Add to favorites"}</button>}
      {menuEntry.kind === "file" && <button role="menuitem" onClick={() => download(menuEntry)}><Download size={16} />Download</button>}
      {menuEntry.kind === "file" && signedIn && (menuEntry.encrypted
        ? <button role="menuitem" onClick={() => startKeyAction(menuEntry, "decrypt")}><UnlockKeyhole size={16} />Decrypt</button>
        : <button role="menuitem" onClick={() => startKeyAction(menuEntry, "encrypt")}><LockKeyhole size={16} />Encrypt</button>)}
      {menuEntry.kind === "file" && <button role="menuitem" onClick={() => { void remove(menuEntry); }}><Trash2 size={16} />Delete</button>}
    </div>}
    <dialog ref={editorDialog} className="auth-dialog file-editor" aria-labelledby="file-editor-title" onCancel={() => setError("")}>
      <button className="close-dialog" aria-label="Close file details" onClick={() => editorDialog.current?.close()}><X size={20} /></button>
      <h2 id="file-editor-title">{editId ? "Edit details" : "New folder"}</h2>
      <form onSubmit={submit}><label htmlFor="entry-name">Name</label><input id="entry-name" autoFocus value={name} maxLength={120} readOnly={protectedFolder} onChange={e => setName(e.target.value)} required />{protectedFolder && <p className="muted-copy">The Input and Output folder names are fixed.</p>}<label htmlFor="entry-description">Description <span className="optional-label">(optional)</span></label><textarea id="entry-description" value={description} maxLength={300} onChange={e => setDescription(e.target.value)} />{error && <p className="upload-error" role="alert">{error}</p>}<div className="dialog-actions"><button className="pill" type="button" onClick={() => editorDialog.current?.close()}>Cancel</button><button className="run-button" type="submit">{editId ? "Save changes" : "Create folder"}</button></div></form>
    </dialog>
    <dialog ref={keyDialog} className="auth-dialog file-editor" aria-labelledby="file-key-title" onClose={() => { setKeyAction(null); setKeyValue(""); setKeyError(""); }}>
      <button className="close-dialog" aria-label="Close" onClick={() => keyDialog.current?.close()}><X size={20} /></button>
      <h2 id="file-key-title">{keyAction?.mode === "encrypt" ? "Enter your key once to upgrade" : "Decrypt this file"}</h2>
      <form onSubmit={submitKey}>
        <label htmlFor="file-key-value">Symmetric key</label>
        <input id="file-key-value" type="password" autoComplete="off" value={keyValue} onChange={e => { setKeyValue(e.target.value); setKeyError(""); }} required />
        {keyAction?.mode === "encrypt" && <p className="muted-copy">Your key was created before one-click encryption. Enter it once to upgrade your account -- encrypting will never ask for it again.</p>}
        {keyError && <p className="upload-error" role="alert">{keyError}</p>}
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => keyDialog.current?.close()}>Cancel</button><button className="run-button" type="submit">{keyAction?.mode === "encrypt" ? "Encrypt" : "Decrypt"}</button></div>
      </form>
    </dialog>
    <dialog ref={newKeyDialog} className="auth-dialog key-dialog" aria-labelledby="new-key-title" onCancel={e => { if (!newKeySaved) e.preventDefault(); }} onClose={() => { setNewKey(""); setNewKeySaved(false); setNewKeyNotice(""); }}>
      <h2 id="new-key-title">Your symmetric key</h2>
      <p>Your file is encrypted. This is your account's symmetric key, created just now -- it is never stored on the server and cannot be recovered if lost.</p>
      <p className="key-warning">Copy and save your key now. You need it to decrypt your files after this session, and it cannot be shown again.</p>
      <label htmlFor="new-symmetric-key">Symmetric key</label>
      <div className="key-copy-row">
        <textarea id="new-symmetric-key" className="key-value" value={newKey} readOnly rows={3} spellCheck={false} />
        <button className="pill" type="button" onClick={copyNewKey}>Copy key</button>
      </div>
      {newKeyNotice && <p className="muted-copy" role="status">{newKeyNotice}</p>}
      <label className="key-confirmation"><input type="checkbox" checked={newKeySaved} onChange={e => setNewKeySaved(e.target.checked)} />I have copied and saved my key.</label>
      <div className="dialog-actions"><button className="run-button" type="button" disabled={!newKeySaved} onClick={() => newKeyDialog.current?.close()}>Done</button></div>
    </dialog>
  </section>;
}
