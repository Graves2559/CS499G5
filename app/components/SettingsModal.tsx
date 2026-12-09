import { useEffect, useRef, useState, type Dispatch, type SetStateAction, type RefObject } from "react";
import { X, Copy, LockKeyhole, UnlockKeyhole, RotateCcw } from "lucide-react";
import type { Preferences } from "../types";
import type { Files } from "../application/useFiles";
import FilesView from "./FilesView";

type SettingsModalProps = {
  dialogRef: RefObject<HTMLDialogElement | null>;
  preferences: Preferences;
  onChange: Dispatch<SetStateAction<Preferences>>;
  files: Files;
  volume: number;
  onVolumeChange: (volume: number) => void;
};

export default function SettingsModal({ dialogRef, preferences, onChange, files, volume, onVolumeChange }: SettingsModalProps) {
  return (<dialog ref={dialogRef} className="settings-dialog" aria-labelledby="settings-title" onClick={e => {
      if (e.target !== e.currentTarget) return;
      const rect = e.currentTarget.getBoundingClientRect();
      if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom) dialogRef.current?.close();
    }}>
      <header className="settings-header"><h2 id="settings-title">Settings</h2><button className="icon-button" aria-label="Close settings" onClick={() => dialogRef.current?.close()}><X size={21} /></button></header>
      <SettingsContent preferences={preferences} onChange={onChange} files={files} volume={volume} onVolumeChange={onVolumeChange} />
    </dialog>);
}

function SettingsContent({ preferences, onChange, files, volume, onVolumeChange }: {
  preferences: Preferences;
  onChange: Dispatch<SetStateAction<Preferences>>;
  files: Files;
  volume: number;
  onVolumeChange: (volume: number) => void;
}) {
  const [section, setSection] = useState("General");
  const [billingNotice, setBillingNotice] = useState("");
  const sections = ["General", "Files", "Appearance", "Performance", "Payment"];
  return <div className="settings-layout">
    <nav className="settings-nav" aria-label="Settings sections">

      {sections.map(name => <button key={name} type="button" aria-current={section === name ? "page" : undefined} onClick={() => setSection(name)}>{name}</button>)}
    </nav>
    <section className={`settings-content${section === "Files" ? " files-settings-content" : ""}`} aria-label={`${section} settings`}>
      {section === "Files" && <FilesView files={files} />}
      <div hidden={section !== "General"}>
        <h3>General</h3>
        <div className="settings-volume">
          <label htmlFor="speech-volume">Text-to-speech volume <span>{volume}%</span></label>
          <input id="speech-volume" className="speech-volume" type="range" min="0" max="100" step="1" value={volume} aria-valuetext={`${volume}%`} onChange={e => onVolumeChange(Number(e.target.value))} />
        </div>
        <div className="preference-row"><div><label htmlFor="image-video-encryption">Image &amp; video encryption</label></div><input id="image-video-encryption" className="preference-checkbox" type="checkbox" checked={preferences.encryption} onChange={e => onChange(current => ({ ...current, encryption: e.target.checked }))} /></div>
        <EncryptionControls enabled={preferences.encryption} />
        <div className="preference-row"><div><label htmlFor="lossless-conversion">Lossless format conversion</label></div><input id="lossless-conversion" className="preference-checkbox" type="checkbox" checked={preferences.lossless} onChange={e => onChange(current => ({ ...current, lossless: e.target.checked }))} /></div>
      </div>
      {section === "Appearance" && <>
        <h3>Background color</h3>
        <div className="color-options">{[{ name: "Midnight", color: "#0b0610" }, { name: "Charcoal", color: "#15171c" }, { name: "Ocean", color: "#071d2a" }, { name: "Plum", color: "#29142c" }].map(({ name, color }) => <button key={name} aria-pressed={preferences.background === color} onClick={() => onChange(current => ({ ...current, background: color }))}><span style={{ background: color }} />{name}</button>)}</div>
        <label className="custom-color">Custom color <input type="color" aria-label="Custom background color" value={preferences.background} onChange={e => onChange(current => ({ ...current, background: e.target.value }))} /><span>{preferences.background.toUpperCase()}</span></label>
        <p className="muted-copy section-space">Changes reset on refresh.</p>
      </>}
      {section === "Performance" && <>
        <h3>Performance</h3><p className="muted-copy">Token usage is not connected yet.</p>
        <div className="token-counts"><div><span>Input tokens</span><strong>—</strong></div><div><span>Output tokens</span><strong>—</strong></div><div><span>Total tokens</span><strong>—</strong></div></div>
        <h4>Recent token usage</h4><div className="table-scroll"><table className="details-table"><thead><tr><th>Request</th><th>Input</th><th>Output</th><th>Total</th></tr></thead><tbody><tr><td colSpan={4} className="table-empty">No token usage recorded.</td></tr></tbody></table></div>
      </>}
      {section === "Payment" && <>
        <h3>Payment</h3>
        <div className="payment-method"><div><h4>Current payment method</h4><p>No payment method added.</p></div><button className="pill" onClick={() => setBillingNotice("Payments are not connected yet.")}>Add payment method</button></div>
        {billingNotice && <p className="status-note" role="status">{billingNotice}</p>}
        <h4 className="section-space">Billing history</h4><div className="table-scroll"><table className="details-table"><thead><tr><th>Date</th><th>Description</th><th>Amount</th><th>Status</th></tr></thead><tbody><tr><td colSpan={4} className="table-empty">No billing history yet.</td></tr></tbody></table></div>
      </>}
    </section>
  </div>;
}

function EncryptionControls({ enabled }: { enabled: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [mode, setMode] = useState<"phone" | "phone-code" | "change" | "routes" | "credential" | "files" | "email" | "warning" | "key" | "decrypt" | null>(null);
  const [route, setRoute] = useState<"current" | "recovery" | "lost">("current");
  const [fileAction, setFileAction] = useState<"preserve" | "delete">("preserve");
  const [hasKey, setHasKey] = useState(false);
  const [retiredKeys, setRetiredKeys] = useState(0);
  const [displayKey, setDisplayKey] = useState("");
  const [recoveryCode, setRecoveryCode] = useState("");
  const [enteredKey, setEnteredKey] = useState("");
  const [phone, setPhone] = useState("");
  const [verificationCode, setVerificationCode] = useState("");
  const [emailRequested, setEmailRequested] = useState(false);
  const [warning, setWarning] = useState(1);
  const [acknowledged, setAcknowledged] = useState(false);
  const [deleteText, setDeleteText] = useState("");
  const [savedKey, setSavedKey] = useState(false);
  const [savedRecovery, setSavedRecovery] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (mode) {
      if (!dialog.current?.open) dialog.current?.showModal();
      heading.current?.focus();
    }
  }, [mode, warning]);

  function clearDialog() {
    setDisplayKey("");
    setRecoveryCode("");
    setEnteredKey("");
    setPhone("");
    setVerificationCode("");
    setEmailRequested(false);
    setWarning(1);
    setAcknowledged(false);
    setDeleteText("");
    setSavedKey(false);
    setSavedRecovery(false);
    setRoute("current");
    setFileAction("preserve");
    setResetting(false);
    setNotice("");
    setError("");
    setMode(null);
  }

  function goTo(next: NonNullable<typeof mode>) {
    setNotice("");
    setError("");
    setMode(next);
  }

  // These steps only update the interface. Server verification and file changes
  // must be completed before this flow is connected to real account keys.
  function showNewKey() {
    const bytes = crypto.getRandomValues(new Uint8Array(32));
    setDisplayKey(Array.from(bytes, value => value.toString(16).padStart(2, "0")).join(""));
    setRecoveryCode(crypto.randomUUID());
    setSavedKey(false);
    setSavedRecovery(false);
    setEnteredKey("");
    setVerificationCode("");
    setPhone("");
    goTo("key");
  }

  async function copyValue(id: string, value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setNotice("Copied. Save it somewhere safe.");
    } catch {
      const field = dialog.current?.querySelector<HTMLTextAreaElement>(`#${id}`);
      field?.focus();
      field?.select();
      setNotice("Select and copy the text manually.");
    }
  }

  function startReset() {
    setResetting(true);
    setRoute("current");
    setFileAction("preserve");
    setEnteredKey("");
    setEmailRequested(false);
    setVerificationCode("");
    goTo("routes");
  }

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (mode === "phone") {
      if (phone.replace(/\D/g, "").length < 7) { setError("Enter a phone number, including the country code."); return; }
      setVerificationCode("");
      goTo("phone-code");
    } else if (mode === "phone-code") {
      if (!/^\d{6}$/.test(verificationCode.trim())) { setError("Enter the six-digit phone code."); return; }
      showNewKey();
    } else if (mode === "credential") {
      if (!enteredKey.trim()) { setError(route === "current" ? "Enter your current key." : "Enter your recovery code."); return; }
      setEnteredKey("");
      setVerificationCode("");
      setEmailRequested(false);
      goTo("email");
    } else if (mode === "email") {
      if (!verificationCode.trim()) { setError("Enter the code from your bound email."); return; }
      setVerificationCode("");
      if (route === "lost" && fileAction === "delete") {
        setWarning(1); setAcknowledged(false); setDeleteText(""); goTo("warning");
      } else showNewKey();
    } else if (mode === "warning") {
      if (!acknowledged || (warning === 3 && deleteText !== "DELETE")) return;
      if (warning < 3) { setWarning(current => current + 1); setAcknowledged(false); setDeleteText(""); }
      else showNewKey();
    } else if (mode === "decrypt") {
      if (!enteredKey.trim()) { setError("Enter your symmetric key."); return; }
      setEnteredKey("");
      dialog.current?.close();
    }
  }

  const title = mode === "phone" ? "Add a phone number" : mode === "phone-code" ? "Confirm your phone number" : mode === "routes" ? "Reset symmetric key" : mode === "credential" ? (route === "current" ? "Enter your current key" : "Use a recovery code") : mode === "files" ? "Your encrypted files" : mode === "email" ? "Confirm through your email" : mode === "warning" ? `Delete encrypted files: warning ${warning} of 3` : mode === "change" ? "Change symmetric key?" : mode === "decrypt" ? "Decrypt with your key" : "Save your key and recovery code";
  const fileOutcome = route !== "lost" ? "All encrypted files will be updated to use the new key." : fileAction === "preserve" ? "Keep existing encrypted files under the retired key. They remain locked unless you recover that key. The new key only applies to future encryption." : "Delete all files encrypted with your previous keys. The new key cannot recover them.";

  return <>
    <div className="encryption-actions" role="group" aria-label="Encryption actions">
      <button className="pill" type="button" disabled={!enabled} onClick={() => { setResetting(false); goTo(hasKey ? "change" : "phone"); }}><LockKeyhole size={15} />Encrypt</button>
      <button className="pill" type="button" disabled={!enabled} onClick={() => goTo("decrypt")}><UnlockKeyhole size={15} />Decrypt</button>
      <button className="pill" type="button" disabled={!enabled} onClick={startReset}><RotateCcw size={15} />Reset key</button>
    </div>
    {!enabled && <p className="encryption-hint">Turn on the encryption checkbox to use these controls.</p>}
    {enabled && <p className="encryption-hint">One active key at a time. Retired keys cannot be used for new encryption.{hasKey && " Save your one-time recovery code separately from your key."}{retiredKeys > 0 && ` Retired keys with preserved files: ${retiredKeys}.`}</p>}
    <dialog ref={dialog} className="auth-dialog key-dialog" aria-labelledby="key-dialog-title" onClose={clearDialog}>
      <button className="close-dialog" type="button" aria-label="Close key dialog" onClick={() => dialog.current?.close()}><X size={20} /></button>
      <h2 ref={heading} tabIndex={-1} id="key-dialog-title">{title}</h2>
      {mode === "phone" && <form onSubmit={submit}>
        <p><strong>Highly recommended:</strong> Add a phone number for account recovery. This is optional.</p>
        <p className="key-warning"><strong>Warning:</strong> Without a linked phone number, you will have fewer options to recover your account if you lose access.</p>
        <label htmlFor="key-phone">Phone number (optional)</label><input id="key-phone" type="tel" autoComplete="tel" placeholder="+1 555 123 4567" value={phone} onChange={event => setPhone(event.target.value)} required />
        <div className="dialog-actions"><button className="pill" type="button" onClick={showNewKey}>Skip</button><button className="run-button" type="submit">Request phone code</button></div>
      </form>}
      {mode === "phone-code" && <form onSubmit={submit}>
        <p>Enter the phone verification code for {phone}.</p>
        <label htmlFor="key-phone-code">Phone verification code</label><input id="key-phone-code" autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} value={verificationCode} onChange={event => setVerificationCode(event.target.value)} required />
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => { setVerificationCode(""); goTo("phone"); }}>Back</button><button className="run-button" type="submit">Continue</button></div>
      </form>}
      {mode === "routes" && <>
        <p>Choose how to reset your key. Every option requires confirmation through the email already bound to your account.</p>
        <div className="key-route-options">
          <button type="button" onClick={() => { setRoute("current"); goTo("credential"); }}><strong>1. I know my current key</strong><span>Use it to update encrypted files for the new key.</span></button>
          <button type="button" onClick={() => { setRoute("recovery"); goTo("credential"); }}><strong>2. I have a recovery code</strong><span>Use a one-time code to recover access and replace the key.</span></button>
          <button type="button" onClick={() => { setRoute("lost"); goTo("files"); }}><strong>3. I have neither</strong><span>Create a new key and choose whether to preserve or delete old encrypted files.</span></button>
        </div>
      </>}
      {mode === "credential" && <form onSubmit={submit}>
        <p>{route === "current" ? "Your current key is required to update existing encrypted files." : "A recovery code can only be used once. Save the replacement code provided with your new key."}</p>
        <label htmlFor="reset-credential">{route === "current" ? "Current symmetric key" : "One-time recovery code"}</label><input id="reset-credential" type="password" autoComplete="off" value={enteredKey} onChange={event => setEnteredKey(event.target.value)} required />
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => { setEnteredKey(""); goTo("routes"); }}>Back</button><button className="run-button" type="submit">Continue to email confirmation</button></div>
      </form>}
      {mode === "files" && <>
        <p className="key-warning">Without your old key or a recovery code, existing encrypted files cannot be unlocked by a new key.</p>
        <fieldset className="key-file-options"><legend>What should happen to old encrypted files?</legend>
          <label><input type="radio" name="key-file-action" checked={fileAction === "preserve"} onChange={() => setFileAction("preserve")} /><span><strong>Preserve files</strong><small>Keep them locked under the retired key in case you recover it later.</small></span></label>
          <label><input type="radio" name="key-file-action" checked={fileAction === "delete"} onChange={() => setFileAction("delete")} /><span><strong>Delete files</strong><small>Permanently delete previous encrypted files. You must confirm three warnings.</small></span></label>
        </fieldset>
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => goTo("routes")}>Back</button><button className="run-button" type="button" onClick={() => { setVerificationCode(""); setEmailRequested(false); goTo("email"); }}>Continue to email confirmation</button></div>
      </>}
      {mode === "email" && <form onSubmit={submit}>
        <p>Approve this reset using your account's bound email. You cannot use a different email for this step.</p>
        <label htmlFor="key-bound-email">Bound email</label><input id="key-bound-email" value="" placeholder="Email already linked to your account" readOnly />
        <p className="key-warning">{fileOutcome}</p>
        {!emailRequested ? <button className="run-button" type="button" onClick={() => setEmailRequested(true)}>Request email code</button> : <>
          <label htmlFor="key-email-code">Email confirmation code</label><input id="key-email-code" autoComplete="one-time-code" value={verificationCode} onChange={event => setVerificationCode(event.target.value)} required aria-describedby="key-email-help" />
          <small id="key-email-help" className="verification-help">Check your spam or junk folder if the email is not in your inbox.</small>
          <button className="run-button" type="submit">Continue</button>
        </>}
        <button className="pill" type="button" onClick={() => { setVerificationCode(""); setEmailRequested(false); goTo(route === "lost" ? "files" : "credential"); }}>Back</button>
      </form>}
      {mode === "warning" && <form key={warning} onSubmit={submit}>
        <p className="key-warning" role="alert">{warning === 1 ? "All files encrypted with your previous keys will be permanently deleted. Unencrypted files are not included." : warning === 2 ? "Deleted encrypted files cannot be recovered with your new key or recovery code. Save any copies you need before continuing." : "Final warning: continuing authorizes deletion of all your previous encrypted files. This cannot be undone."}</p>
        <label className="key-confirmation"><input type="checkbox" checked={acknowledged} onChange={event => setAcknowledged(event.target.checked)} required />{warning === 1 ? "I understand which encrypted files will be deleted." : warning === 2 ? "I understand that deletion is permanent." : "I choose to delete my previous encrypted files."}</label>
        {warning === 3 && <><label htmlFor="confirm-delete-files">Type DELETE to confirm</label><input id="confirm-delete-files" value={deleteText} onChange={event => setDeleteText(event.target.value)} autoComplete="off" required pattern="DELETE" /></>}
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => { setFileAction("preserve"); setAcknowledged(false); setDeleteText(""); setWarning(1); setEmailRequested(false); goTo("files"); }}>Keep files instead</button><button className="run-button key-danger-button" type="submit" disabled={!acknowledged || (warning === 3 && deleteText !== "DELETE")}>{warning === 3 ? "Continue with deletion" : "Next warning"}</button></div>
      </form>}
      {mode === "key" && <>
        <p className="key-warning">Copy and save both values now. They cannot be shown again after you close this window. Keep the recovery code separate from your key.</p>
        <label htmlFor="symmetric-key-display">Symmetric key</label>
        <div className="key-copy-row">
          <textarea id="symmetric-key-display" className="key-value" value={displayKey} readOnly rows={3} spellCheck={false} />
          <button className="pill" type="button" onClick={() => copyValue("symmetric-key-display", displayKey)}><Copy size={15} />Copy key</button>
        </div>
        <label className="key-confirmation"><input type="checkbox" checked={savedKey} onChange={event => setSavedKey(event.target.checked)} />I have copied and saved my key.</label>
        <div className="key-recovery-section"><label htmlFor="recovery-code-display">One-time recovery code (master key)</label>
          <div className="key-copy-row"><textarea id="recovery-code-display" className="key-value" value={recoveryCode} readOnly rows={2} spellCheck={false} /><button className="pill" type="button" onClick={() => copyValue("recovery-code-display", recoveryCode)}><Copy size={15} />Copy recovery code</button></div>
          <p className="muted-copy">Use this code once if you lose your key. Each reset replaces the recovery code; the previous code will no longer work.</p>
          <label className="key-confirmation"><input type="checkbox" checked={savedRecovery} onChange={event => setSavedRecovery(event.target.checked)} />I have copied and saved my recovery code.</label>
        </div>
        {resetting && <><h3>File handling for this reset</h3><div className="table-scroll"><table className="details-table key-file-summary"><thead><tr><th>Plaintext</th><th>Ciphertext</th></tr></thead><tbody><tr><td>Unencrypted files stay unchanged.</td><td>{fileOutcome}</td></tr></tbody></table></div></>}
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => dialog.current?.close()}>Cancel</button><button className="run-button" type="button" disabled={!savedKey || !savedRecovery} onClick={() => { setHasKey(true); if (resetting && route === "lost" && fileAction === "preserve") setRetiredKeys(current => current + 1); if (resetting && route === "lost" && fileAction === "delete") setRetiredKeys(0); dialog.current?.close(); }}>Done</button></div>
      </>}
      {mode === "change" && <>
        <p>You have already created a key in this session. Do you want to change it?</p>
        <p>Changing it follows the same reset process and requires confirmation through your bound email.</p>
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => dialog.current?.close()}>Keep current key</button><button className="run-button" type="button" onClick={startReset}>Change key</button></div>
      </>}
      {mode === "decrypt" && <form onSubmit={submit}>
        <label htmlFor="decrypt-key">Symmetric key</label>
        <input id="decrypt-key" type="password" autoComplete="off" placeholder="Paste your symmetric key" value={enteredKey} onChange={event => { setEnteredKey(event.target.value); setError(""); setNotice(""); }} required aria-invalid={!!error} aria-describedby={error ? "decrypt-key-error" : undefined} />
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => dialog.current?.close()}>Cancel</button><button className="run-button" type="submit">Decrypt</button></div>
      </form>}
      {error && <p id="decrypt-key-error" className="upload-error" role="alert">{error}</p>}
      {notice && <p className="status-note" role="status">{notice}</p>}
    </dialog>
  </>;
}
