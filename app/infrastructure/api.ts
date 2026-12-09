// Infrastructure: the only code that talks to the server (fetch, URLs, status codes). It implements the gateway
// ports of the application layer, so nothing else needs to know how the server is reached.
import type { AIModel, Chat, ChatSummary, FileEntry } from "../types";
import type {
  AIGateway, AIProcessRequest, AIProcessResult, AuthGateway, ChatsGateway, FilesGateway, IdentityOptions,
  SecurityGateway, SecurityQuestions,
} from "../application/ports";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(path, { credentials: "same-origin", ...init });
  if (!response.ok) {
    let message = "Something went wrong. Please try again.";
    try { const body = await response.json(); if (typeof body.detail === "string") message = body.detail; } catch { /* not JSON */ }
    throw new ApiError(response.status, message);
  }
  return response;
}

const json = (body: unknown): RequestInit => ({ headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api: AuthGateway & FilesGateway & AIGateway & SecurityGateway & ChatsGateway = {
  async me() { return (await (await request("/api/me")).json()).username ?? null; },
  async login(username, password) {
    return (await (await request("/api/login", { method: "POST", ...json({ username, password }) })).json()).username;
  },
  async logout() { await request("/api/logout", { method: "POST" }); },
  async register(username, email, password) {
    await request("/api/register", { method: "POST", ...json({ username, email, password }) });
  },
  async verifyRegistration(username, code) {
    return (await (await request("/api/register/verify", { method: "POST", ...json({ username, code }) })).json()).username;
  },
  async resendRegistrationCode(username) {
    await request("/api/register/resend", { method: "POST", ...json({ username }) });
  },
  async listEntries(): Promise<FileEntry[]> { return (await request("/api/entries")).json(); },
  async createFolder(folder) { await request("/api/folders", { method: "POST", ...json(folder) }); },
  async updateEntry(id, changes) {
    await request(`/api/entries/${encodeURIComponent(id)}`, { method: "PATCH", ...json(changes) });
  },
  async putFile(id, parentId, name, content, symmetricKey) {
    const form = new FormData();
    form.append("parentId", parentId);
    form.append("name", name);
    if (symmetricKey) form.append("symmetricKey", symmetricKey);
    form.append("file", content, name);
    await request(`/api/files/${encodeURIComponent(id)}`, { method: "PUT", body: form });
  },
  async deleteFile(id) { await request(`/api/files/${encodeURIComponent(id)}`, { method: "DELETE" }); },
  async fileContent(id, symmetricKey) {
    const headers: Record<string, string> = symmetricKey ? { "X-Symmetric-Key": symmetricKey } : {};
    return (await request(`/api/files/${encodeURIComponent(id)}/content`, { headers })).blob();
  },
  async encryptFile(id, symmetricKey) {
    await request(`/api/files/${encodeURIComponent(id)}/encrypt`, { method: "POST", ...json({ symmetricKey }) });
  },
  async decryptFile(id, symmetricKey) {
    await request(`/api/files/${encodeURIComponent(id)}/decrypt`, { method: "POST", ...json({ symmetricKey }) });
  },
  async hasSymmetricKey() { return (await (await request("/api/security/key")).json()).hasKey; },
  async createSymmetricKey(passphrase) {
    await request("/api/security/key", { method: "POST", ...json({ passphrase }) });
  },
  async securityQuestions(): Promise<SecurityQuestions> { return (await request("/api/security/questions")).json(); },
  async setupSecurityQuestions(questions) {
    await request("/api/security/questions", { method: "POST", ...json({ questions }) });
  },
  async identityOptions(): Promise<IdentityOptions> { return (await request("/api/security/identity-options")).json(); },
  async requestPhoneVerification(phoneNumber) {
    await request("/api/security/phone/request", { method: "POST", ...json({ phoneNumber }) });
  },
  async verifyPhoneNumber(code) {
    await request("/api/security/phone/verify", { method: "POST", ...json({ code }) });
  },
  async requestPhoneIdentityCode() {
    await request("/api/security/identity/phone-code", { method: "POST" });
  },
  async resetSecurityQuestions(confirmationCode, newQuestions, securityAnswers, phoneCode) {
    await request("/api/security/questions/reset", {
      method: "POST", ...json({ confirmationCode, newQuestions, securityAnswers, phoneCode }),
    });
  },
  async requestKeyResetConfirmation() {
    await request("/api/security/reset/request", { method: "POST" });
  },
  async resetSymmetricKey(confirmationCode, newPassphrase, securityAnswers, phoneCode) {
    const result = await (await request("/api/security/key/reset", {
      method: "POST", ...json({ confirmationCode, newPassphrase, securityAnswers, phoneCode }),
    })).json();
    return result.recoveryCode;
  },
  async resetKeyWithCurrentKey(confirmationCode, currentKey, newKey) {
    const result = await (await request("/api/security/key/reset/current", {
      method: "POST", ...json({ confirmationCode, currentKey, newKey }),
    })).json();
    return result.recoveryCode;
  },
  async resetKeyWithRecoveryCode(confirmationCode, recoveryCode, newKey) {
    const result = await (await request("/api/security/key/reset/recovery", {
      method: "POST", ...json({ confirmationCode, recoveryCode, newKey }),
    })).json();
    return result.recoveryCode;
  },
  async placeAccountOnHold() {
    await request("/api/account/hold", { method: "POST" });
  },
  async liftAccountHold(confirmationCode, securityAnswers, phoneCode) {
    await request("/api/account/hold/lift", { method: "POST", ...json({ confirmationCode, securityAnswers, phoneCode }) });
  },
  async listModels(): Promise<AIModel[]> { return (await request("/api/ai/models")).json(); },
  async process(req: AIProcessRequest): Promise<AIProcessResult> {
    const form = new FormData();
    form.append("operation", req.operation);
    form.append("output_entry_id", req.outputEntryId);
    form.append("output_parent_id", req.outputParentId);
    form.append("output_name", req.outputName);
    if (req.ocrModelId) form.append("ocr_model_id", req.ocrModelId);
    if (req.llmModelId) form.append("llm_model_id", req.llmModelId);
    if (req.symmetricKey) form.append("symmetric_key", req.symmetricKey);
    form.append("upload", req.content, req.filename);
    const result = await (await request("/api/ai/process", { method: "POST", body: form })).json();
    return { entryId: result.entry_id, name: result.name, data: result.data };
  },
  async listChats(): Promise<ChatSummary[]> { return (await request("/api/chats")).json(); },
  async getChat(id): Promise<Chat> { return (await request(`/api/chats/${encodeURIComponent(id)}`)).json(); },
  async saveChat(id, title, data): Promise<ChatSummary> {
    return (await request(`/api/chats/${encodeURIComponent(id)}`, { method: "PUT", ...json({ title, data }) })).json();
  },
  async deleteChat(id) { await request(`/api/chats/${encodeURIComponent(id)}`, { method: "DELETE" }); },
};
