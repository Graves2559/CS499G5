"""CRNN adapter for recognizing one cropped text line."""

from __future__ import annotations

import os
import pickle
from io import BytesIO
from pathlib import Path

import torch
from PIL import Image

from AI.domain.Results import OCRResult
from AI.infrastructure.CRNN import CRNN
from CommonErrors.Errors import ExternalServiceError, ValidationError
from FolderStructure_User.StorageNode import File


IMAGE_HEIGHT = 32
BLANK_ID = 0


class CRNNEngine:
    """Load a trained CRNN checkpoint lazily and use it for line OCR."""

    def __init__(self, checkpoint_path: str | Path | None = None):
        configured_path = checkpoint_path or os.environ.get("CRNN_CHECKPOINT_PATH")
        self.checkpoint_path = (
            Path(configured_path)
            if configured_path
            else Path(__file__).resolve().parents[3]
            / "crnn_iam_refined_checkpoint.pt"
        )
        self._device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self._model: CRNN | None = None
        self._alphabet: str | None = None
        self._blank_id = BLANK_ID
        self._image_height = IMAGE_HEIGHT

    def extract_text(self, input_file: File, model_id: str) -> OCRResult:
        data = input_file.getData()
        if not isinstance(data, bytes):
            raise ValidationError("OCR input must contain image bytes.")

        try:
            if self._model is None:
                self._model = self.load_model()

            with Image.open(BytesIO(data)) as source_image:
                source_image.load()
                image = source_image.copy()
            image_tensor = self.preprocess_image(image).to(self._device)
            input_length = max(1, image_tensor.shape[-1] // 4)

            with torch.inference_mode():
                logits = self._model(image_tensor)
            text = self.ctc_decode(logits, input_length)
        except (ImportError, OSError, pickle.UnpicklingError) as error:
            raise ExternalServiceError(
                "CRNN checkpoint or OCR image could not be loaded."
            ) from error
        except (ValueError, RuntimeError) as error:
            raise ExternalServiceError("CRNN failed to process the input image.") from error

        if not text:
            raise ExternalServiceError("CRNN returned no text.")
        return OCRResult(text, model_id)

    def load_model(self) -> CRNN:
        checkpoint = torch.load(
            self.checkpoint_path,
            map_location=self._device,
            weights_only=True,
        )
        if not isinstance(checkpoint, dict):
            raise ValueError(f"Invalid CRNN checkpoint: {self.checkpoint_path}")

        alphabet = checkpoint.get("alphabet")
        hidden_size = checkpoint.get("hidden_size")
        image_height = checkpoint.get("image_height")
        blank_id = checkpoint.get("blank_id")
        state_dict = checkpoint.get("model_state_dict")
        if not isinstance(alphabet, str) or not alphabet or len(set(alphabet)) != len(alphabet):
            raise ValueError("CRNN checkpoint contains an invalid alphabet.")
        if not isinstance(hidden_size, int) or hidden_size < 1:
            raise ValueError("CRNN checkpoint contains an invalid hidden_size.")
        if image_height != IMAGE_HEIGHT:
            raise ValueError(
                f"CRNN checkpoint image height must be {IMAGE_HEIGHT} pixels."
            )
        if blank_id != BLANK_ID:
            raise ValueError(f"CRNN checkpoint blank_id must be {BLANK_ID}.")
        if not isinstance(state_dict, dict):
            raise ValueError("CRNN checkpoint does not contain model weights.")

        model = CRNN(
            num_classes=len(alphabet) + 1,
            hidden_size=hidden_size,
        ).to(self._device)
        model.load_state_dict(state_dict)
        model.eval()

        self._alphabet = alphabet
        self._blank_id = blank_id
        self._image_height = image_height
        return model

    def preprocess_image(self, image: Image.Image) -> torch.Tensor:
        if image.width < 1 or image.height < 1:
            raise ValidationError("Input image has invalid dimensions.")
        image = image.convert("L")
        width = max(
            4,
            round(image.width * self._image_height / image.height),
        )
        image = image.resize(
            (width, self._image_height),
            Image.Resampling.BILINEAR,
        )
        pixels = torch.frombuffer(bytearray(image.tobytes()), dtype=torch.uint8)
        return (
            pixels.reshape(self._image_height, width)
            .to(torch.float32)
            .div_(255)
            .unsqueeze(0)
            .unsqueeze(0)
        )

    def ctc_decode(self, logits: torch.Tensor, input_length: int) -> str:
        if self._alphabet is None:
            raise RuntimeError("CRNN alphabet is not loaded.")
        if logits.ndim != 3 or logits.shape[1] != 1:
            raise ValueError("CRNN logits must have shape [time, 1, classes].")

        token_ids = logits[:input_length, 0].argmax(dim=1).cpu().tolist()
        decoded: list[str] = []
        previous_id = self._blank_id
        for token_id in token_ids:
            if token_id != self._blank_id and token_id != previous_id:
                if token_id > len(self._alphabet):
                    raise ValueError("CRNN predicted a class outside its alphabet.")
                decoded.append(self._alphabet[token_id - 1])
            previous_id = token_id
        return "".join(decoded)
