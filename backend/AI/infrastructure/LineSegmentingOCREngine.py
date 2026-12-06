from AI.application.Ports import OCREngine
from AI.domain.Results import OCRResult
from AI.infrastructure.LineCropper import LineCropper
from CommonErrors.Errors import ExternalServiceError, ValidationError
from FolderStructure_User.StorageNode import File


class LineSegmentingOCREngine:
    def __init__(self, line_cropper: LineCropper, recognizer: OCREngine):
        self._line_cropper = line_cropper
        self._recognizer = recognizer

    def extract_text(self, input_file: File, model_id: str) -> OCRResult:
        image_bytes = input_file.getData()
        if not isinstance(image_bytes, bytes):
            raise ValidationError("OCR input must contain image bytes.")

        crops = self._line_cropper.crop_lines(image_bytes)
        lines = []

        for index, crop_bytes in enumerate(crops):
            line_file = File()
            line_file.setEntryID(f"{input_file.getEntryID()}:line:{index}")
            line_file.setName(f"line-{index}.png")
            line_file.setData(crop_bytes)

            result = self._recognizer.extract_text(line_file, model_id)
            if result.text.strip():
                lines.append(result.text.strip())

        if not lines:
            raise ExternalServiceError("The OCR model did not recognize any text.")

        return OCRResult("\n".join(lines), model_id)