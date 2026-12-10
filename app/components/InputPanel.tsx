import { useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { Upload, ChevronDown, FileText, Settings } from "lucide-react";
import type { AIModel, WorkspaceInputType as InputType, ProcessingOptions } from "../types";
import ModelSelector from "./ModelSelector";

type InputPanelProps = {
  input: InputType;
  text: string;
  activeFile: File | null;
  imageUrl: string;
  error: string;
  status: string;
  canRun: boolean;
  runLabel: string;
  models: AIModel[];
  selectedModel: string;
  selectedOcrModel: string;
  onSelectModel: (modelId: string) => void;
  onSelectOcrModel: (modelId: string) => void;
  processingOptions: ProcessingOptions;
  onProcessingOptionsChange: Dispatch<SetStateAction<ProcessingOptions>>;
  onTypeChange: (type: InputType) => void;
  onTextChange: (text: string) => void;
  onFileChange: (file?: File) => void;
  onRemoveFile: () => void;
  onImageError: () => void;
  onRun: () => void;
};

export default function InputPanel({ input, text, activeFile, imageUrl, error, status, canRun, runLabel, models, selectedModel, selectedOcrModel, onSelectModel, onSelectOcrModel, processingOptions, onProcessingOptionsChange, onTypeChange, onTextChange, onFileChange, onRemoveFile, onImageError, onRun }: InputPanelProps) {
  const picker = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const processingSettings = useRef<HTMLDivElement>(null);
  const settingsButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!settingsOpen) return;
    const closeOutside = (event: PointerEvent) => {
      if (!processingSettings.current?.contains(event.target as Node)) setSettingsOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setSettingsOpen(false);
        settingsButton.current?.focus();
      }
    };
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [settingsOpen]);

  function editPrompt(value: string) {
    onProcessingOptionsChange(current => ({ ...current, prompt: value }));
  }

  return (<section className="panel" aria-labelledby="input-title">
          <div className="panel-heading">
            <h1 id="input-title">Input</h1>
            <div className="input-heading-controls">
              <div className="select-wrap"><select aria-label="Input type" value={input} onChange={e => { onTypeChange(e.target.value as InputType); setDragging(false); }}><option>File</option><option>Texts</option></select><ChevronDown size={16} /></div>
              <div className="processing-settings" ref={processingSettings} onBlur={e => {
                if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setSettingsOpen(false);
              }}>
                <button ref={settingsButton} className="processing-settings-button" type="button" aria-label="AI model settings" title="AI model settings" aria-expanded={settingsOpen} aria-controls="processing-settings-panel" onClick={() => setSettingsOpen(open => !open)}><Settings size={18} /></button>
                {settingsOpen && <div id="processing-settings-panel" className="processing-popover" role="group" aria-labelledby="processing-settings-title">
                  <h2 id="processing-settings-title">AI models</h2>
                  <ModelSelector
                    models={models}
                    selectedModel={selectedModel}
                    onSelect={onSelectModel}
                    selectedOcrModel={selectedOcrModel}
                    onSelectOcr={onSelectOcrModel}
                  />
                </div>}
              </div>
            </div>
          </div>
          <div className="input-body">
            <div className="prompt-content">
              <label htmlFor="custom-prompt">Prompt</label>
              <textarea id="custom-prompt" className="text-input prompt-text" value={processingOptions.prompt} onChange={e => editPrompt(e.target.value)} placeholder="Write your instructions here..." />
            </div>
            <div className="input-content">
            <input ref={picker} className="file-picker" type="file" accept="image/png,image/jpeg,application/pdf,.pdf" aria-label="Choose an image or PDF" onChange={e => { onFileChange(e.target.files?.[0]); e.target.value = ""; }} />
            {input === "Texts" ? <textarea className="text-input" aria-label="Text input" value={text} onChange={e => onTextChange(e.target.value)} placeholder="Type or paste your text here..." /> : <div className={`image-area${dragging ? " dragging" : ""}`} onDragOver={e => { e.preventDefault(); setDragging(true); }} onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false); }} onDrop={e => { e.preventDefault(); setDragging(false); onFileChange(e.dataTransfer.files[0]); }}>
              {activeFile ? <>
                {imageUrl ? <img className="image-preview" src={imageUrl} alt={`Preview of ${activeFile.name}`} onError={onImageError} /> : <div className="pdf-input-card"><FileText size={44} strokeWidth={1.3} /><span>{activeFile.name}</span><small>Click Run to extract text and apply your prompt, if entered.</small></div>}
                <div className="image-details"><span>{activeFile.name}</span><div><button className="pill" onClick={() => picker.current?.click()}>Replace</button><button className="pill" onClick={onRemoveFile}>Remove</button></div></div>
              </> : <button className="dropzone" onClick={() => picker.current?.click()}><Upload size={20} strokeWidth={1.5} /><span>Drop an image or PDF here, or click to browse</span><small>PNG, JPG up to 10MB / PDF up to 25MB</small></button>}
            </div>}
            </div>
            {error && <p role="alert" className="upload-error">{error}</p>}
            <p className="run-status" role="status">{status}</p>
            <div className="actions processing-actions">
              <div className="run-options">
                <label><input type="checkbox" checked={processingOptions.pdf} onChange={e => onProcessingOptionsChange(current => ({ ...current, pdf: e.target.checked }))} aria-describedby="export-format" />PDF</label>
                <span id="export-format" className="export-format" aria-live="polite">Output file: {processingOptions.pdf ? ".pdf" : ".txt"}</span>
              </div>
              <button className="run-button" disabled={!canRun} onClick={onRun}>{runLabel}</button>
            </div>
          </div>
        </section>);
}
