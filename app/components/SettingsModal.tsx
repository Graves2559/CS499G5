import { useEffect, useRef, useState, type Dispatch, type SetStateAction, type RefObject } from "react";
import { X, Copy, KeyRound, Phone, RotateCcw, ShieldAlert, ShieldCheck } from "lucide-react";
import type { Preferences } from "../types";
import type { Files } from "../application/useFiles";
import type { Security } from "../application/useSecurity";
import { generateSymmetricKey } from "../domain/symmetricKey";
import FilesView from "./FilesView";

type SettingsModalProps = {
  dialogRef: RefObject<HTMLDialogElement | null>;
  preferences: Preferences;
  onChange: Dispatch<SetStateAction<Preferences>>;
  files: Files;
  security: Security;
  volume: number;
  onVolumeChange: (volume: number) => void;
};

export default function SettingsModal({ dialogRef, preferences, onChange, files, security, volume, onVolumeChange }: SettingsModalProps) {
  return (<dialog ref={dialogRef} className="settings-dialog" aria-labelledby="settings-title" onClick={e => {
      if (e.target !== e.currentTarget) return;
      const rect = e.currentTarget.getBoundingClientRect();
      if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom) dialogRef.current?.close();
    }}>
      <header className="settings-header"><h2 id="settings-title">Settings</h2><button className="icon-button" aria-label="Close settings" onClick={() => dialogRef.current?.close()}><X size={21} /></button></header>
      <SettingsContent preferences={preferences} onChange={onChange} files={files} security={security} volume={volume} onVolumeChange={onVolumeChange} />
    </dialog>);
}

function SettingsContent({ preferences, onChange, files, security, volume, onVolumeChange }: {
  preferences: Preferences;
  onChange: Dispatch<SetStateAction<Preferences>>;
  files: Files;
  security: Security;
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
        <div className="preference-row"><div><label>Resetting symmetric key</label></div></div>
        <EncryptionControls files={files} security={security} />
        <div className="preference-row"><div><label>Security questions</label></div></div>
        <SecurityQuestionsControls security={security} />
        <div className="preference-row"><div><label>Phone number</label></div></div>
        <PhoneControls security={security} />
        <div className="preference-row"><div><label>Account hold</label></div></div>
        <AccountHoldControls security={security} />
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

// Shared by every identity-gated flow below (resetting the symmetric key, resetting security questions,
// lifting an account hold): RQ5/RQ6 -- security questions first (if still usable), falling back to a phone
// verification code if they are forgotten/locked out, or a dead end if neither is available at all.
function IdentityStep({ security, method, setMethod, answers, setAnswers, phoneCode, setPhoneCode,
                       phoneCodeRequested, setPhoneCodeRequested, setError }: {
  security: Security;
  method: "questions" | "phone";
  setMethod: (m: "questions" | "phone") => void;
  answers: Record<string, string>;
  setAnswers: (a: Record<string, string>) => void;
  phoneCode: string;
  setPhoneCode: (c: string) => void;
  phoneCodeRequested: boolean;
  setPhoneCodeRequested: (b: boolean) => void;
  setError: (e: string) => void;
}) {
  const canUseQuestions = !!security.identity?.securityQuestionsUsable;
  const canUsePhone = !!security.identity?.hasPhoneNumber;
  if (!canUseQuestions && !canUsePhone) {
    return <p className="key-warning" role="alert">Security questions are unavailable and no phone number is bound to this account. This cannot be completed this way.</p>;
  }
  const usingPhone = method === "phone" || !canUseQuestions;
  if (usingPhone) {
    return <>
      <p>Confirm your identity with a code sent to your bound phone number.</p>
      {!phoneCodeRequested
        ? <button className="run-button" type="button" onClick={() => {
            security.requestPhoneIdentityCode()
              .then(() => setPhoneCodeRequested(true))
              .catch(failure => setError(failure instanceof Error ? failure.message : "Could not send a code."));
          }}>Send phone code</button>
        : <><label htmlFor="identity-phone-code">Phone verification code</label><input id="identity-phone-code" autoComplete="one-time-code" value={phoneCode} onChange={event => setPhoneCode(event.target.value)} required /></>}
      {canUseQuestions && <button className="pill" type="button" onClick={() => { setMethod("questions"); setPhoneCodeRequested(false); setPhoneCode(""); }}>Use security questions instead</button>}
    </>;
  }
  return <>
    <p>Answer your security questions.</p>
    {security.questionTexts.map(question => <div className="identity-question" key={question}>
      <label htmlFor={`identity-q-${question}`}>{question}</label>
      <input id={`identity-q-${question}`} value={answers[question] ?? ""}
             onChange={event => setAnswers({ ...answers, [question]: event.target.value })} required />
    </div>)}
    {canUsePhone && <button className="pill" type="button" onClick={() => setMethod("phone")}>I don't remember -- use my phone instead</button>}
  </>;
}

function EncryptionControls({ files, security }: { files: Files; security: Security }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [mode, setMode] = useState<"create" | "method" | "email" | "secret" | "identity" | "warning" | "key" | null>(null);
  // Which of the 3 reset cases is being used: the current key is known, the recovery (master) code is
  // known, or neither (identity-gated; old files stay encrypted under their old key).
  const [resetCase, setResetCase] = useState<"current" | "recovery" | "neither">("current");
  const [secretValue, setSecretValue] = useState("");
  const [displayKey, setDisplayKey] = useState("");
  const [displayRecoveryCode, setDisplayRecoveryCode] = useState("");
  const [emailCode, setEmailCode] = useState("");
  const [emailRequested, setEmailRequested] = useState(false);
  const [identityMethod, setIdentityMethod] = useState<"questions" | "phone">("questions");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [phoneCode, setPhoneCode] = useState("");
  const [phoneCodeRequested, setPhoneCodeRequested] = useState(false);
  const [warning, setWarning] = useState(1);
  const [acknowledged, setAcknowledged] = useState(false);
  const [confirmText, setConfirmText] = useState("");
  const [savedKey, setSavedKey] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (mode) {
      if (!dialog.current?.open) dialog.current?.showModal();
      heading.current?.focus();
    }
  }, [mode, warning]);

  function clearDialog() {
    setResetCase("current");
    setSecretValue("");
    setDisplayKey("");
    setDisplayRecoveryCode("");
    setEmailCode("");
    setEmailRequested(false);
    setIdentityMethod("questions");
    setAnswers({});
    setPhoneCode("");
    setPhoneCodeRequested(false);
    setWarning(1);
    setAcknowledged(false);
    setConfirmText("");
    setSavedKey(false);
    setBusy(false);
    setNotice("");
    setError("");
    setMode(null);
  }

  function goTo(next: NonNullable<typeof mode>) {
    setNotice("");
    setError("");
    setMode(next);
  }

  async function createKey() {
    setBusy(true); setError("");
    const key = generateSymmetricKey();
    try {
      await files.createSymmetricKey(key);
      setDisplayKey(key);
      setDisplayRecoveryCode("");
      setSavedKey(false);
      goTo("key");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not create your key.");
    } finally {
      setBusy(false);
    }
  }

  function startReset() {
    setResetCase("current"); setSecretValue("");
    setEmailCode(""); setEmailRequested(false);
    setIdentityMethod("questions"); setAnswers({}); setPhoneCode(""); setPhoneCodeRequested(false);
    setWarning(1); setAcknowledged(false); setConfirmText("");
    goTo("method");
  }

  function submitMethod(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    goTo("email");
  }

  function submitEmail(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!emailCode.trim()) { setError("Enter the code from your bound email."); return; }
    goTo(resetCase === "neither" ? "identity" : "secret");
  }

  // Cases 1 and 2: the current key (or the master recovery code) is known -- every encrypted file is
  // decrypted and re-encrypted under the brand-new key, so nothing is ever locked away.
  async function submitSecret(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!secretValue.trim()) { setError(resetCase === "current" ? "Enter your current symmetric key." : "Enter your master recovery code."); return; }
    setBusy(true); setError("");
    const key = generateSymmetricKey();
    try {
      const newRecoveryCode = resetCase === "current"
        ? await security.resetKeyWithCurrentKey(emailCode, secretValue.trim(), key)
        : await security.resetKeyWithRecoveryCode(emailCode, secretValue.trim(), key);
      files.rememberSymmetricKey(key);
      setDisplayKey(key);
      setDisplayRecoveryCode(newRecoveryCode);
      setSavedKey(false);
      goTo("key");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not reset your key.");
    } finally {
      setBusy(false);
    }
  }

  function submitIdentity(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setWarning(1); setAcknowledged(false); setConfirmText("");
    goTo("warning");
  }

  async function submitWarning(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!acknowledged || (warning === 3 && confirmText !== "RESET")) return;
    if (warning < 3) { setWarning(current => current + 1); setAcknowledged(false); return; }
    setBusy(true); setError("");
    const key = generateSymmetricKey();
    try {
      const newRecoveryCode = await security.resetSymmetricKey(emailCode, key,
        identityMethod === "questions" ? answers : undefined,
        identityMethod === "phone" ? phoneCode : undefined);
      files.rememberSymmetricKey(key);
      setDisplayKey(key);
      setDisplayRecoveryCode(newRecoveryCode);
      setSavedKey(false);
      goTo("key");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not reset your key.");
    } finally {
      setBusy(false);
    }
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

  const onHold = !!security.identity?.onHold;
  const title = mode === "create" ? "Create your symmetric key"
    : mode === "method" ? "Reset symmetric key"
    : mode === "email" ? "Confirm through your email"
    : mode === "secret" ? (resetCase === "current" ? "Enter your current key" : "Enter your master recovery code")
    : mode === "identity" ? "Confirm your identity"
    : mode === "warning" ? `Reset symmetric key: warning ${warning} of 3`
    : "Your symmetric key";

  return <>
    <div className="encryption-actions" role="group" aria-label="Encryption actions">
      {files.hasSymmetricKey === false && <button className="pill" type="button" onClick={() => goTo("create")}><KeyRound size={15} />Create key</button>}
      {files.hasSymmetricKey === true && !onHold && <button className="pill" type="button" onClick={startReset}><RotateCcw size={15} />Reset key</button>}
      {files.hasSymmetricKey === true && onHold && <span className="encryption-hint">Your account is on hold -- lift it before resetting your key.</span>}
    </div>
    <p className="encryption-hint">Once created, encrypting or decrypting a file is a single click for the rest of this session -- no key to type in each time. Resetting offers 3 routes: with your current key or your master recovery code, every encrypted file is moved onto the new key; knowing neither, identity is proven with your security questions (or phone) and files encrypted so far stay locked under the old key.</p>
    <dialog ref={dialog} className="auth-dialog key-dialog" aria-labelledby="key-dialog-title" onClose={clearDialog}>
      <button className="close-dialog" type="button" aria-label="Close key dialog" onClick={() => dialog.current?.close()}><X size={20} /></button>
      <h2 ref={heading} tabIndex={-1} id="key-dialog-title">{title}</h2>
      {mode === "create" && <>
        <p>Your symmetric key will be generated for you and shown once -- it is never stored on the server and cannot be recovered if lost.</p>
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => dialog.current?.close()}>Cancel</button><button className="run-button" type="button" disabled={busy} onClick={createKey}>{busy ? "Creating..." : "Create key"}</button></div>
      </>}
      {mode === "method" && <form onSubmit={submitMethod}>
        <p>How do you want to reset your key?</p>
        <div className="reset-case-options" role="radiogroup" aria-label="Reset method">
          <label className="key-confirmation"><input type="radio" name="reset-case" checked={resetCase === "current"} onChange={() => setResetCase("current")} />I know my current symmetric key -- move every encrypted file onto the new key.</label>
          <label className="key-confirmation"><input type="radio" name="reset-case" checked={resetCase === "recovery"} onChange={() => setResetCase("recovery")} />I have my one-time master recovery code -- move every encrypted file onto the new key.</label>
          <label className="key-confirmation"><input type="radio" name="reset-case" checked={resetCase === "neither"} onChange={() => setResetCase("neither")} />I know neither -- give me a new key; files encrypted so far stay locked under the old key.</label>
        </div>
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => dialog.current?.close()}>Cancel</button><button className="run-button" type="submit">Continue</button></div>
      </form>}
      {mode === "email" && <form onSubmit={submitEmail}>
        <p>Approve this reset using your account's bound email. You cannot use a different email for this step.</p>
        {!emailRequested ? <button className="run-button" type="button" onClick={() => {
            security.requestKeyResetConfirmation().then(() => setEmailRequested(true))
              .catch(failure => setError(failure instanceof Error ? failure.message : "Could not send a code."));
          }}>Request email code</button> : <>
          <label htmlFor="key-email-code">Email confirmation code</label><input id="key-email-code" autoComplete="one-time-code" value={emailCode} onChange={event => setEmailCode(event.target.value)} required aria-describedby="key-email-help" />
          <small id="key-email-help" className="verification-help">Check your spam or junk folder if the email is not in your inbox.</small>
          <button className="run-button" type="submit">Continue</button>
        </>}
      </form>}
      {mode === "secret" && <form onSubmit={submitSecret}>
        <p>{resetCase === "current"
          ? "Enter your current symmetric key. Every encrypted file will be decrypted and re-encrypted under your new key."
          : "Enter the one-time master recovery code you saved. Every encrypted file will be decrypted and re-encrypted under your new key, and a new master code will replace this one."}</p>
        <label htmlFor="reset-secret-value">{resetCase === "current" ? "Current symmetric key" : "Master recovery code"}</label>
        <input id="reset-secret-value" type="password" autoComplete="off" value={secretValue} onChange={event => { setSecretValue(event.target.value); setError(""); }} required />
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => goTo("email")}>Back</button><button className="run-button" type="submit" disabled={busy}>{busy ? "Resetting..." : "Reset my key"}</button></div>
      </form>}
      {mode === "identity" && <form onSubmit={submitIdentity}>
        <IdentityStep security={security} method={identityMethod} setMethod={setIdentityMethod} answers={answers} setAnswers={setAnswers}
          phoneCode={phoneCode} setPhoneCode={setPhoneCode} phoneCodeRequested={phoneCodeRequested} setPhoneCodeRequested={setPhoneCodeRequested} setError={setError} />
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => goTo("email")}>Back</button><button className="run-button" type="submit">Continue</button></div>
      </form>}
      {mode === "warning" && <form key={warning} onSubmit={submitWarning}>
        <p className="key-warning" role="alert">{warning === 1 ? "Every file encrypted so far will STAY encrypted under your old key -- your new key will not open them." : warning === 2 ? "Unless you later recover the old key or master code, those files remain unreadable -- there is no other way in." : "Final warning: continuing replaces your symmetric key right now."}</p>
        <label className="key-confirmation"><input type="checkbox" checked={acknowledged} onChange={event => setAcknowledged(event.target.checked)} required />{warning === 1 ? "I understand my old files stay locked under the old key." : warning === 2 ? "I understand only the old key or master code can ever unlock them." : "I choose to reset my symmetric key."}</label>
        {warning === 3 && <><label htmlFor="confirm-reset-key">Type RESET to confirm</label><input id="confirm-reset-key" value={confirmText} onChange={event => setConfirmText(event.target.value)} autoComplete="off" required pattern="RESET" /></>}
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => dialog.current?.close()}>Cancel</button><button className="run-button key-danger-button" type="submit" disabled={busy || !acknowledged || (warning === 3 && confirmText !== "RESET")}>{busy ? "Resetting..." : warning === 3 ? "Reset my key" : "Next warning"}</button></div>
      </form>}
      {mode === "key" && <>
        <p className="key-warning">Copy and save your key now. It cannot be shown again after you close this window.</p>
        <label htmlFor="symmetric-key-display">Symmetric key</label>
        <div className="key-copy-row">
          <textarea id="symmetric-key-display" className="key-value" value={displayKey} readOnly rows={3} spellCheck={false} />
          <button className="pill" type="button" onClick={() => copyValue("symmetric-key-display", displayKey)}><Copy size={15} />Copy key</button>
        </div>
        {displayRecoveryCode && <>
          <label htmlFor="recovery-code-display">Master recovery code (one-time)</label>
          <div className="key-copy-row">
            <textarea id="recovery-code-display" className="key-value" value={displayRecoveryCode} readOnly rows={2} spellCheck={false} />
            <button className="pill" type="button" onClick={() => copyValue("recovery-code-display", displayRecoveryCode)}><Copy size={15} />Copy code</button>
          </div>
          <p className="encryption-hint">If you ever forget your key, this master code is the only way to reset it while keeping your encrypted files readable -- save it separately from the key.</p>
        </>}
        <label className="key-confirmation"><input type="checkbox" checked={savedKey} onChange={event => setSavedKey(event.target.checked)} />I have copied and saved my key{displayRecoveryCode ? " and master code" : ""}.</label>
        <div className="dialog-actions"><button className="run-button" type="button" disabled={!savedKey} onClick={() => dialog.current?.close()}>Done</button></div>
      </>}
      {error && <p className="upload-error" role="alert">{error}</p>}
      {notice && <p className="status-note" role="status">{notice}</p>}
    </dialog>
  </>;
}

function rowsToRecord(rows: { question: string; answer: string }[]): Record<string, string> {
  const record: Record<string, string> = {};
  for (const row of rows) if (row.question.trim()) record[row.question.trim()] = row.answer;
  return record;
}

// RQ5: generic, commonly-used security questions offered in the dropdown -- answers are still freeform text.
const GENERIC_SECURITY_QUESTIONS = [
  "What was the name of your first pet?",
  "What is your mother's maiden name?",
  "What was the name of your elementary school?",
  "What city were you born in?",
  "What was the make and model of your first car?",
  "What is your favorite book?",
  "What was your childhood nickname?",
  "What street did you grow up on?",
  "What was your favorite food as a child?",
  "Who was your childhood best friend?",
];

function QuestionAnswerFields({ rows, setRows }: {
  rows: { question: string; answer: string }[];
  setRows: (rows: { question: string; answer: string }[]) => void;
}) {
  return <div className="question-answer-fields">
    {rows.map((row, index) => {
      // Each row only offers questions not already chosen in another row, so the same question can't be
      // picked twice (the backend stores these in a dict keyed by question text -- a duplicate would
      // silently collapse into one entry).
      const chosenElsewhere = rows.filter((_, i) => i !== index).map(item => item.question);
      const options = GENERIC_SECURITY_QUESTIONS.filter(question => question === row.question || !chosenElsewhere.includes(question));
      return <div className="question-answer-row" key={index}>
        <label htmlFor={`security-question-${index}`}>Question {index + 1}</label>
        <select id={`security-question-${index}`} value={row.question}
                onChange={event => setRows(rows.map((item, i) => i === index ? { ...item, question: event.target.value } : item))} required>
          <option value="" disabled>Choose a security question</option>
          {options.map(question => <option key={question} value={question}>{question}</option>)}
        </select>
        <label htmlFor={`security-answer-${index}`}>Answer</label>
        <input id={`security-answer-${index}`} value={row.answer}
               onChange={event => setRows(rows.map((item, i) => i === index ? { ...item, answer: event.target.value } : item))} required />
        {rows.length > 1 && <button className="pill" type="button" onClick={() => setRows(rows.filter((_, i) => i !== index))}>Remove</button>}
      </div>;
    })}
    {rows.length < 5 && <button className="pill" type="button" onClick={() => setRows([...rows, { question: "", answer: "" }])}>Add another question</button>}
  </div>;
}

// RQ5: setting up security questions for the first time needs no gate (nothing to protect yet). RQ9:
// replacing existing ones needs the bound-email code plus identity proof (the OLD questions, or phone if
// forgotten) first -- same shared gate as resetting the symmetric key and lifting an account hold.
function SecurityQuestionsControls({ security }: { security: Security }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [mode, setMode] = useState<"setup" | "email" | "identity" | "newQuestions" | null>(null);
  const [rows, setRows] = useState([{ question: "", answer: "" }]);
  const [emailCode, setEmailCode] = useState("");
  const [emailRequested, setEmailRequested] = useState(false);
  const [identityMethod, setIdentityMethod] = useState<"questions" | "phone">("questions");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [phoneCode, setPhoneCode] = useState("");
  const [phoneCodeRequested, setPhoneCodeRequested] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (mode) {
      if (!dialog.current?.open) dialog.current?.showModal();
      heading.current?.focus();
    }
  }, [mode]);

  function clearDialog() {
    setRows([{ question: "", answer: "" }]);
    setEmailCode(""); setEmailRequested(false);
    setIdentityMethod("questions"); setAnswers({}); setPhoneCode(""); setPhoneCodeRequested(false);
    setBusy(false); setError("");
    setMode(null);
  }

  function goTo(next: NonNullable<typeof mode>) { setError(""); setMode(next); }

  function startSetup() { setRows([{ question: "", answer: "" }]); goTo("setup"); }
  function startReset() {
    setEmailCode(""); setEmailRequested(false);
    setIdentityMethod("questions"); setAnswers({}); setPhoneCode(""); setPhoneCodeRequested(false);
    goTo("email");
  }

  async function submitSetup(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      await security.setupSecurityQuestions(rowsToRecord(rows));
      dialog.current?.close();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not set up security questions.");
    } finally {
      setBusy(false);
    }
  }

  function submitEmail(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!emailCode.trim()) { setError("Enter the code from your bound email."); return; }
    goTo("identity");
  }

  function submitIdentity(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setRows([{ question: "", answer: "" }]);
    goTo("newQuestions");
  }

  async function submitNewQuestions(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      await security.resetSecurityQuestions(emailCode, rowsToRecord(rows),
        identityMethod === "questions" ? answers : undefined,
        identityMethod === "phone" ? phoneCode : undefined);
      dialog.current?.close();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not reset your security questions.");
    } finally {
      setBusy(false);
    }
  }

  const title = mode === "setup" ? "Set up security questions"
    : mode === "email" ? "Confirm through your email"
    : mode === "identity" ? "Confirm your identity"
    : "Choose new security questions";

  return <>
    <div className="encryption-actions" role="group" aria-label="Security question actions">
      {security.hasSecurityQuestions === false && <button className="pill" type="button" onClick={startSetup}><ShieldCheck size={15} />Setup security questions</button>}
      {security.hasSecurityQuestions === true && <button className="pill" type="button" onClick={startReset}><ShieldAlert size={15} />Reset security questions</button>}
    </div>
    <p className="encryption-hint">Used to prove your identity when resetting your symmetric key or lifting an account hold.</p>
    <dialog ref={dialog} className="auth-dialog key-dialog" aria-labelledby="questions-dialog-title" onClose={clearDialog}>
      <button className="close-dialog" type="button" aria-label="Close dialog" onClick={() => dialog.current?.close()}><X size={20} /></button>
      <h2 ref={heading} tabIndex={-1} id="questions-dialog-title">{title}</h2>
      {mode === "setup" && <form onSubmit={submitSetup}>
        <QuestionAnswerFields rows={rows} setRows={setRows} />
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => dialog.current?.close()}>Cancel</button><button className="run-button" type="submit" disabled={busy}>{busy ? "Saving..." : "Save"}</button></div>
      </form>}
      {mode === "email" && <form onSubmit={submitEmail}>
        <p>Approve this reset using your account's bound email.</p>
        {!emailRequested ? <button className="run-button" type="button" onClick={() => {
            security.requestKeyResetConfirmation().then(() => setEmailRequested(true))
              .catch(failure => setError(failure instanceof Error ? failure.message : "Could not send a code."));
          }}>Request email code</button> : <>
          <label htmlFor="questions-email-code">Email confirmation code</label><input id="questions-email-code" autoComplete="one-time-code" value={emailCode} onChange={event => setEmailCode(event.target.value)} required />
          <button className="run-button" type="submit">Continue</button>
        </>}
      </form>}
      {mode === "identity" && <form onSubmit={submitIdentity}>
        <IdentityStep security={security} method={identityMethod} setMethod={setIdentityMethod} answers={answers} setAnswers={setAnswers}
          phoneCode={phoneCode} setPhoneCode={setPhoneCode} phoneCodeRequested={phoneCodeRequested} setPhoneCodeRequested={setPhoneCodeRequested} setError={setError} />
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => goTo("email")}>Back</button><button className="run-button" type="submit">Continue</button></div>
      </form>}
      {mode === "newQuestions" && <form onSubmit={submitNewQuestions}>
        <p>Choose new security questions and answers.</p>
        <QuestionAnswerFields rows={rows} setRows={setRows} />
        <div className="dialog-actions"><button className="run-button" type="submit" disabled={busy}>{busy ? "Saving..." : "Save new questions"}</button></div>
      </form>}
      {error && <p className="upload-error" role="alert">{error}</p>}
    </dialog>
  </>;
}

// RQ6: binds a phone number as the fallback identity proof. Replacing an already-bound phone number (RQ10's
// probation period) is a separate, larger epic and is not covered here.
function PhoneControls({ security }: { security: Security }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [mode, setMode] = useState<"add" | "verify" | null>(null);
  const [phoneNumber, setPhoneNumber] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (mode) {
      if (!dialog.current?.open) dialog.current?.showModal();
      heading.current?.focus();
    }
  }, [mode]);

  function clearDialog() { setPhoneNumber(""); setCode(""); setBusy(false); setError(""); setMode(null); }

  async function submitPhone(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      await security.requestPhoneVerification(phoneNumber);
      setCode("");
      setMode("verify");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not send a verification code.");
    } finally {
      setBusy(false);
    }
  }

  async function submitCode(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      await security.verifyPhoneNumber(code);
      dialog.current?.close();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Wrong verification code.");
    } finally {
      setBusy(false);
    }
  }

  return <>
    <div className="encryption-actions" role="group" aria-label="Phone number actions">
      {!security.identity?.hasPhoneNumber
        ? <button className="pill" type="button" onClick={() => { setPhoneNumber(""); setMode("add"); }}><Phone size={15} />Add phone number</button>
        : <span className="encryption-hint">A phone number is bound to your account.</span>}
    </div>
    <p className="encryption-hint">Used as a fallback to prove your identity if you forget your security questions.</p>
    <dialog ref={dialog} className="auth-dialog key-dialog" aria-labelledby="phone-dialog-title" onClose={clearDialog}>
      <button className="close-dialog" type="button" aria-label="Close dialog" onClick={() => dialog.current?.close()}><X size={20} /></button>
      <h2 ref={heading} tabIndex={-1} id="phone-dialog-title">{mode === "verify" ? "Confirm your phone number" : "Add a phone number"}</h2>
      {mode === "add" && <form onSubmit={submitPhone}>
        <label htmlFor="phone-number">Phone number</label><input id="phone-number" type="tel" autoComplete="tel" placeholder="+1 555 123 4567" value={phoneNumber} onChange={event => setPhoneNumber(event.target.value)} required />
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => dialog.current?.close()}>Cancel</button><button className="run-button" type="submit" disabled={busy}>{busy ? "Sending..." : "Send code"}</button></div>
      </form>}
      {mode === "verify" && <form onSubmit={submitCode}>
        <p>Enter the verification code texted to {phoneNumber}.</p>
        <label htmlFor="phone-verify-code">Verification code</label><input id="phone-verify-code" autoComplete="one-time-code" inputMode="numeric" value={code} onChange={event => setCode(event.target.value)} required />
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => setMode("add")}>Back</button><button className="run-button" type="submit" disabled={busy}>{busy ? "Confirming..." : "Confirm"}</button></div>
      </form>}
      {error && <p className="upload-error" role="alert">{error}</p>}
    </dialog>
  </>;
}

// RQ12 (half hold): a button to place the account on hold (3x explicit confirmation), and to lift it again
// (RQ5: bound-email code + identity proof -- the same shared gate used above).
function AccountHoldControls({ security }: { security: Security }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [mode, setMode] = useState<"warning" | "email" | "identity" | null>(null);
  const [warning, setWarning] = useState(1);
  const [acknowledged, setAcknowledged] = useState(false);
  const [emailCode, setEmailCode] = useState("");
  const [emailRequested, setEmailRequested] = useState(false);
  const [identityMethod, setIdentityMethod] = useState<"questions" | "phone">("questions");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [phoneCode, setPhoneCode] = useState("");
  const [phoneCodeRequested, setPhoneCodeRequested] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (mode) {
      if (!dialog.current?.open) dialog.current?.showModal();
      heading.current?.focus();
    }
  }, [mode, warning]);

  function clearDialog() {
    setWarning(1); setAcknowledged(false);
    setEmailCode(""); setEmailRequested(false);
    setIdentityMethod("questions"); setAnswers({}); setPhoneCode(""); setPhoneCodeRequested(false);
    setBusy(false); setError(""); setMode(null);
  }

  function goTo(next: NonNullable<typeof mode>) { setError(""); setMode(next); }

  function startHold() { setWarning(1); setAcknowledged(false); goTo("warning"); }
  function startLift() {
    setEmailCode(""); setEmailRequested(false);
    setIdentityMethod("questions"); setAnswers({}); setPhoneCode(""); setPhoneCodeRequested(false);
    goTo("email");
  }

  async function submitWarning(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!acknowledged) return;
    if (warning < 3) { setWarning(current => current + 1); setAcknowledged(false); return; }
    setBusy(true); setError("");
    try {
      await security.placeAccountOnHold();
      dialog.current?.close();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not place your account on hold.");
    } finally {
      setBusy(false);
    }
  }

  function submitEmail(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!emailCode.trim()) { setError("Enter the code from your bound email."); return; }
    goTo("identity");
  }

  async function submitIdentity(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      await security.liftAccountHold(emailCode,
        identityMethod === "questions" ? answers : undefined,
        identityMethod === "phone" ? phoneCode : undefined);
      dialog.current?.close();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not lift the hold.");
    } finally {
      setBusy(false);
    }
  }

  const onHold = !!security.identity?.onHold;
  const title = mode === "warning" ? `Place account on hold: warning ${warning} of 3`
    : mode === "email" ? "Confirm through your email"
    : "Confirm your identity";

  return <>
    <div className="encryption-actions" role="group" aria-label="Account hold actions">
      {!onHold
        ? <button className="pill" type="button" onClick={startHold}><ShieldAlert size={15} />Place account on hold</button>
        : <button className="pill" type="button" onClick={startLift}><ShieldCheck size={15} />Lift account hold</button>}
    </div>
    <p className="encryption-hint">{onHold
      ? "Your account is on hold: decrypting files, resetting your symmetric key, and changing your bound email are blocked. Encrypting files, and changing your phone number or password, are still allowed."
      : "Blocks decryption, resetting your symmetric key, and changing your bound email until you lift it. Use this if you suspect your account is compromised."}</p>
    <dialog ref={dialog} className="auth-dialog key-dialog" aria-labelledby="hold-dialog-title" onClose={clearDialog}>
      <button className="close-dialog" type="button" aria-label="Close dialog" onClick={() => dialog.current?.close()}><X size={20} /></button>
      <h2 ref={heading} tabIndex={-1} id="hold-dialog-title">{title}</h2>
      {mode === "warning" && <form key={warning} onSubmit={submitWarning}>
        <p className="key-warning" role="alert">{warning === 1 ? "While on hold, you will not be able to decrypt files, reset your symmetric key, or change your bound email." : warning === 2 ? "If you have lost your phone for your bound phone number, do not choose this option -- you may not be able to lift the hold." : "Final warning: continuing places your account on hold right now."}</p>
        <label className="key-confirmation"><input type="checkbox" checked={acknowledged} onChange={event => setAcknowledged(event.target.checked)} required />{warning === 1 ? "I understand what will be blocked." : warning === 2 ? "I understand the phone number warning." : "I choose to place my account on hold."}</label>
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => dialog.current?.close()}>Cancel</button><button className="run-button key-danger-button" type="submit" disabled={busy || !acknowledged}>{busy ? "Placing hold..." : warning === 3 ? "Place my account on hold" : "Next warning"}</button></div>
      </form>}
      {mode === "email" && <form onSubmit={submitEmail}>
        <p>Approve lifting this hold using your account's bound email.</p>
        {!emailRequested ? <button className="run-button" type="button" onClick={() => {
            security.requestKeyResetConfirmation().then(() => setEmailRequested(true))
              .catch(failure => setError(failure instanceof Error ? failure.message : "Could not send a code."));
          }}>Request email code</button> : <>
          <label htmlFor="hold-email-code">Email confirmation code</label><input id="hold-email-code" autoComplete="one-time-code" value={emailCode} onChange={event => setEmailCode(event.target.value)} required />
          <button className="run-button" type="submit">Continue</button>
        </>}
      </form>}
      {mode === "identity" && <form onSubmit={submitIdentity}>
        <IdentityStep security={security} method={identityMethod} setMethod={setIdentityMethod} answers={answers} setAnswers={setAnswers}
          phoneCode={phoneCode} setPhoneCode={setPhoneCode} phoneCodeRequested={phoneCodeRequested} setPhoneCodeRequested={setPhoneCodeRequested} setError={setError} />
        <div className="dialog-actions"><button className="pill" type="button" onClick={() => goTo("email")}>Back</button><button className="run-button" type="submit" disabled={busy}>{busy ? "Lifting hold..." : "Lift hold"}</button></div>
      </form>}
      {error && <p className="upload-error" role="alert">{error}</p>}
    </dialog>
  </>;
}
