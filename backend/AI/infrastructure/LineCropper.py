import cv2
import numpy as np
from rapidocr import RapidOCR
from CommonErrors.Errors import ExternalServiceError
from FolderStructure_User.StorageNode import File
from CommonErrors.Errors import ValidationError

class LineCropper:
    def __init__(self):
        self._detector = RapidOCR()

    def crop_lines(self, image_bytes: bytes) -> list[bytes]:
        result = self._detector(
            image_bytes,
            use_det=True,
            use_cls=False,
            use_rec=False,
        )
        if result.boxes is None or len(result.boxes) == 0:
            raise ExternalServiceError("No text lines were detected.")

        image = cv2.imdecode(
            np.frombuffer(image_bytes, dtype=np.uint8),
            cv2.IMREAD_COLOR,
        )
        if image is None:
            raise ValidationError("Could not decode the uploaded image.")

        boxes = sorted(
            result.boxes,
            key=lambda box: (float(box[:, 1].mean()), float(box[:, 0].mean())),
        )

        crops = []
        for box in boxes:
            points = np.asarray(box, dtype=np.float32)
            width = max(
                1,
                round(max(
                    np.linalg.norm(points[1] - points[0]),
                    np.linalg.norm(points[2] - points[3]),
                )),
            )
            height = max(
                1,
                round(max(
                    np.linalg.norm(points[3] - points[0]),
                    np.linalg.norm(points[2] - points[1]),
                )),
            )

            target = np.asarray(
                [[0, 0], [width - 1, 0],
                 [width - 1, height - 1], [0, height - 1]],
                dtype=np.float32,
            )
            transform = cv2.getPerspectiveTransform(points, target)
            crop = cv2.warpPerspective(image, transform, (width, height))

            ok, encoded = cv2.imencode(".png", crop)
            if not ok:
                raise ExternalServiceError("Could not encode a detected text line.")
            crops.append(encoded.tobytes())

        return crops