// Ports: what the application layer needs from the outside world. The infrastructure layer implements them
// (infrastructure/api.ts); the hooks here depend only on these interfaces, never on fetch or a URL.
import type { AIModel, FileEntry } from "../types";

export interface AuthGateway {
  me(): Promise<string | null>;
  login(username: string, password: string): Promise<string>;
  // Creates the account and emails a verification code (RQ1); does not sign in yet.
  register(username: string, email: string, password: string): Promise<void>;
  // Confirms the code from register() and signs in.
  verifyRegistration(username: string, code: string): Promise<string>;
  // Sends a fresh code to the same pending email.
  resendRegistrationCode(username: string): Promise<void>;
  logout(): Promise<void>;
}

export interface FilesGateway {
  listEntries(): Promise<FileEntry[]>;
  createFolder(folder: { id: string; parentId: string | null; name: string; description: string }): Promise<void>;
  updateEntry(id: string, changes: { name?: string; description?: string; favorite?: boolean }): Promise<void>;
  // Creates the file, or replaces its content when the id already exists.
  putFile(id: string, parentId: string, name: string, content: Blob): Promise<void>;
  fileContent(id: string): Promise<Blob>;
  // Encrypts/decrypts this file's content in place under symmetricKey. Throws if the file's current
  // encrypted state doesn't match (already encrypted / not encrypted) or the symmetricKey is wrong.
  encryptFile(id: string, symmetricKey: string): Promise<void>;
  decryptFile(id: string, symmetricKey: string): Promise<void>;
  // Whether this account has created its symmetric key yet.
  hasSymmetricKey(): Promise<boolean>;
  // Creates the account's first symmetric key. Throws (e.g. a key already exists) via ApiError.
  createSymmetricKey(passphrase: string): Promise<void>;
}

export type AIOperation = "ocr" | "llm" | "both";

export type AIProcessRequest = {
  operation: AIOperation;
  outputEntryId: string;
  outputParentId: string;
  outputName: string;
  ocrModelId?: string;
  llmModelId?: string;
  content: Blob;
  filename: string;
};

export type AIProcessResult = {
  entryId: string;
  name: string;
  data: string;
};

export interface AIGateway {
  listModels(): Promise<AIModel[]>;
  // Runs OCR and/or LLM summarization server-side; the result is already saved as outputEntryId.
  process(request: AIProcessRequest): Promise<AIProcessResult>;
}
