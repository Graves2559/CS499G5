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
  define(word: string): Promise<string>;
}

export type IdentityOptions = {
  // Whether security questions are configured AND not locked out (RQ6: < 10 wrong lifetime attempts).
  securityQuestionsUsable: boolean;
  hasPhoneNumber: boolean;
  onHold: boolean;
};

export type SecurityQuestions = {
  hasSecurityQuestions: boolean;
  // The configured question TEXTS only (never answers) -- lets the client prompt for each one.
  questions: string[];
};

// RQ5/RQ6/RQ9/RQ12: account-level security (as opposed to FilesGateway's per-file encryption) -- security
// questions, phone verification, account holds, and resetting the symmetric key. Resetting the key, lifting
// a hold, and resetting security questions all need a bound-email confirmation code PLUS identity proof
// (security questions, or a phone code if they are forgotten/locked out) -- see IdentityOptions.
export interface SecurityGateway {
  securityQuestions(): Promise<SecurityQuestions>;
  // First-time setup only; throws (ConflictError) once questions already exist -- use resetSecurityQuestions.
  setupSecurityQuestions(questions: Record<string, string>): Promise<void>;
  identityOptions(): Promise<IdentityOptions>;
  requestPhoneVerification(phoneNumber: string): Promise<void>;
  verifyPhoneNumber(code: string): Promise<void>;
  // Re-sends a code to the already-bound phone, for an identity check in place of security questions.
  requestPhoneIdentityCode(): Promise<void>;
  resetSecurityQuestions(confirmationCode: string, newQuestions: Record<string, string>,
    securityAnswers?: Record<string, string>, phoneCode?: string): Promise<void>;
  // RQ4: emails a confirmation code, required by resetSymmetricKey/liftAccountHold/resetSecurityQuestions.
  requestKeyResetConfirmation(): Promise<void>;
  // The only way to reset the symmetric key -- no old key or recovery code needed. Always generates a brand
  // new key; every previously encrypted file becomes permanently unrecoverable. Returns the new key's
  // one-time recovery code (unused by the current reset flow, kept for completeness).
  resetSymmetricKey(confirmationCode: string, newPassphrase: string,
    securityAnswers?: Record<string, string>, phoneCode?: string): Promise<string>;
  placeAccountOnHold(): Promise<void>;
  liftAccountHold(confirmationCode: string, securityAnswers?: Record<string, string>,
    phoneCode?: string): Promise<void>;
}
