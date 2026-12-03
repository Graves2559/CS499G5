from io import BytesIO

import torch
from PIL import Image

from AI.infrastructure.CRNN import CRNN
from AI.infrastructure.CRNNEngine import CRNNEngine
from FolderStructure_User.StorageNode import File


def make_checkpoint(path):
    model = CRNN(num_classes=2, hidden_size=4)
    with torch.no_grad():
        model.classifier.weight.zero_()
        model.classifier.bias.fill_(-10)
        model.classifier.bias[1] = 10
    torch.save(
        {
            "model_state_dict": model.state_dict(),
            "alphabet": "a",
            "blank_id": 0,
            "hidden_size": 4,
            "image_height": 32,
        },
        path,
    )
    return path


def test_preprocess_image_matches_training_shape_and_scale(tmp_path):
    engine = CRNNEngine(tmp_path / "unused.pt")

    image = engine.preprocess_image(Image.new("RGB", (100, 50), "white"))

    assert image.shape == (1, 1, 32, 64)
    assert image.dtype == torch.float32
    assert image.min().item() == 1
    assert image.max().item() == 1


def test_extract_text_loads_checkpoint_and_ctc_decodes(tmp_path):
    checkpoint_path = make_checkpoint(tmp_path / "crnn.pt")
    engine = CRNNEngine(checkpoint_path)

    image_bytes = BytesIO()
    Image.new("L", (80, 32), "white").save(image_bytes, format="PNG")
    input_file = File()
    input_file.setEntryID("input")
    input_file.setName("line.png")
    input_file.setData(image_bytes.getvalue())

    result = engine.extract_text(input_file, "crnn-iam")

    assert result.text == "a"
    assert result.model_id == "crnn-iam"
