import { useEffect, useRef, useState, type Dispatch, type SetStateAction, type RefObject } from "react";
import { X } from "lucide-react";

// Must match the server's resend cooldown (VerificationCode.RESEND_COOLDOWN, 60s): a shorter countdown enables
// "Resend code" while the server still refuses it with "Please wait Ns before requesting another code."
const RESEND_COOLDOWN_SECONDS = 60;

type AuthModalProps = {
  dialogRef: RefObject<HTMLDialogElement | null>;
  authMode: "signin" | "signup";
  setAuthMode: Dispatch<SetStateAction<"signin" | "signup">>;
  authNotice: string;
  setAuthNotice: Dispatch<SetStateAction<string>>;
  onSignIn: (username: string, password: string) => Promise<void>;
  onSignUp: (username: string, email: string, password: string) => Promise<void>;
  onVerifySignUp: (username: string, code: string) => Promise<void>;
  onResendSignUpCode: (username: string) => Promise<void>;
};

export default function AuthModal({ dialogRef, authMode, setAuthMode, authNotice, setAuthNotice, onSignIn, onSignUp, onVerifySignUp, onResendSignUpCode }: AuthModalProps) {
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [verificationCode, setVerificationCode] = useState("");
  const [signupStep, setSignupStep] = useState<"details" | "verification">("details");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);
  const resendTimer = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => () => { if (resendTimer.current) clearInterval(resendTimer.current); }, []);

  function startResendCooldown() {
    setResendCooldown(RESEND_COOLDOWN_SECONDS);
    if (resendTimer.current) clearInterval(resendTimer.current);
    resendTimer.current = setInterval(() => {
      setResendCooldown(seconds => {
        if (seconds <= 1 && resendTimer.current) { clearInterval(resendTimer.current); resendTimer.current = null; }
        return Math.max(0, seconds - 1);
      });
    }, 1000);
  }

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (authMode === "signup" && signupStep === "details" && password !== confirm) { setAuthNotice("The passwords do not match."); return; }
    setBusy(true); setAuthNotice("");
    try {
      if (authMode === "signup" && signupStep === "details") {
        await onSignUp(username.trim(), email.trim(), password);
        setVerificationCode("");
        setSignupStep("verification");
        startResendCooldown();
      } else if (authMode === "signup") {
        await onVerifySignUp(username.trim(), verificationCode.trim());
        setPassword(""); setConfirm(""); setVerificationCode(""); setSignupStep("details");
      } else {
        await onSignIn(username.trim(), password);
      }
    }
    catch (failure) { setAuthNotice(failure instanceof Error ? failure.message : "Something went wrong."); }
    finally { setBusy(false); }
  }

  async function resendCode() {
    setBusy(true); setAuthNotice("");
    try {
      await onResendSignUpCode(username.trim());
      setVerificationCode("");
      setAuthNotice("A new code was sent.");
      startResendCooldown();
    }
    catch (failure) { setAuthNotice(failure instanceof Error ? failure.message : "Could not resend the code."); }
    finally { setBusy(false); }
  }

  return (<dialog ref={dialogRef} className="auth-dialog" aria-labelledby="auth-title" onClose={() => { setSignupStep("details"); setVerificationCode(""); setAuthNotice(""); }} onClick={e => { if (e.target === e.currentTarget) { const bounds = e.currentTarget.getBoundingClientRect(); if (e.clientX < bounds.left || e.clientX > bounds.right || e.clientY < bounds.top || e.clientY > bounds.bottom) dialogRef.current?.close(); } }}>
      <button className="close-dialog" aria-label="Close sign-in dialog" onClick={() => dialogRef.current?.close()}><X size={20} /></button>
      <h2 id="auth-title">{authMode === "signin" ? "Sign in" : signupStep === "verification" ? "Verify your email" : "Create an account"}</h2>
      <form key={authMode === "signup" ? signupStep : "signin"} onSubmit={submit}>
        {authMode === "signup" && signupStep === "verification" ? <>
          <p className="muted-copy">Enter the verification code for {email.trim()}.</p>
          <label htmlFor="auth-verification-code">Email verification code</label>
          <input id="auth-verification-code" type="text" autoComplete="one-time-code" placeholder="Enter verification code" value={verificationCode} onChange={e => setVerificationCode(e.target.value)} aria-describedby="verification-help" required autoFocus />
          <small id="verification-help" className="verification-help">If the verification email is not in your inbox, check your spam or junk folder.</small>
          <button className="run-button auth-submit" type="submit" disabled={busy}>Continue</button>
          <div className="auth-secondary-actions">
            <button className="pill" type="button" disabled={busy || resendCooldown > 0} onClick={resendCode}>{resendCooldown > 0 ? `Resend code (${resendCooldown}s)` : "Resend code"}</button>
            <button className="pill" type="button" disabled={busy} onClick={() => { setSignupStep("details"); setVerificationCode(""); setAuthNotice(""); }}>Back</button>
          </div>
        </> : <>
        <label htmlFor="auth-username">{authMode === "signin" ? "Username or email" : "Username"}</label><input id="auth-username" type="text" autoComplete="username" placeholder={authMode === "signin" ? "Enter your username or email" : "Choose a username"} value={username} onChange={e => setUsername(e.target.value)} required />
        {authMode === "signup" && <>
          <label htmlFor="auth-email">Email</label><input id="auth-email" type="email" autoComplete="email" placeholder="Enter your email" value={email} onChange={e => { setEmail(e.target.value); setVerificationCode(""); }} required />
        </>}
        <label htmlFor="auth-password">Password</label><input id="auth-password" type="password" autoComplete={authMode === "signin" ? "current-password" : "new-password"} placeholder="Enter your password" value={password} onChange={e => setPassword(e.target.value)} required />
        {authMode === "signup" && <><label htmlFor="auth-confirm">Confirm password</label><input id="auth-confirm" type="password" autoComplete="new-password" placeholder="Enter your password again" value={confirm} onChange={e => setConfirm(e.target.value)} aria-invalid={confirm !== "" && confirm !== password} required /></>}
        {authMode === "signup" && <small className="muted-copy">At least 8 characters with an uppercase letter, a lowercase letter, a number and a symbol.</small>}
        <button className="run-button auth-submit" type="submit" disabled={busy}>{authMode === "signin" ? "Sign in" : "Sign up"}</button>
        </>}
      </form>
      <p className="auth-notice" role="status">{authNotice}</p>
      <p className="auth-switch">{authMode === "signin" ? "Don't have an account? " : "Already have an account? "}<button disabled={busy} onClick={() => { setAuthMode(authMode === "signin" ? "signup" : "signin"); setAuthNotice(""); setConfirm(""); setVerificationCode(""); setSignupStep("details"); }}>{authMode === "signin" ? "Sign up" : "Sign in"}</button></p>
    </dialog>);
}
