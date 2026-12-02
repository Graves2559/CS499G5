import type { AIModel } from "../types";

type ModelSelectorProps = {
  models: AIModel[];
  selectedModel: string;
  onSelect: (modelId: string) => void;
  selectedOcrModel: string;
  onSelectOcr: (modelId: string) => void;
};

export default function ModelSelector({ models, selectedModel, onSelect, selectedOcrModel, onSelectOcr }: ModelSelectorProps) {
  const summarizers = models.filter(model => model.kind === "summarizer");
  const ocrModels = models.filter(model => model.kind === "ocr");

  return <div className="processing-model-settings" aria-label="AI model selection">
    <label htmlFor="summary-model">Summary model
      <select id="summary-model" value={selectedModel} onChange={event => onSelect(event.target.value)} disabled={!summarizers.some(model => model.available)}>
        {summarizers.length
          ? summarizers.map(model => <option key={model.id} value={model.id} disabled={!model.available}>{model.name}{!model.available ? " (unavailable)" : ""}</option>)
          : <option value="">No summary models available</option>}
      </select>
    </label>
    <label htmlFor="ocr-model">OCR model
      <select id="ocr-model" value={selectedOcrModel} onChange={event => onSelectOcr(event.target.value)} disabled={!ocrModels.some(model => model.available)}>
        {ocrModels.length
          ? ocrModels.map(model => <option key={model.id} value={model.id} disabled={!model.available}>{model.name}{!model.available ? " (Coming soon)" : ""}</option>)
          : <option value="">No OCR models available</option>}
      </select>
    </label>
  </div>;
}
