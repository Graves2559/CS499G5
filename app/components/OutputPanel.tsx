import { useRef, useState, type Dispatch, type SetStateAction, type SyntheticEvent } from "react";
import type { OutputType } from "../types";
import { useFileUrl } from "../hooks/useFileUrl";
import { saveDownload } from "../infrastructure/download";
import { Plus, ChevronDown, Download, BookOpen, Play, Pause, Loader2, X } from "lucide-react";

type OutputPanelProps = {
  outputType: OutputType;
  setOutputType: Dispatch<SetStateAction<OutputType>>;
  summary: string;
  ocrText: string;
  canSummarize: boolean;
  processing: boolean;
  onSummarize: () => void;
  outputPdf: File | null;
  word: string;
  setWord: Dispatch<SetStateAction<string>>;
  onSpeak: () => void;
  speech: "idle" | "loading" | "playing" | "paused";
  canSpeak: boolean;
  onDefine: (word: string) => Promise<string>;
};

export default function OutputPanel({ outputType, setOutputType, summary, ocrText, canSummarize, processing, onSummarize, outputPdf, word, setWord, onSpeak, speech, canSpeak, onDefine }: OutputPanelProps) {
  const outputPdfUrl = useFileUrl(outputPdf);
  const [defineNotice, setDefineNotice] = useState(""); const [defining, setDefining] = useState(false);
  const [definitionOpen, setDefinitionOpen] = useState(false);
  const tabButtons = useRef<(HTMLButtonElement | null)[]>([]);

  function changeOutput(type: OutputType) {
    setOutputType(type);
    setWord("");
    setDefinitionOpen(false);
    setDefineNotice("");
  }

  function handleWordSelect(e: SyntheticEvent<HTMLTextAreaElement>) {
    const field = e.currentTarget;
    const raw = field.value.slice(field.selectionStart ?? 0, field.selectionEnd ?? 0).trim();
    const cleaned = raw.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");
    const isSingleWord = /^[\p{L}\p{N}\p{M}]+(?:['’\-][\p{L}\p{N}\p{M}]+)*$/u.test(cleaned);
    if (!isSingleWord) return;
    setWord(cleaned);
    setDefinitionOpen(true);
    setDefineNotice("");
  }

  function downloadPdf() {
    if (outputPdf) saveDownload(outputPdf, outputPdf.name);
  }

  async function handleDefine() {
    if (!word || defining) return;
    setDefining(true);
    setDefineNotice("Looking up definition...");
    try { setDefineNotice(await onDefine(word)); } catch (failure) { setDefineNotice(failure instanceof Error ? failure.message : "Could not load definition."); } finally { setDefining(false); }
  }

  const definitionPanel = word && <aside className="definition-side" aria-label="Definition panel">
    <h3><BookOpen size={16} />Define</h3>
    <p className="selected-word">{word}</p>
    <button className="pill" disabled={defining} onMouseDown={e => e.preventDefault()} onClick={() => void handleDefine()}>Define</button>
    {definitionOpen && word && <button type="button" aria-label="Close definition" onClick={() => { setDefinitionOpen(false); setWord(""); setDefineNotice(""); }}> <X size={16} /> </button>}
    {defineNotice && <p className="muted-copy" role="status">{defineNotice}</p>}
  </aside>;

  return (<section className="panel output-panel" aria-labelledby="output-title">
          <div className="panel-heading"><h2 id="output-title">Output</h2><div className="select-wrap"><select aria-label="Output type" value={outputType === "PDF" ? "PDF" : "Text"} onChange={e => changeOutput(e.target.value as OutputType)}><option>Text</option><option>PDF</option></select><ChevronDown size={16} /></div></div>
          {outputType !== "PDF" && <div className="output-tabs" role="tablist" aria-label="Text output views">
            {(["Text", "Summary"] as const).map((tab, index) => <button
              key={tab} ref={button => { tabButtons.current[index] = button; }}
              id={`output-${tab.toLowerCase()}-tab`} type="button" role="tab"
              aria-selected={outputType === tab} aria-controls="output-content"
              tabIndex={outputType === tab ? 0 : -1}
              onClick={() => changeOutput(tab)}
              onKeyDown={e => {
                if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
                e.preventDefault();
                const next = e.key === "Home" ? 0 : e.key === "End" ? 1 : 1 - index;
                changeOutput(next === 0 ? "Text" : "Summary");
                tabButtons.current[next]?.focus();
              }}>{tab}</button>)}
          </div>}
          <div id="output-content" className="output-body result-body"
            role={outputType !== "PDF" ? "tabpanel" : undefined}
            aria-labelledby={outputType !== "PDF" ? `output-${outputType.toLowerCase()}-tab` : undefined}>
            {outputType !== "PDF" ? <>
              <div className="summary-layout">
                <textarea className="text-input summary-text" aria-label={outputType === "Summary" ? "Summary output" : "Text output"} readOnly value={outputType === "Summary" ? summary : ocrText}
                  placeholder={outputType === "Summary" ? "Click Summarize to see the response here." : "Run OCR on a file or submit text to see it here."}
                  onSelect={handleWordSelect} />
                {definitionPanel}
              </div>
              {outputType === "Text" && <div className="actions">
                <button className="run-button" type="button" disabled={!canSummarize || processing} onClick={onSummarize}>
                  {processing ? "Summarizing..." : "Summarize"}
                </button>
              </div>}
            </> : outputType === "PDF" && outputPdf && outputPdfUrl ? <>
              <object className="pdf-viewer" data={outputPdfUrl} type="application/pdf" aria-label={`PDF preview: ${outputPdf.name}`}><p>This browser cannot preview this PDF. Use Download PDF below.</p></object>
              <div className="pdf-download"><span>{outputPdf.name}</span><button className="pill" type="button" onClick={downloadPdf}><Download size={15} />Download PDF</button></div>
            </> : <div className="media-empty empty-state"><span className="empty-icon"><Plus size={20} strokeWidth={1.5} /></span><p>Check PDF, then run OCR or Summarize<br />to create a downloadable PDF.</p></div>}
          </div>
          <div className="output-actions">
          <button className="pill" type="button" onClick={onSpeak} disabled={speech === "loading" || (speech === "idle" && !canSpeak)}
            aria-label={speech === "playing" ? "Pause audio" : speech === "paused" ? "Resume audio" : "Play output audio"}
            title={speech === "playing" ? "Pause audio" : speech === "paused" ? "Resume audio" : "Play output audio"}>
            {speech === "loading" ? <><Loader2 size={17} className="spin" />Loading...</>
              : speech === "playing" ? <><Pause size={17} />Pause</>
              : speech === "paused" ? <><Play size={17} />Resume</>
              : <><Play size={17} />Play</>}
          </button>
          </div>
        </section>);
}
