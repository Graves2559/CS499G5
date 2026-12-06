// Domain rules for chat history: pure functions on plain data. No React, no network.
import type { InputType, OutputType, ProcessingOptions } from "../types";

// Everything on screen for one chat: what was chosen as input, the options, and what Run produced.
export type ChatSession = {
  input: InputType;
  outputType: OutputType;
  text: string;
  ocrText: string
  summary: string;
  processingOptions: ProcessingOptions;
  imageFile: File | null;
  pdfFile: File | null;
  outputImage: File | null;
  outputPdf: File | null;
  status: string;
};

export type FileSlot = "imageFile" | "pdfFile" | "outputImage" | "outputPdf";
export const FILE_SLOTS: FileSlot[] = ["imageFile", "pdfFile", "outputImage", "outputPdf"];

// Where a chat's file lives on the server, or "the same file as another slot" (Run copies the input to the output).
export type StoredFile = { id: string; name: string; type: string } | { sameAs: FileSlot };
export type FileRefs = Partial<Record<FileSlot, StoredFile>>;

export type Chat = {
  id: string;
  title: string;
  updatedAt: string;
  session: ChatSession;
  refs?: FileRefs; // set while a chat loaded from the server has not had its files downloaded yet
};

export const NEW_CHAT_TITLE = "New chat";

export function emptySession(input: InputType = "Image", outputType: OutputType = "Text"): ChatSession {
  return {
    
    input,
    outputType,
    text: "",
    ocrText:"",
    summary: "",
    processingOptions: { volume: 100, pdf: false, prompt: "" },
    imageFile: null,
    pdfFile: null,
    outputImage: null,
    outputPdf: null,
    status: "",
  };
}

export function newChat(input: InputType = "Image",outputType: OutputType = "Text"): Chat {
  return { id: crypto.randomUUID(), title: NEW_CHAT_TITLE, updatedAt: new Date().toISOString(), session: emptySession(input, outputType) };
}

// A chat with nothing in it does not need a second "New chat" next to it.
export function isBlank(session: ChatSession): boolean {
  return !session.text.trim() && !session.ocrText && !session.summary && !session.processingOptions.prompt.trim()
    && !session.imageFile && !session.pdfFile && !session.outputImage && !session.outputPdf;
}

// The tab's name: the prompt if there is one, otherwise the text or the file name.
export function titleFor(session: ChatSession): string {
  const file = session.input === "PDF" ? session.pdfFile : session.imageFile;
  const source = session.processingOptions.prompt.trim()
    || (session.input === "Texts" ? session.text.trim() : file?.name ?? "");
  const oneLine = source.replace(/\s+/g, " ");
  if (!oneLine) return NEW_CHAT_TITLE;
  return oneLine.length > 32 ? `${oneLine.slice(0, 31)}…` : oneLine;
}

// Most recently run first.
export function byRecent(chats: Chat[]): Chat[] {
  return [...chats].sort((a, b) => Date.parse(b.updatedAt) - Date.parse(a.updatedAt));
}


export const CHATS_FOLDER = "chats";

type TextSession = Omit<ChatSession, FileSlot>;
export type StoredChat = { version: 1; id: string; title: string; updatedAt: string; deleted: boolean; session: TextSession; files: FileRefs };

const sameFile: Partial<Record<FileSlot, FileSlot>> = { outputImage: "imageFile", outputPdf: "pdfFile" };

export function fileRefs(chatId: string, session: ChatSession): FileRefs {
  const refs: FileRefs = {};
  for (const slot of FILE_SLOTS) {
    const file = session[slot];
    if (!file) continue;
    const source = sameFile[slot];
    refs[slot] = source && session[source] === file
      ? { sameAs: source }
      : { id: `${chatId}-${slot}`, name: file.name, type: file.type };
  }
  return refs;
}

export function toStored(chat: Chat, deleted: boolean): StoredChat {
  const { imageFile, pdfFile, outputImage, outputPdf, ...text } = chat.session;
  void imageFile; void pdfFile; void outputImage; void outputPdf;
  return { version: 1, id: chat.id, title: chat.title, updatedAt: chat.updatedAt, deleted, session: text, files: fileRefs(chat.id, chat.session) };
}

// Returns null for anything that is not a live saved chat (wrong shape, or deleted).
export function parseStored(text: string): Chat | null {
  const data = JSON.parse(text);
  if (data?.version !== 1 || data.deleted || typeof data.title !== "string" || typeof data.session !== "object" || data.session === null) return null;
  if (typeof data.id !== "string" || !/^[A-Za-z0-9_-]{1,36}$/.test(data.id)) return null;
  const base = emptySession();
  return {
    id: data.id,
    title: data.title,
    updatedAt: typeof data.updatedAt === "string" ? data.updatedAt : new Date(0).toISOString(),
    session: { ...base, ...data.session, processingOptions: { ...base.processingOptions, ...data.session.processingOptions }, imageFile: null, pdfFile: null, outputImage: null, outputPdf: null },
    refs: data.files ?? {},
  };
}

// Names must be unique within the folder, have no slashes and stay under 120 characters.
const safe = (name: string) => name.replace(/[\\/]/g, "_");
export const chatFileName = (chat: Chat) => `${safe(chat.title).slice(0, 60)} (${chat.id.slice(0, 8)}).json`;
export const storedFileName = (chatId: string, slot: FileSlot, original: string) => `${chatId}-${slot}-${safe(original)}`.slice(0, 120);