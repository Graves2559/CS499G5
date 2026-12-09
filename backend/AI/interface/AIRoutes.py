import io
from fastapi import APIRouter, Depends, File as UploadFileDependency, Response, Form, UploadFile
from pydantic import BaseModel
from CommonErrors.Errors import ExternalServiceError, ValidationError
from AI.application.AIWorkflowService import AIOperation, AIWorkflowService
from AI.application.ModelCatalogService import ModelCatalogService
from AI.domain.Models import ModelInfo
from AI.interface.Schema import AIResultResponse, DefineRequest, DefineResponse, ModelResponse
from WI29_Server.application.AuthService import AuthService
from WI29_Server.application.FileService import FileService
from WI29_Server.domain.Files import detectContentType
from WI29_Server.interface.Session import makeCurrentUser


def _to_response(model: ModelInfo) -> ModelResponse:
    return ModelResponse(
        id=model.id,
        name=model.name,
        kind=model.kind,
        available=model.available,
    )


def buildAIRouter(
    catalog: ModelCatalogService,
    workflow: AIWorkflowService,
    auth: AuthService,
    files: FileService,
) -> APIRouter:
    # Keep route functions thin: validate HTTP input, call an application service,
    # and translate domain results into response schemas.
    router = APIRouter(prefix="/api/ai", tags=["AI"])

    @router.get("/models", response_model=list[ModelResponse])
    def listModels() -> list[ModelResponse]:
        return [_to_response(model) for model in catalog.list_models()]

    current_user = makeCurrentUser(auth)

    def make_text_file(entry_id: str, data: str | bytes):
        from FolderStructure_User.StorageNode import File

        output_file = File()
        output_file.setEntryID(entry_id)
        output_file.setName(entry_id)
        output_file.setData(data)
        return output_file

    def save_output(
        output_file,
        output_parent_id: str,
        output_name: str,
        operation: AIOperation,
        username: str,
        ocr_model_id: str | None,
        llm_model_id: str | None,
        symmetric_key: str | None,
    ) -> AIResultResponse:
        output_data = output_file.getData()
        if not isinstance(output_data, str):
            raise TypeError("AI output must be text before it is saved.")

        files.putFile(
            username,
            output_file.getEntryID(),
            output_parent_id,
            output_name,
            f"Output from {operation.value}.",
            output_data.encode("utf-8"),
            symmetric_key,
        )
        return AIResultResponse(
            entry_id=output_file.getEntryID(),
            name=output_name,
            data=output_data,
            operation=operation.value,
            ocr_model_id=ocr_model_id,
            llm_model_id=llm_model_id,
        )

    class SpeechRequest(BaseModel):
        text: str

    @router.post("/speech")
    def speak(request: SpeechRequest, username: str = Depends(current_user)) -> Response:
        from gtts import gTTS
        from FolderStructure_User.StorageNode import File

        text_file = File()
        text_file.setData(request.text)
        text = text_file.getData()
        if not text.strip():
            raise ValidationError("There is no text to read aloud.")

        buffer = io.BytesIO()
        try:
            gTTS(text=text, lang="en").write_to_fp(buffer)
        except Exception as error:
            raise ExternalServiceError("Text to speech failed (gTTS needs internet).") from error
        return Response(content=buffer.getvalue(), media_type="audio/mpeg")
    
    @router.post("/define", response_model=DefineResponse)
    def define(request: DefineRequest, _username: str = Depends(current_user)) -> DefineResponse:
        word = request.word.strip()
        if not word or len(word.split()) != 1:
            raise ValidationError("Enter one word to define.")
        model_id = "llama3.1:8b"
        catalog.require_model(model_id, "summarizer")
        output_file = workflow.execute_text(
            AIOperation.LLM,
            word,
            "definition",
            model_id,
            f"Define the word '{word}' in a concise manner. Format as such: (Word)(Part of Speech): (Definition). If there are multiple definitions, list them all. Add a new line after the word, and a new line after each definiton or when moving to a new part of speech.",
        )
        definition = output_file.getData()
        if not isinstance(definition, str):
            raise TypeError("Definition output must be text.")
        return DefineResponse(definition=definition)


    @router.post("/process", response_model=AIResultResponse)
    def process(
        operation: AIOperation = Form(...),
        output_entry_id: str = Form(...),
        output_parent_id: str = Form(...),
        output_name: str = Form(...),
        ocr_model_id: str | None = Form(None),
        llm_model_id: str | None = Form(None),
        # Only needed when the output file is already encrypted: the new output is then saved encrypted too.
        symmetric_key: str | None = Form(None),
        upload: UploadFile = UploadFileDependency(...),
        username: str = Depends(current_user),
        prompt: str | None = Form(None),
    ) -> AIResultResponse:
        files.requireReplaceable(username, output_entry_id, symmetric_key)  # before the slow AI work
        content = upload.file.read()
        content_type = detectContentType(content)
        if content_type is None:
            raise ValidationError("Upload must be a PNG, JPG, PDF, or UTF-8 text file.")

        from FolderStructure_User.StorageNode import File

        input_file = File()
        input_file.setEntryID(upload.filename or "input")
        input_file.setName(upload.filename or "input")
        input_file.setData(content)

        if content_type == "text/plain":
            if operation is AIOperation.OCR:
                raise ValidationError("OCR is not needed for plain text input.")
            if llm_model_id is None:
                raise ValidationError("llm_model_id is required for text processing.")
            catalog.require_model(llm_model_id, "summarizer")
            output_file = workflow.execute_text(
                operation,
                content.decode("utf-8"),
                output_entry_id,
                llm_model_id,
                prompt,
            )
            return save_output(output_file, output_parent_id, output_name, operation, username, None, llm_model_id,
                               symmetric_key)

        if content_type in ("image/png", "image/jpeg"):
            if operation is AIOperation.LLM:
                raise ValidationError("Choose OCR or BOTH to process an image.")
            if ocr_model_id is None:
                raise ValidationError("ocr_model_id is required for image OCR.")
            catalog.require_model(ocr_model_id, "ocr")
            if operation is AIOperation.BOTH:
                if llm_model_id is None:
                    raise ValidationError("llm_model_id is required for BOTH.")
                catalog.require_model(llm_model_id, "summarizer")
            output_file = workflow.execute(
                operation,
                input_file,
                output_entry_id,
                ocr_model_id,
                llm_model_id,
                prompt,
            )
            return save_output(
                output_file,
                output_parent_id,
                output_name,
                operation,
                username,
                ocr_model_id,
                llm_model_id,
                symmetric_key,
            )

        if content_type == "application/pdf":
            try:
                import pymupdf
            except ImportError as error:
                raise ExternalServiceError("PDF processing requires PyMuPDF.") from error

            try:
                document = pymupdf.open(stream=content, filetype="pdf")
            except (pymupdf.FileDataError, RuntimeError) as error:
                raise ValidationError("The uploaded PDF could not be opened.") from error

            page_texts: list[str] = []
            used_ocr = False
            try:
                for page_number in range(document.page_count):
                    page = document.load_page(page_number)
                    page_text = page.get_text("text").strip()
                    if page_text:
                        page_texts.append(page_text)
                        continue

                    if operation is AIOperation.LLM:
                        raise ValidationError("This PDF contains scanned pages; run OCR before summarizing.")
                    if ocr_model_id is None:
                        raise ValidationError("ocr_model_id is required to read scanned PDF pages.")
                    catalog.require_model(ocr_model_id, "ocr")
                    if operation is AIOperation.BOTH and not used_ocr:
                        if llm_model_id is None:
                            raise ValidationError("llm_model_id is required for BOTH.")
                        catalog.require_model(llm_model_id, "summarizer")

                    page_image = page.get_pixmap().tobytes("png")
                    page_file = make_text_file(f"{output_entry_id}:page{page_number}", page_image)
                    recognized_page = workflow.ocr.process_file(
                        page_file,
                        f"{output_entry_id}:page{page_number}:ocr",
                        ocr_model_id,
                    )
                    page_texts.append(str(recognized_page.getData()))
                    used_ocr = True
            finally:
                document.close()

            text = "\n\n".join(page_texts).strip()
            if not text:
                raise ValidationError("No text was found in the uploaded PDF.")
            if operation is AIOperation.OCR:
                output_file = make_text_file(output_entry_id, text)
            else:
                if llm_model_id is None:
                    raise ValidationError("llm_model_id is required for text processing.")
                catalog.require_model(llm_model_id, "summarizer")
                output_file = workflow.execute_text(
                    operation, 
                    text, 
                    output_entry_id, 
                    llm_model_id,
                    prompt
                )

            return save_output(
                output_file,
                output_parent_id,
                output_name,
                operation,
                username,
                ocr_model_id if used_ocr else None,
                llm_model_id if operation is not AIOperation.OCR else None,
                symmetric_key,
            )

        raise ValidationError("Unsupported upload type.")

    return router