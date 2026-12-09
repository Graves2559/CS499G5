// Domain rules for chat history: pure functions on plain data. No React, no network.
import type { InputType, OutputType, ProcessingOptions } from "../types";

// Everything on screen for one chat: what was chosen as input, the options, and what Run produced.
export type ChatSession = {
  input: InputType;
  outputType: OutputType;
  text: string;
  ocrText: string;
  summary: string;
  processingOptions: ProcessingOptions;
  imageFile: File | null;
  pdfFile: File | null;
  outputImage: File | null;
  outputPdf: File | null;
  status: string;
};

// Kept only in memory for this browser tab -- not yet persisted anywhere (a planned follow-up), so a chat
// (and any files held in its session) is lost on refresh or sign-out.
export type Chat = {
  id: string;
  title: string;
  updatedAt: string;
  session: ChatSession;
};

export const NEW_CHAT_TITLE = "New chat";

export function emptySession(input: InputType = "Image", outputType: OutputType = "Text"): ChatSession {
  return {
    input,
    outputType,
    text: "",
    ocrText: "",
    summary: "",
    processingOptions: { volume: 100, pdf: false, prompt: "" },
    imageFile: null,
    pdfFile: null,
    outputImage: null,
    outputPdf: null,
    status: "",
  };
}

export function newChat(input: InputType = "Image", outputType: OutputType = "Text"): Chat {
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
