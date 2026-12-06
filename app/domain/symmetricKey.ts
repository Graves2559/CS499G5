// A random 256-bit symmetric key, hex-encoded. Generated client-side -- the server never sees or stores the
// raw value, only ciphertext and which key version wrapped it. Used both when the user explicitly creates or
// resets their key (shown to them once) and when encrypting a file silently establishes one for the first
// time (see FilesView's per-file Encrypt action).
export function generateSymmetricKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return Array.from(bytes, value => value.toString(16).padStart(2, "0")).join("");
}
