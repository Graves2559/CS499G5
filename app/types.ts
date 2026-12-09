export type WorkspaceInputType = "File" | "Texts";
// Older saved chats still use separate image and PDF input types.
export type InputType = WorkspaceInputType | "Image" | "PDF";
export type OutputType = "Text" | "Summary" | "PDF";

export type AIModel = {
  id: string;
  name: string;
  kind: "summarizer" | "ocr";
  available: boolean;
};

export type ProcessingOptions = {
  ocr?: boolean;
  llm?: boolean;
  volume: number;
  pdf: boolean;
  prompt: string;
};

export type FileEntry = {
  id: string;
  parentId: string | null;
  name: string;
  kind: "folder" | "file";
  description: string;
  file?: File;
  text?: string;
  mimeType?: string;
  size?: number;
  favorite?: boolean;
  dateModified?: string;
  encrypted?: boolean;
};

export type Preferences = {
  lossless: boolean;
  background: string;
};
