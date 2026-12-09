import { useState, type Dispatch, type FocusEvent, type SetStateAction, type SyntheticEvent } from "react";
import { Plus, ChevronDown, Download, BookOpen, Volume2, VolumeX } from "lucide-react";
import type { OutputType } from "../types";
import { useFileUrl } from "../hooks/useFileUrl";
import { saveDownload } from "../infrastructure/download";
import { X } from "lucide-react";

type OutputPanelProps = {
  outputType: OutputType;
  setOutputType: Dispatch<SetStateAction<OutputType>>;
  summary: string;
  ocrText: string;
  canSummarize: boolean;
  processing: boolean;
  onSummarize: () => void;
  outputImage: File | null;
  outputPdf: File | null;
  word: string;
  setWord: Dispatch<SetStateAction<string>>;
  volume: number;
  onVolumeChange: (volume: number) => void;
  onSpeak: () => void;
  speaking: boolean;
  onDefine: (word: string) => Promise<string>;
};

export default function OutputPanel({ outputType, setOutputType, summary, ocrText, canSummarize, processing, onSummarize, outputImage, outputPdf, word, setWord, volume, onVolumeChange, onSpeak, speaking, onDefine }: OutputPanelProps) {
  const outputImageUrl = useFileUrl(outputImage);
  const outputPdfUrl = useFileUrl(outputPdf);
  const [defineNotice, setDefineNotice] = useState(""); const [defining, setDefining] = useState(false);
  const [definitionOpen, setDefinitionOpen] = useState(false);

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
          <div className="panel-heading"><h2 id="output-title">Output</h2><div className="select-wrap"><select aria-label="Output type" value={outputType} onChange={e => { setOutputType(e.target.value as OutputType); setWord(""); }}><option>Text</option><option>Summary</option><option>Image</option><option>PDF</option></select><ChevronDown size={16} /></div></div>
          <div className="output-body result-body">
            {outputType === "Text" ? <>
              <div className="summary-layout">
                <textarea className="text-input summary-text" aria-label="OCR text output" readOnly value={ocrText}
                  placeholder="Run OCR on an image or PDF to see the recognized text here."
                  onSelect={handleWordSelect} />
                  {definitionPanel}
              </div>
              <div className="actions">
                <button className="run-button" type="button" disabled={!canSummarize || processing} onClick={onSummarize}>
                  {processing ? "Summarizing..." : "Summarize"}
                </button>
              </div>
            </> : outputType === "Summary" ? <>
              <div className="summary-layout">
                <textarea className="text-input summary-text" aria-label="Summary output" readOnly value={summary}
                  placeholder="Enter text on the left and click Run."
                  onSelect={handleWordSelect} />
                {definitionPanel}
              </div>
            </> : outputType === "Image" && outputImage && outputImageUrl ? <><div className="output-media"><img src={outputImageUrl} alt={`Output: ${outputImage.name}`} /></div><p className="output-filename">{outputImage.name}</p></> : outputType === "PDF" && outputPdf && outputPdfUrl ? <>
              <object className="pdf-viewer" data={outputPdfUrl} type="application/pdf" aria-label={`PDF preview: ${outputPdf.name}`}><p>This browser cannot preview this PDF. Use Download PDF below.</p></object>
              <div className="pdf-download"><span>{outputPdf.name}</span><button className="pill" type="button" onClick={downloadPdf}><Download size={15} />Download PDF</button></div>
            </> : <div className="media-empty empty-state"><span className="empty-icon"><Plus size={20} strokeWidth={1.5} /></span><p>Upload {outputType === "PDF" ? "a PDF" : "an image"} on the left,<br />then click Run to show it here.</p></div>}
          </div>
          <div className="output-actions">
            <div className="speech-controls" role="group" aria-label="Text to speech">
              <button className="speech-button" type="button" onClick={onSpeak}
                aria-label={speaking ? "Stop reading" : "Read output aloud"}
                title={speaking ? "Stop reading" : "Read output aloud"}>
                {volume > 0 ? <Volume2 size={19} /> : <VolumeX size={19} />}
              </button>
              <div className="speech-volume-popover">
                <div className="speech-volume-card">
                  <label htmlFor="speech-volume">Volume <span>{volume}%</span></label>
                  <input id="speech-volume" className="speech-volume" type="range" min="0" max="100" step="1" value={volume} aria-valuetext={`${volume}%`} onChange={e => onVolumeChange(Number(e.target.value))} />
                </div>
              </div>
            </div>
          </div>
        </section>);
}
