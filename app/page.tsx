import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Plus, Settings } from "lucide-react";
import type { AIModel, InputType, OutputType, Preferences, ProcessingOptions } from "./types";
import { uploadProblem } from "./domain/uploads";
import { useFileUrl } from "./hooks/useFileUrl";
import { useAuth } from "./application/useAuth";
import { useFiles } from "./application/useFiles";
import { api } from "./infrastructure/api";
import InputPanel from "./components/InputPanel";
import OutputPanel from "./components/OutputPanel";
import AuthModal from "./components/AuthModal";
import SettingsModal from "./components/SettingsModal";
import ModelSelector from "./components/ModelSelector";

export default function Home() {
  const [input, setInput] = useState<InputType>("Image");
  const [outputType, setOutputType] = useState<OutputType>("Summary");
  const [text, setText] = useState("");
  const [summary, setSummary] = useState("");
  const [models, setModels] = useState<AIModel[]>([]);
  const [selectedModel, setSelectedModel] = useState("");
  const [processingOptions, setProcessingOptions] = useState<ProcessingOptions>({
    ocr: true,
    llm: true,
    volume: 100,
    pdf: false,
    prompt: "",
  });
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [pdfFile, setPdfFile] = useState<File | null>(null);
  const [outputImage, setOutputImage] = useState<File | null>(null);
  const [outputPdf, setOutputPdf] = useState<File | null>(null);
  const imageUrl = useFileUrl(imageFile);
  const [error, setError] = useState("");
  const [word, setWord] = useState("");
  const [status, setStatus] = useState("");
  const [processing, setProcessing] = useState(false);
  const [authMode, setAuthMode] = useState<"signin" | "signup">("signin");
  const [authNotice, setAuthNotice] = useState("");
  const [preferences, setPreferences] = useState<Preferences>({ encryption: false, lossless: true, background: "#0b0610" });
  const dialog = useRef<HTMLDialogElement>(null);
  const settingsDialog = useRef<HTMLDialogElement>(null);

  // The one place where the application layer is connected to the infrastructure (the server gateway).
  const auth = useAuth(api);
  const files = useFiles(api, !!auth.user, setError);

  useEffect(() => {
    api.listModels().then(availableModels => {
      setModels(availableModels);
      setSelectedModel(availableModels.find(model => model.available && model.kind === "summarizer")?.id ?? "");
    }).catch(() => setError("AI models could not be loaded."));
  }, []);

  async function signIn(username: string, password: string) { await auth.signIn(username, password); dialog.current?.close(); }
  async function signUp(username: string, email: string, password: string) { await auth.signUp(username, email, password); }
  async function verifySignUp(username: string, code: string) { await auth.verifySignUp(username, code); dialog.current?.close(); }
  async function resendSignUpCode(username: string) { await auth.resendSignUpCode(username); }
  async function signOut() {
    await auth.signOut();
    // Clear what the previous user had on screen
    setText(""); setSummary(""); setImageFile(null); setPdfFile(null); setOutputImage(null); setOutputPdf(null);
    setStatus(""); setError("");
  }

  const activeFile = input === "PDF" ? pdfFile : imageFile;
  const canRun = (input === "Texts" || !!activeFile) && !processing;

  function chooseFile(candidate?: File) {
    if (!candidate) return;
    const problem = uploadProblem(input === "PDF" ? "PDF" : "Image", candidate);
    if (problem) { setError(problem); return; }
    if (input === "PDF") setPdfFile(candidate); else setImageFile(candidate);
    files.storeFile("input", candidate);
    setError(""); setStatus("");
  }

  // The OCR model isn't user-selectable yet (unlike the LLM summarizer above it) -- rapidocr-standard covers
  // the common case of printed/standard-font text.
  const OCR_MODEL_ID = "rapidocr-standard";

  async function summarize(content: Blob, filename: string, operation: "llm" | "ocr" | "both", busyMessage: string) {
    setProcessing(true); setStatus(busyMessage); setError("");
    try {
      const result = await api.process({
        operation,
        outputEntryId: "output-text",
        outputParentId: "output",
        outputName: "summary.txt",
        ocrModelId: operation !== "llm" ? OCR_MODEL_ID : undefined,
        llmModelId: operation !== "ocr" ? selectedModel : undefined,
        content,
        filename,
      });
      files.recordServerText("output", result.data);
      setSummary(result.data);
      setStatus("Summary ready. Select Summary in Output to view it.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not process this.");
      setStatus("");
    } finally {
      setProcessing(false);
    }
  }

  async function run() {
    setWord("");
    if (input === "Texts") {
      files.storeText("input", text);
      if (!processingOptions.llm) {
        // Nothing to run (LLM is off): keep the raw text as its own "summary", like before.
        files.storeText("output", text);
        setSummary(text); setStatus("Text ready. Select Summary in Output to view it.");
        return;
      }
      if (!selectedModel) { setError("No summarizer model is available."); return; }
      await summarize(new Blob([text], { type: "text/plain" }), "input.txt", "llm", "Summarizing...");
      return;
    }

    if (!activeFile) return;
    if (!processingOptions.ocr && !processingOptions.llm) {
      // Neither OCR nor LLM is on: just pass the file through, like before.
      files.storeFile("output", activeFile);
      if (input === "Image") { setOutputImage(activeFile); setStatus("Image ready. Select Image in Output to view it."); }
      else { setOutputPdf(activeFile); setStatus("PDF ready. Select PDF in Output to view or download it."); }
      return;
    }
    if (!processingOptions.ocr) { setError("Enable OCR to extract text from an image or PDF before summarizing."); return; }
    if (processingOptions.llm && !selectedModel) { setError("No summarizer model is available."); return; }

    // The original file stays viewable in the Image/PDF output options; the extracted/summarized text is
    // saved separately (see summarize()) and shown under the Summary output option.
    files.storeFile("output", activeFile);
    if (input === "Image") setOutputImage(activeFile); else setOutputPdf(activeFile);
    const operation = processingOptions.llm ? "both" : "ocr";
    await summarize(activeFile, activeFile.name, operation,
      processingOptions.llm ? "Extracting text and summarizing..." : "Extracting text...");
  }

  return <div className="app-shell" style={{ "--background": preferences.background } as CSSProperties}>
    <header className="topbar">
      <a className="brand" href="/" aria-label="ClosedAI home"><span className="brand-orb" />ClosedAI</a>
      {auth.user
        ? <div className="account"><span className="account-name">{auth.user}</span><button className="pill login" onClick={signOut}>Log out</button></div>
        : <button className="pill login" onClick={() => { setAuthMode("signin"); setAuthNotice(""); setWord(""); dialog.current?.showModal(); }}>Login</button>}
    </header>
    <div className="workspace">
      <aside className="sidebar" aria-label="Recent chats">
        <div className="sidebar-heading"><h2>Recent</h2><button className="pill"><Plus size={13} />New chat</button></div>
      </aside>
      <main className="panels">
        <ModelSelector models={models} selectedModel={selectedModel} onSelect={setSelectedModel} />
        <InputPanel
          input={input}
          text={text}
          activeFile={activeFile}
          imageUrl={imageUrl}
          error={error}
          status={status}
          canRun={canRun}
          processingOptions={processingOptions}
          onProcessingOptionsChange={setProcessingOptions}
          onTypeChange={type => { setInput(type); setError(""); setStatus(""); }}
          onTextChange={setText}
          onFileChange={chooseFile}
          onRemoveFile={() => { input === "PDF" ? setPdfFile(null) : setImageFile(null); setError(""); setStatus(""); }}
          onImageError={() => { setError("This image could not be opened. Please choose another image."); setImageFile(null); }}
          onRun={run}
        />
        <OutputPanel
          outputType={outputType}
          setOutputType={setOutputType}
          summary={summary}
          outputImage={outputImage}
          outputPdf={outputPdf}
          word={word}
          setWord={setWord}
          volume={processingOptions.volume}
          onVolumeChange={volume => setProcessingOptions(current => ({ ...current, volume }))}
        />
      </main>
    </div>
    <button className="settings-launcher pill" onClick={() => { setWord(""); settingsDialog.current?.showModal(); }} aria-haspopup="dialog"><Settings size={19} />Settings</button>
    <SettingsModal
      dialogRef={settingsDialog}
      preferences={preferences}
      onChange={setPreferences}
      files={files}
    />
    <AuthModal
      dialogRef={dialog}
      authMode={authMode}
      setAuthMode={setAuthMode}
      authNotice={authNotice}
      setAuthNotice={setAuthNotice}
      onSignIn={signIn}
      onSignUp={signUp}
      onVerifySignUp={verifySignUp}
      onResendSignUpCode={resendSignUpCode}
    />
  </div>;
}
