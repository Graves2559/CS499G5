from typing import Any

from CommonErrors.Errors import ExternalServiceError, ValidationError
from AI.domain.Results import SummaryResult
from FolderStructure_User.StorageNode import File


MAX_CHUNK_INPUT = 12000
DEFAULT_SUMMARY_PROMPT = "Summarize the following text. Keep important facts and do not invent information."


class OllamaEngine:
    def __init__(self, default_model: str = "llama3.1:8b"):
        self.default_model = default_model

    def summarize_file(self, input_file: File, model_id: str) -> SummaryResult:
        data = input_file.getData()
        if isinstance(data, bytes):
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError as error:
                raise ValidationError("LLM input must be UTF-8 text.") from error
        else:
            text = str(data)
        return self.summarize_text(text, model_id)

    def custom_prompt(self, text: str, model_id: str, prompt: str) -> SummaryResult:
        return self.summarize_text(text, model_id, prompt)

    def summarize_text(self, text: str, model_id: str, prompt: str = DEFAULT_SUMMARY_PROMPT) -> SummaryResult:
        text = text.strip()
        if not text:
            raise ValidationError("Text to summarize must not be empty.")
        
        if len(text) > MAX_CHUNK_INPUT:
            # Split the text into chunks and summarize each chunk
            if prompt == DEFAULT_SUMMARY_PROMPT:
                summaries = []
                output = ""
                for i in range(len(text) // MAX_CHUNK_INPUT + 1):
                    chunk = text[i * MAX_CHUNK_INPUT : (i + 1) * MAX_CHUNK_INPUT]
                    summary = self.summarize_text(chunk, model_id, "You are summarizing a chunk of text."+str(i+1)+"/"+str(len(text) // MAX_CHUNK_INPUT + 1) + "Don't invent information. Keep important facts.")
                    summaries.append(summary)
                for i in range(len(summaries)):
                    output += summaries[i].text + "\n"
                return self.summarize_text(output, model_id, "You are summarizing the summaries of the chunks. Include a brief overview of the main points. Then a conclusion if its fitting. Don't have a header explaining the output. Don't invent information. Keep important facts.")   
            else:
                summaries = []
                output = ""
                for i in range(len(text) // MAX_CHUNK_INPUT + 1):
                    chunk = text[i * MAX_CHUNK_INPUT : (i + 1) * MAX_CHUNK_INPUT]
                    summary = self.summarize_text(chunk, model_id, prompt)
                    summaries.append(summary)
                for i in range(len(summaries)):
                    output += summaries[i].text + "\n"
                return self.summarize_text(output, model_id, "You are compiling chunks answering the prompt: " + prompt)
        model = model_id or self.default_model
        LLMprompt = (
        f"{prompt.strip() or DEFAULT_SUMMARY_PROMPT}\n\n"
        f"{text}"
        )
        try:
            import ollama
            response: Any = ollama.chat(
                model=model,
                messages=[{"role": "user", "content": LLMprompt}],
            )
        except ollama.ResponseError as error:
            raise ExternalServiceError(
                f"Summarization failed using Ollama model '{model}'."
            ) from error
        except (ConnectionError, TimeoutError, OSError) as error:
            raise ExternalServiceError("Ollama could not be reached.") from error

        try:
            result = response["message"]["content"].strip()
        except (KeyError, TypeError) as error:
            raise ExternalServiceError("The AI model returned an invalid response.") from error

        if not result:
            raise ExternalServiceError("The AI model returned an empty summary.")
        return SummaryResult(result, model)

