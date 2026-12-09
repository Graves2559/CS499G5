import { useState, type Dispatch, type SetStateAction } from "react";
import type { OutputType } from "../types";
import { useFileUrl } from "../hooks/useFileUrl";
import { saveDownload } from "../infrastructure/download";
import { Plus, ChevronDown, Download, BookOpen, Play, Pause, Loader2 } from "lucide-react";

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
};

export default function OutputPanel({ outputType, setOutputType, summary, ocrText, canSummarize, processing, onSummarize, outputPdf, word, setWord, onSpeak, speech, canSpeak }: OutputPanelProps) {
  const outputPdfUrl = useFileUrl(outputPdf);
  const [defineNotice, setDefineNotice] = useState("");

  function downloadPdf() {
    if (outputPdf) saveDownload(outputPdf, outputPdf.name);
  }

  return (<section className="panel output-panel" aria-labelledby="output-title">
          <div className="panel-heading"><h2 id="output-title">Output</h2><div className="select-wrap"><select aria-label="Output type" value={outputType} onChange={e => { setOutputType(e.target.value as OutputType); setWord(""); }}><option>Text</option><option>Summary</option></select><ChevronDown size={16} /></div></div>
          <div className="output-body result-body">
            {outputType === "Text" ? <>
              <textarea className="text-input summary-text" aria-label="Text output" readOnly value={ocrText}
                placeholder="Run OCR on a file or submit text to see it here." />
              <div className="actions">
                <button className="run-button" type="button" disabled={!canSummarize || processing} onClick={onSummarize}>
                  {processing ? "Summarizing..." : "Summarize"}
                </button>
              </div>
            </> : outputType === "Summary" ? <>
              <div className="summary-layout">
                <textarea className="text-input summary-text" aria-label="Summary output" readOnly value={summary}
                  placeholder="Click Summarize to create a summary."
                  onBlur={e => { if (!(e.relatedTarget instanceof Element) || !e.relatedTarget.closest(".definition-side")) setWord(""); }}
                  onSelect={e => {
                    const field = e.currentTarget;
                    setWord(field.value.slice(field.selectionStart, field.selectionEnd).trim());
                    setDefineNotice("");
                  }} />
                {word && <aside className="definition-side" aria-label="Definition panel">
                  <h3><BookOpen size={16} />Define</h3>
                  <p className="selected-word">{word}</p>
                  <button className="pill" onMouseDown={e => e.preventDefault()} onClick={() => setDefineNotice("Definitions are not connected yet.")}>Define</button>
                  {defineNotice && <p className="muted-copy" role="status">{defineNotice}</p>}
                </aside>}
              </div>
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
