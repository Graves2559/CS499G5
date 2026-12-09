import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Settings } from "lucide-react";
import type { AIModel, InputType, OutputType, Preferences, ProcessingOptions } from "./types";
import { uploadProblem } from "./domain/uploads";
import { titleFor, type ChatSession } from "./domain/chats";
import { useFileUrl } from "./hooks/useFileUrl";
import { useAuth } from "./application/useAuth";
import { useFiles } from "./application/useFiles";
import { useSecurity } from "./application/useSecurity";
import { useChats } from "./application/useChats";
import { api } from "./infrastructure/api";
import { createOutputPdf } from "./createOutputPdf";
import InputPanel from "./components/InputPanel";
import OutputPanel from "./components/OutputPanel";
import AuthModal from "./components/AuthModal";
import ChatSideBar from "./components/ChatSideBar";
import SettingsModal from "./components/SettingsModal";

export default function Home() {
  const [input, setInput] = useState<InputType>("Image");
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
  const audio = useRef<HTMLAudioElement | null>(null);
  const [speaking, setSpeaking] = useState(false);

  async function toggleSpeech() {
    if (speaking) { audio.current?.pause(); setSpeaking(false); return; }
    const spoken = outputType === "Summary" ? summary : ocrText;
    if (!spoken.trim()) return;
    setSpeaking(true);
    try {
      const player = new Audio(URL.createObjectURL(await api.speak(spoken)));
      player.volume = processingOptions.volume / 100;
      player.onended = () => setSpeaking(false);
      audio.current = player;
      await player.play();
    } catch (failure) {
      setSpeaking(false);
      setError(failure instanceof Error ? failure.message : "Could not read this aloud.");
    }
  }

  // Lets the slider change the volume while audio is playing
  useEffect(() => { if (audio.current) audio.current.volume = processingOptions.volume / 100; }, [processingOptions.volume]);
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
  const [preferences, setPreferences] = useState<Preferences>({ lossless: true, background: "#0b0610" });
  const dialog = useRef<HTMLDialogElement>(null);
  const settingsDialog = useRef<HTMLDialogElement>(null);

  // The one place where the application layer is connected to the infrastructure (the server gateway).
  const auth = useAuth(api);
  const files = useFiles(api, !!auth.user, setError);
  const security = useSecurity(api, !!auth.user);
  // The "Recent" chats for this tab; not yet persisted (see useChats.ts), so they reset on refresh/sign-out.
  const chats = useChats();

  const snapshot = (): ChatSession => ({ input, outputType, text, ocrText, summary, processingOptions, imageFile, pdfFile, outputImage, outputPdf, status });

  function showSession(session: ChatSession | null) {
    if (!session) return;
    setInput(session.input); setOutputType(session.outputType); setText(session.text); setOcrText(session.ocrText); setSummary(session.summary);
    setProcessingOptions(current => ({ ...session.processingOptions, volume: current.volume }));
    setImageFile(session.imageFile); setPdfFile(session.pdfFile); setOutputImage(session.outputImage); setOutputPdf(session.outputPdf);
    setStatus(session.status); setError(""); setWord("");
  }

  function saveChat(changes: Partial<ChatSession>) {
    const after: ChatSession = { ...snapshot(), ...changes };
    chats.commit(after, titleFor(after));
  }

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
    setText(""); setOcrText(""); setSummary(""); setImageFile(null); setPdfFile(null); setOutputImage(null); setOutputPdf(null);
    setStatus(""); setError("");
    showSession(chats.reset());
  }

  const activeFile = input === "PDF" ? pdfFile : imageFile;
  const canRun = (input === "Texts" ? !!text.trim() : !!activeFile) && !processing;

  function chooseFile(candidate?: File) {
    if (!candidate) return;
    const problem = uploadProblem(input === "PDF" ? "PDF" : "Image", candidate);
    if (problem) { setError(problem); return; }
    if (input === "PDF") setPdfFile(candidate); else setImageFile(candidate);
    files.storeFile("input", candidate);
    setOcrText("");
    setSummary("");
    setOutputType("Text");
    setError(""); setStatus("");
  }

  async function summarize(content: Blob, filename: string, operation: "llm" | "ocr" | "both", busyMessage: string) {
    setProcessing(true); setStatus(busyMessage); setError("");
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
        saveChat({ ocrText: result.data, summary: "", outputType: "Text", outputImage: input === "Image" ? imageFile : outputImage, outputPdf: input === "PDF" ? pdfFile : outputPdf });
      } else {
        setSummary(result.data);
        setOutputType("Summary");
        setStatus("Summary ready.");
        saveChat({ summary: result.data, outputType: "Summary" });
      }
      if (processingOptions.pdf) {
        setStatus("Creating PDF...");
        try {
          const pdf = await createOutputPdf(result.data, operation === "ocr" ? "ocr.pdf" : "summary.pdf");
          setOutputPdf(pdf);
          files.storeFile("output", pdf);
          setOutputType("PDF");
          saveChat({ outputPdf: pdf, outputType: "PDF" });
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

  async function run() {
    setWord("");
    setError("");
    setStatus("");
    if (input === "Texts") {
      files.storeText("input", text);
      if (!selectedModel) { setError("No summarizer model is available."); return; }
      await summarize(new Blob([text], { type: "text/plain" }), "input.txt", "llm", "Summarizing...");
      return;
    }

    if (!activeFile) return;
    if ((outputType === "Image" && input !== "Image") || (outputType === "PDF" && input !== "PDF")) {
      setError("Choose the matching output type, or select Text to run OCR.");
      return;
    }
    if (outputType === "Image" && input === "Image") {
      files.storeFile("output", activeFile);
      setOutputImage(activeFile);
      setStatus("Image ready.");
      saveChat({ outputImage: activeFile });
      return;
    }
    if (outputType === "PDF" && input === "PDF") {
      files.storeFile("output", activeFile);
      setOutputPdf(activeFile);
      setStatus("PDF ready.");
      saveChat({ outputPdf: activeFile });
      return;
    }
    if (!selectedOcrModel) { setError("No OCR model is available."); return; }

    // Keep the original file viewable while showing OCR text in the Text output option.
    files.storeFile("output", activeFile);
    if (input === "Image") setOutputImage(activeFile); else setOutputPdf(activeFile);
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
      <ChatSideBar chats={chats.chats} activeId={chats.activeId}
        onNew={() => showSession(chats.create(snapshot()))}
        onSelect={id => showSession(chats.select(id, snapshot()))}
        onDelete={id => showSession(chats.remove(id, snapshot()))} />
      <main className="panels">
        <InputPanel
          input={input}
          text={text}
          activeFile={activeFile}
          imageUrl={imageUrl}
          error={error}
          status={status}
          canRun={canRun}
          runLabel={input === "Texts" ? "Summarize" :
            (outputType === "Image" && input === "Image") || (outputType === "PDF" && input === "PDF")
              ? `Show ${outputType}`
              : "Run OCR"}
          models={models}
          selectedModel={selectedModel}
          selectedOcrModel={selectedOcrModel}
          onSelectModel={setSelectedModel}
          onSelectOcrModel={setSelectedOcrModel}
          processingOptions={processingOptions}
          onProcessingOptionsChange={setProcessingOptions}
          onTypeChange={type => { setInput(type); setOcrText(""); setSummary(""); setOutputType(type === "Texts" ? "Summary" : "Text"); setError(""); setStatus(""); }}
          onTextChange={setText}
          onFileChange={chooseFile}
          onRemoveFile={() => { input === "PDF" ? setPdfFile(null) : setImageFile(null); setOcrText(""); setSummary(""); setOutputType("Text"); setError(""); setStatus(""); }}
          onImageError={() => { setError("This image could not be opened. Please choose another image."); setImageFile(null); setOcrText(""); setSummary(""); setOutputType("Text"); }}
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
          outputImage={outputImage}
          outputPdf={outputPdf}
          word={word}
          setWord={setWord}
          volume={processingOptions.volume}
          onVolumeChange={volume => setProcessingOptions(current => ({ ...current, volume }))}
          onSpeak={() => { void toggleSpeech(); }}
          speaking={speaking}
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
