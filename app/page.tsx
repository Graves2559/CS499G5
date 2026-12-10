import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Settings } from "lucide-react";
import type { AIModel, WorkspaceInputType as InputType, OutputType, Preferences, ProcessingOptions } from "./types";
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
  const chats = useChats(api, !!auth.user, setError);

  const snapshot = (): ChatSession => ({
    input: input === "Texts" ? "Texts" : isPdf ? "PDF" : "Image",
    outputType, text, ocrText, summary, processingOptions,
    imageFile: isPdf ? null : inputFile, pdfFile: isPdf ? inputFile : null,
    outputImage: null, outputPdf, status,
  });

  function showSession(session: ChatSession | null) {
    if (!session) return;
    discardAudio();
    setInput(session.input === "Texts" ? "Texts" : "File");
    setOutputType(["Text", "Summary", "PDF"].includes(session.outputType) ? session.outputType : "Text");
    setText(session.text); setOcrText(session.ocrText ?? (session.input === "Texts" ? session.text : "")); setSummary(session.summary);
    setProcessingOptions(current => ({ ...session.processingOptions, volume: current.volume }));
    setInputFile(session.input === "PDF" ? session.pdfFile : session.imageFile); setOutputPdf(session.outputPdf);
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
    setText(""); setOcrText(""); setSummary(""); setInputFile(null); setOutputPdf(null);
    setStatus(""); setError("");
    showSession(chats.reset());
  }

  const activeFile = input === "File" ? inputFile : null;
  const canRun = (input === "Texts" ? !!text.trim() : !!activeFile) && !processing;

  function chooseFile(candidate?: File) {
    if (!candidate) return;
    const candidateIsPdf = candidate.type === "application/pdf" || (candidate.type === "" && /\.pdf$/i.test(candidate.name));
    const problem = uploadProblem(candidateIsPdf ? "PDF" : "Image", candidate);
    if (problem) { setError(problem); return; }
    setInputFile(candidate);
    setOutputPdf(null);
    files.storeFile("input", candidate);
    setOcrText("");
    setSummary("");
    setOutputType("Text");
    setError(""); setStatus("");
  }

  async function processContent(content: Blob, filename: string, operation: "llm" | "ocr" | "both", busyMessage: string, destination: "Text" | "Summary", prompt?: string) {
    discardAudio();
    setProcessing(true); setStatus(busyMessage); setError("");
    const textResult = destination === "Text";
    if (processingOptions.pdf || operation !== "ocr") setOutputPdf(null);
    try {
      const outputName = textResult ? "text.txt" : "summary.txt";
      const result = await api.process({
        operation,
        outputEntryId: "output-text",
        outputParentId: "output",
        outputName,
        ocrModelId: operation !== "llm" ? selectedOcrModel : undefined,
        llmModelId: operation !== "ocr" ? selectedModel : undefined,
        prompt,
        content,
        filename,
        symmetricKey: files.keyForEntry("output-text"),
      });
      files.recordServerText("output", result.data, outputName);
      let savedResult: Partial<ChatSession> = textResult
        ? { ocrText: result.data, summary: "", outputType: "Text", status: "Text ready. Click Summarize when ready.", outputPdf: operation === "ocr" && isPdf ? inputFile : null }
        : { ocrText, summary: result.data, outputType: "Summary", outputPdf: null, status: "Summary ready." };
      if (textResult) {
        setOcrText(result.data);
        setSummary("");
        setOutputType("Text");
        setStatus("Text ready. Click Summarize when ready.");
      } else {
        setSummary(result.data);
        setOutputType("Summary");
        setStatus("Summary ready.");
      }
      if (processingOptions.pdf) {
        setStatus("Creating PDF...");
        try {
          const pdf = await createOutputPdf(result.data, textResult ? "text.pdf" : "summary.pdf");
          setOutputPdf(pdf);
          files.storeFile("output", pdf);
          savedResult = {
            ...savedResult,
            outputPdf: pdf,
            ocrText: textResult ? result.data : ocrText,
            summary: textResult ? "" : result.data,
            status: textResult ? "Text PDF ready." : "Summary PDF ready.",
          };
          setStatus(textResult
            ? "Text ready. Click Summarize when ready. Your PDF is available in PDF output."
            : "Summary ready. Your PDF is available in PDF output.");
        } catch {
          setError("The text is ready, but the PDF could not be created. You can still view the text.");
          setStatus("");
        }
      }
      saveChat(savedResult);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not process this.");
      setStatus("");
    } finally {
      setProcessing(false);
    }
  }

  async function run() {
    if (!canRun) return;
    discardAudio();
    setWord("");
    setError("");
    setStatus("");
    const prompt = processingOptions.prompt.trim();
    if (prompt && !selectedModel) { setError("No language model is available to process your prompt."); return; }
    if (input === "Texts") {
      files.storeText("input", text);
      if (prompt) {
        await processContent(new Blob([text], { type: "text/plain" }), "input.txt", "llm", "Processing your prompt...", "Text", prompt);
        return;
      }
      setOcrText(text);
      setSummary("");
      setOutputPdf(null);
      setOutputType("Text");
      const readyMessage = "Text ready. Click Summarize when ready.";
      setStatus(readyMessage);
      let pdf: File | null = null;
      if (processingOptions.pdf) {
        setProcessing(true);
        try {
          pdf = await createOutputPdf(text, "text.pdf");
          setOutputPdf(pdf);
          files.storeFile("output", pdf);
        } catch {
          setError("The text is ready, but the PDF could not be created. You can still view the text.");
        } finally {
          setProcessing(false);
        }
      }
      saveChat({ ocrText: text, summary: "", outputPdf: pdf, outputType: "Text", status: readyMessage });
      return;
    }

    if (!activeFile) return;
    if (!selectedOcrModel) { setError("No OCR model is available."); return; }
    if (prompt) {
      await processContent(activeFile, activeFile.name, "both", "Processing your prompt...", "Text", prompt);
    } else {
      files.storeFile("output", activeFile);
      setOutputPdf(isPdf ? activeFile : null);
      await processContent(activeFile, activeFile.name, "ocr", "Extracting text...", "Text");
    }
  }
    // ---- Text to speech: Play -> Pause -> Resume ----
    const audio = useRef<HTMLAudioElement | null>(null);
    const audioText = useRef("");   // the text the current audio was made from
    const [speech, setSpeech] = useState<"idle" | "loading" | "playing" | "paused">("idle");
    const speakableText = outputType === "Text" ? ocrText : outputType === "Summary" ? summary : summary || ocrText;
  
    function discardAudio() {
      audio.current?.pause();
      audio.current = null;
      audioText.current = "";
      setSpeech("idle");
    }
  
    async function toggleSpeech() {
      if (speech === "loading") return;
      // Same text already loaded: pause or resume it instead of fetching again
      if (audio.current && audioText.current === speakableText) {
        if (speech === "playing") { audio.current.pause(); setSpeech("paused"); }
        else { await audio.current.play(); setSpeech("playing"); }
        return;
      }
      if (!speakableText.trim()) return;
      discardAudio();                 // the text changed, so drop the old audio
      setSpeech("loading");
      setError("");                   // clear any earlier error (e.g. a previous "Please sign in.") now that we're retrying
      try {
        const player = new Audio(URL.createObjectURL(await api.speak(speakableText)));
        player.volume = processingOptions.volume / 100;
        player.onended = () => discardAudio();
        audio.current = player;
        audioText.current = speakableText;
        await player.play();
        setSpeech("playing");
      } catch (failure) {
        discardAudio();
        setError(failure instanceof Error ? failure.message : "Could not read this aloud.");
      }
    }
  
    // The volume slider in Settings changes audio that is already playing
    useEffect(() => { if (audio.current) audio.current.volume = processingOptions.volume / 100; }, [processingOptions.volume]);
    // Stop the audio if the page closes
    useEffect(() => () => { audio.current?.pause(); }, []);

  async function summarizeOcrText() {
    if (!ocrText.trim()) {
      setError("Click Run to load text before summarizing.");
      return;
    }
    if (!selectedModel) {
      setError("No summarizer model is available.");
      return;
    }
    await processContent(new Blob([ocrText], { type: "text/plain" }), "text.txt", "llm", "Summarizing...", "Summary");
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
        onSelect={id => { void chats.select(id, snapshot()).then(showSession); }}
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
          runLabel="Run"
          models={models}
          selectedModel={selectedModel}
          selectedOcrModel={selectedOcrModel}
          onSelectModel={setSelectedModel}
          onSelectOcrModel={setSelectedOcrModel}
          processingOptions={processingOptions}
          onProcessingOptionsChange={setProcessingOptions}
          onTypeChange={type => { setInput(type); setOcrText(""); setSummary(""); setOutputPdf(null); setOutputType("Text"); setError(""); setStatus(""); }}
          onTextChange={setText}
          onFileChange={chooseFile}
          onRemoveFile={() => { setInputFile(null); setOcrText(""); setSummary(""); setOutputPdf(null); setOutputType("Text"); setError(""); setStatus(""); }}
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

          onSpeak={() => { void toggleSpeech(); }}
          speech={speech}
          canSpeak={!!speakableText.trim()}
          onDefine={word => api.define(word)}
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
