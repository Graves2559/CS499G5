import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Settings } from "lucide-react";
import type { AIModel, ChatData, InputType, OutputType, Preferences, ProcessingOptions } from "./types";
import { uploadProblem } from "./domain/uploads";
import { useFileUrl } from "./hooks/useFileUrl";
import { useAuth } from "./application/useAuth";
import { useFiles } from "./application/useFiles";
import { useSecurity } from "./application/useSecurity";
import { useChats } from "./application/useChats";
import { api } from "./infrastructure/api";
import { guestChats } from "./infrastructure/guestChats";
import { createOutputPdf } from "./createOutputPdf";
import InputPanel from "./components/InputPanel";
import OutputPanel from "./components/OutputPanel";
import AuthModal from "./components/AuthModal";
import ChatSidebar from "./components/ChatSidebar";
import SettingsModal from "./components/SettingsModal";

export default function Home() {
  const [input, setInput] = useState<InputType>("File");
  const [outputType, setOutputType] = useState<OutputType>("Text");
  const [text, setText] = useState("");
  const [ocrText, setOcrText] = useState("");
  const [summary, setSummary] = useState("");
  const [models, setModels] = useState<AIModel[]>([]);
  const [selectedModel, setSelectedModel] = useState("");
  const [selectedOcrModel, setSelectedOcrModel] = useState("");
  const [processingOptions, setProcessingOptions] = useState<ProcessingOptions>({
    volume: 100,
    pdf: false,
    prompt: "",
  });
  const [inputFile, setInputFile] = useState<File | null>(null);
  const [outputPdf, setOutputPdf] = useState<File | null>(null);
  const isPdf = !!inputFile && (inputFile.type === "application/pdf" || (inputFile.type === "" && /\.pdf$/i.test(inputFile.name)));
  const imageUrl = useFileUrl(isPdf ? null : inputFile);
  const [error, setError] = useState("");
  const [word, setWord] = useState("");
  const [status, setStatus] = useState("");
  const [processing, setProcessing] = useState(false);
  const [authMode, setAuthMode] = useState<"signin" | "signup">("signin");
  const [authNotice, setAuthNotice] = useState("");
  const [preferences, setPreferences] = useState<Preferences>({ lossless: true, background: "#0b0610" });
  const dialog = useRef<HTMLDialogElement>(null);
  const settingsDialog = useRef<HTMLDialogElement>(null);

  // The one place where the application layer is connected to the infrastructure (the server gateway).
  const auth = useAuth(api);
  const files = useFiles(api, !!auth.user, setError);
  const security = useSecurity(api, !!auth.user);
  // Signed in, chats are kept on the server; signed out, in this browser. Either way they survive a refresh.
  const chats = useChats(auth.user ? api : guestChats, setError);
  // The open chat's title and the input file's saved copy, remembered so later saves update the same chat.
  const chatMeta = useRef<{ title: string; fileName?: string; fileEntryId?: string }>({ title: "" });

  useEffect(() => {
    api.listModels().then(availableModels => {
      setModels(availableModels);
      setSelectedModel(availableModels.find(model => model.available && model.kind === "summarizer")?.id ?? "");
      setSelectedOcrModel(availableModels.find(model => model.available && model.kind === "ocr")?.id ?? "");
    }).catch(() => setError("AI models could not be loaded."));
  }, []);

  async function signIn(username: string, password: string) { await auth.signIn(username, password); dialog.current?.close(); }
  async function signUp(username: string, email: string, password: string) { await auth.signUp(username, email, password); }
  async function verifySignUp(username: string, code: string) { await auth.verifySignUp(username, code); dialog.current?.close(); }
  async function resendSignUpCode(username: string) { await auth.resendSignUpCode(username); }
  async function signOut() {
    await auth.signOut();
    // Clear what the previous user had on screen
    setText(""); setOcrText(""); setSummary(""); setInputFile(null); setOutputPdf(null);
    setStatus(""); setError("");
    chatMeta.current = { title: "" };
  }

  function newChat() {
    if (processing) return;
    chats.startNew();
    chatMeta.current = { title: "" };
    setInput("File"); setText(""); setOcrText(""); setSummary(""); setInputFile(null); setOutputPdf(null);
    setOutputType("Text"); setStatus(""); setError(""); setWord("");
  }

  async function openChat(id: string) {
    if (processing) return;
    const chat = await chats.open(id);
    if (!chat) return;
    const { data } = chat;
    chatMeta.current = { title: chat.title, fileName: data.fileName, fileEntryId: data.fileEntryId };
    setInput(data.input); setText(data.text); setOcrText(data.ocrText); setSummary(data.summary);
    setOutputType(data.outputType); setOutputPdf(null); setInputFile(null); setError(""); setStatus(""); setWord("");
    // The uploaded file is only brought back when its saved copy can still be read (signed in, not locked).
    const saved = data.fileEntryId ? files.entries.find(entry => entry.id === data.fileEntryId) : undefined;
    if (data.input === "File" && saved) {
      try {
        const content = await files.contentOf(saved);
        setInputFile(new File([content], data.fileName ?? saved.name, { type: saved.mimeType || content.type }));
      } catch { setStatus("This chat's original file could not be loaded. Its text is shown below."); }
    }
  }

  const activeFile = input === "File" ? inputFile : null;
  const previewOriginalPdf = outputType === "PDF" && !processingOptions.pdf && isPdf && (!outputPdf || outputPdf === activeFile);
  const canRun = (input === "Texts" ? !!text.trim() : !!activeFile) && !processing;

  function chooseFile(candidate?: File) {
    if (!candidate) return;
    const candidateIsPdf = candidate.type === "application/pdf" || (candidate.type === "" && /\.pdf$/i.test(candidate.name));
    const problem = uploadProblem(candidateIsPdf ? "PDF" : "Image", candidate);
    if (problem) { setError(problem); return; }
    setInputFile(candidate);
    setOutputPdf(null);
    chats.startNew();
    chatMeta.current = { title: "", fileName: candidate.name, fileEntryId: files.storeFile("input", candidate) };
    setOcrText("");
    setSummary("");
    setOutputType("Text");
    setError(""); setStatus("");
  }

  async function summarize(content: Blob, filename: string, operation: "llm" | "ocr" | "both", busyMessage: string) {
    setProcessing(true); setStatus(busyMessage); setError("");
    if (processingOptions.pdf || operation !== "ocr") setOutputPdf(null);
    try {
      const outputName = operation === "ocr" ? "ocr.txt" : "summary.txt";
      const result = await api.process({
        operation,
        outputEntryId: "output-text",
        outputParentId: "output",
        outputName,
        ocrModelId: operation !== "llm" ? selectedOcrModel : undefined,
        llmModelId: operation !== "ocr" ? selectedModel : undefined,
        content,
        filename,
        symmetricKey: files.keyForEntry("output-text"),
      });
      files.recordServerText("output", result.data, outputName);
      if (operation === "ocr") {
        setOcrText(result.data);
        setSummary("");
        setOutputType("Text");
        setStatus("OCR complete. Click Summarize below the recognized text when ready.");
      } else {
        setSummary(result.data);
        setOutputType("Summary");
        setStatus("Summary ready.");
      }
      saveChat(operation, result.data);
      if (processingOptions.pdf) {
        setStatus("Creating PDF...");
        try {
          const pdf = await createOutputPdf(result.data, operation === "ocr" ? "ocr.pdf" : "summary.pdf");
          setOutputPdf(pdf);
          files.storeFile("output", pdf);
          setOutputType("PDF");
          setStatus(operation === "ocr"
            ? "OCR PDF ready. Select Text to review or summarize it."
            : "Summary PDF ready.");
        } catch {
          setError("The text is ready, but the PDF could not be created. You can still view the text.");
          setStatus("");
        }
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not process this.");
      setStatus("");
    } finally {
      setProcessing(false);
    }
  }

  function saveChat(operation: "llm" | "ocr" | "both", resultText: string) {
    const fromText = input === "Texts";
    const data: ChatData = {
      input,
      text: fromText ? text : "",
      ocrText: operation === "ocr" ? resultText : fromText ? text : ocrText,
      summary: operation === "ocr" ? "" : resultText,
      outputType: operation === "ocr" ? "Text" : "Summary",
      fileName: fromText ? undefined : chatMeta.current.fileName,
      fileEntryId: fromText ? undefined : chatMeta.current.fileEntryId,
    };
    if (!chatMeta.current.title) chatMeta.current.title = (fromText ? text.trim() : inputFile?.name ?? "").slice(0, 60);
    void chats.save(chatMeta.current.title, data);
  }

  async function run() {
    setWord("");
    setError("");
    setStatus("");
    if (input === "Texts") {
      files.storeText("input", text);
      setOcrText(text);
      if (!selectedModel) { setError("No summarizer model is available."); return; }
      await summarize(new Blob([text], { type: "text/plain" }), "input.txt", "llm", "Summarizing...");
      return;
    }

    if (!activeFile) return;
    if (previewOriginalPdf) {
      files.storeFile("output", activeFile);
      setOutputPdf(activeFile);
      setStatus("PDF ready.");
      return;
    }
    if (!selectedOcrModel) { setError("No OCR model is available."); return; }

    // Keep uploaded PDFs available while showing the recognized text.
    files.storeFile("output", activeFile);
    setOutputPdf(isPdf ? activeFile : null);
    await summarize(activeFile, activeFile.name, "ocr", "Extracting text...");
  }

  async function summarizeOcrText() {
    if (!ocrText.trim()) {
      setError("Run OCR before summarizing.");
      return;
    }
    if (!selectedModel) {
      setError("No summarizer model is available.");
      return;
    }
    await summarize(new Blob([ocrText], { type: "text/plain" }), "ocr.txt", "llm", "Summarizing...");
  }

  return <div className="app-shell" style={{ "--background": preferences.background } as CSSProperties}>
    <header className="topbar">
      <a className="brand" href="/" aria-label="ClosedAI home"><span className="brand-orb" />ClosedAI</a>
      {auth.user
        ? <div className="account"><span className="account-name">{auth.user}</span><button className="pill login" onClick={signOut}>Log out</button></div>
        : <button className="pill login" onClick={() => { setAuthMode("signin"); setAuthNotice(""); setWord(""); dialog.current?.showModal(); }}>Login</button>}
    </header>
    <div className="workspace">
      <ChatSidebar chats={chats} onNew={newChat} onOpen={id => { void openChat(id); }} />
      <main className="panels">
        <InputPanel
          input={input}
          text={text}
          activeFile={activeFile}
          imageUrl={imageUrl}
          error={error}
          status={status}
          canRun={canRun}
          runLabel={input === "Texts" ? "Summarize" : previewOriginalPdf ? "Show PDF" : "Run OCR"}
          models={models}
          selectedModel={selectedModel}
          selectedOcrModel={selectedOcrModel}
          onSelectModel={setSelectedModel}
          onSelectOcrModel={setSelectedOcrModel}
          processingOptions={processingOptions}
          onProcessingOptionsChange={setProcessingOptions}
          onTypeChange={type => { chats.startNew(); chatMeta.current = { title: "" }; setInput(type); setOcrText(""); setSummary(""); setOutputPdf(null); setOutputType(type === "Texts" ? "Summary" : "Text"); setError(""); setStatus(""); }}
          onTextChange={setText}
          onFileChange={chooseFile}
          onRemoveFile={() => { chats.startNew(); chatMeta.current = { title: "" }; setInputFile(null); setOcrText(""); setSummary(""); setOutputPdf(null); setOutputType("Text"); setError(""); setStatus(""); }}
          onImageError={() => { setError("This image could not be opened. Please choose another image."); setInputFile(null); setOcrText(""); setSummary(""); setOutputPdf(null); setOutputType("Text"); }}
          onRun={run}
        />
        <OutputPanel
          outputType={outputType}
          setOutputType={setOutputType}
          summary={summary}
          ocrText={ocrText}
          canSummarize={!!ocrText.trim() && !!selectedModel}
          processing={processing}
          onSummarize={() => { void summarizeOcrText(); }}
          outputPdf={outputPdf}
          word={word}
          setWord={setWord}
        />
      </main>
    </div>
    <button className="settings-launcher pill" onClick={() => { setWord(""); settingsDialog.current?.showModal(); }} aria-haspopup="dialog"><Settings size={19} />Settings</button>
    <SettingsModal
      dialogRef={settingsDialog}
      preferences={preferences}
      onChange={setPreferences}
      files={files}
      security={security}
      volume={processingOptions.volume}
      onVolumeChange={volume => setProcessingOptions(current => ({ ...current, volume }))}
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
