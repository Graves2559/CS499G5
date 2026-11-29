"""Train or validate the CRNN on MJSynth or IAM-line."""

from __future__ import annotations

import argparse
import hashlib
import math
import string
import sys
from collections.abc import Iterable, Iterator, Sequence
from io import BytesIO
from pathlib import Path
from typing import Any
import datasets
import torch
from datasets import Image as DatasetImage
from datasets import disable_progress_bars, load_dataset
import PIL
from PIL import Image
from torch import Tensor, nn
from torch.optim import AdamW
from tqdm.auto import tqdm

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from AI.infrastructure.CRNN import CRNN


ALPHABET = string.ascii_letters + string.digits
IAM_ALPHABET = string.ascii_letters + string.digits + string.punctuation + " "
BLANK_ID = 0
DATASETS = {
    "mjsynth": {
        "name": "priyank-m/MJSynth_text_recognition",
        "revision": "c7d0c699152e5a310ad6b793bba5e302f28699ba",
        "train_split": "train",
        "validation_split": "val",
        "label_column": "label",
        "alphabet": ALPHABET,
    },
    "iam-line": {
        "name": "Teklia/IAM-line",
        "revision": "fbdad97500ce54635c0d1ba306bf535cb40656cf",
        "train_split": "train",
        "validation_split": "validation",
        "label_column": "label",
        "alphabet": IAM_ALPHABET,
        "train_examples": 6482,
        "validation_examples": 976,
    },
}
IMAGE_HEIGHT = 32

disable_progress_bars()


def encode_label(label: str, char_to_id: dict[str, int]) -> list[int]:
    try:
        return [char_to_id[character] for character in label]
    except KeyError as error:
        raise ValueError(f"Label contains unsupported character {error.args[0]!r}: {label!r}") from error


def prepare_image(image: Image.Image) -> tuple[Tensor, int]:
    image = image.convert("L")
    width = max(4, round(image.width * IMAGE_HEIGHT / image.height))
    image = image.resize((width, IMAGE_HEIGHT), Image.Resampling.BILINEAR)
    pixels = torch.frombuffer(bytearray(image.tobytes()), dtype=torch.uint8)
    tensor = pixels.reshape(IMAGE_HEIGHT, width).to(torch.float32).div_(255).unsqueeze(0)
    return tensor, width


def decode_dataset_image(value: Any) -> Image.Image:
    if isinstance(value, Image.Image):
        return value
    if not isinstance(value, dict):
        raise TypeError("Dataset image column did not produce image data.")

    image_bytes = value.get("bytes")
    image_path = value.get("path")
    source = BytesIO(image_bytes) if image_bytes is not None else image_path
    if source is None:
        raise ValueError("Dataset image has neither bytes nor a path.")

    with Image.open(source) as image:
        image.load()
        return image.copy()



def normalize_dataset(cfg: dict[str, Any]) -> datasets.Dataset:
    dataset = load_dataset(
        cfg["name"],
        revision=cfg.get("revision"),
        split=cfg["train_split"],
        streaming=True,
    ).cast_column("image", DatasetImage(decode=False))

    img_column  = dataset.get("image_col", "image")
    lbl_column  = dataset.get("label_col", "label")
    extra_columns = [c for c in dataset.column_names if c not in ("image", "label")]
    if extra_columns:
        print(f"Warning: Dataset {cfg['name']} has unexpected columns: {extra_columns}", file=sys.stderr)
    dataset = dataset.cast_column("Image", DatasetImage(decode=False))
    return dataset


def collate_batch(
    examples: list[tuple[Tensor, list[int], int]],
) -> tuple[Tensor, Tensor, Tensor, Tensor]:
    max_width = max(width for _, _, width in examples)
    images = torch.zeros((len(examples), 1, IMAGE_HEIGHT, max_width), dtype=torch.float32)

    encoded_labels: list[int] = []
    target_lengths = []
    image_widths = []
    for index, (image, label_ids, width) in enumerate(examples):
        images[index, :, :, :width] = image
        encoded_labels.extend(label_ids)
        target_lengths.append(len(label_ids))
        image_widths.append(width)

    return (
        images,
        torch.tensor(encoded_labels, dtype=torch.long),
        torch.tensor(target_lengths, dtype=torch.long),
        torch.tensor(image_widths, dtype=torch.long),
    )


def batches(
    dataset: Iterable[dict[str, Any]],
    batch_size: int,
    sample_limit: int,
    label_column: str,
    char_to_id: dict[str, int],
) -> Iterator[tuple[Tensor, Tensor, Tensor, Tensor]]:
    pending: list[tuple[Tensor, list[int], int]] = []
    iterator = iter(dataset)
    sample_count = 0
    try:
        for row_index, row in enumerate(iterator, start=1):
            try:
                image = decode_dataset_image(row["image"])
            except OSError as error:
                print(
                    f"Skipping unreadable image at streamed row {row_index}: {error}",
                    file=sys.stderr,
                )
                continue

            image_tensor, width = prepare_image(image)
            pending.append(
                (image_tensor, encode_label(str(row[label_column]), char_to_id), width)
            )
            sample_count += 1

            if len(pending) == batch_size:
                yield collate_batch(pending)
                pending = []
            if sample_limit > 0 and sample_count >= sample_limit:
                break
    finally:
        close = getattr(iterator, "close", None)
        if close is not None:
            close()

    if pending:
        yield collate_batch(pending)


def cnn_output_lengths(input_widths: Tensor) -> Tensor:
    # The CRNN CNN downsamples width twice by a factor of two.
    return input_widths.div(4, rounding_mode="floor").clamp_min(1)


def ctc_greedy_decode(
    logits: Tensor, input_lengths: Tensor, alphabet: str
) -> list[str]:
    predictions = logits.argmax(dim=2).transpose(0, 1).cpu()
    decoded: list[str] = []
    for prediction, input_length in zip(predictions, input_lengths):
        previous_id = BLANK_ID
        characters: list[str] = []
        for token_id in prediction[:input_length].tolist():
            if token_id != BLANK_ID and token_id != previous_id:
                characters.append(alphabet[token_id - 1])
            previous_id = token_id
        decoded.append("".join(characters))
    return decoded


def progress_total(sample_limit: int, known_examples: int | None) -> int | None:
    if sample_limit > 0:
        return min(sample_limit, known_examples) if known_examples else sample_limit
    return known_examples


def progress_miniters(total_samples: int | None, batch_size: int) -> int:
    if total_samples is None or total_samples <= 0:
        return 1
    expected_batches = math.ceil(total_samples / batch_size)
    return max(1, math.ceil(expected_batches / 100))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as checkpoint_file:
        for chunk in iter(lambda: checkpoint_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_checkpoint(checkpoint_path: Path, device: torch.device) -> dict[str, Any]:
    checkpoint = torch.load(checkpoint_path, map_location=device, weights_only=True)
    if not isinstance(checkpoint, dict):
        raise ValueError(f"Checkpoint {checkpoint_path} has an invalid format.")
    if checkpoint.get("image_height") != IMAGE_HEIGHT:
        raise ValueError("Checkpoint image height does not match the training script.")
    if not isinstance(checkpoint.get("model_state_dict"), dict):
        raise ValueError("Checkpoint does not contain model weights.")
    if not isinstance(checkpoint.get("hidden_size"), int):
        raise ValueError("Checkpoint does not contain a valid hidden_size.")
    if not isinstance(checkpoint.get("alphabet"), str):
        raise ValueError("Checkpoint does not contain a valid alphabet.")
    return checkpoint


def load_checkpoint_model(
    checkpoint_path: Path, device: torch.device, alphabet: str
) -> CRNN:
    checkpoint = read_checkpoint(checkpoint_path, device)
    if checkpoint["alphabet"] != alphabet:
        raise ValueError(
            "Checkpoint alphabet does not match the selected evaluation dataset."
        )
    hidden_size = checkpoint.get("hidden_size")
    state_dict = checkpoint.get("model_state_dict")
    if not isinstance(hidden_size, int) or hidden_size < 1:
        raise ValueError("Checkpoint does not contain a valid hidden_size.")

    model = CRNN(num_classes=len(alphabet) + 1, hidden_size=hidden_size).to(device)
    model.load_state_dict(state_dict)
    return model


def initialize_from_checkpoint(
    model: CRNN,
    checkpoint_path: Path,
    device: torch.device,
    target_alphabet: str,
) -> None:
    checkpoint = read_checkpoint(checkpoint_path, device)
    source_alphabet = checkpoint["alphabet"]
    if len(set(source_alphabet)) != len(source_alphabet):
        raise ValueError("Checkpoint alphabet contains duplicate characters.")
    if checkpoint["hidden_size"] != model.rnn.hidden_size:
        raise ValueError(
            "Checkpoint hidden_size does not match --hidden-size."
        )

    source_state = checkpoint["model_state_dict"]
    target_state = model.state_dict()
    if source_alphabet == target_alphabet:
        model.load_state_dict(source_state)
        return

    for name, target_tensor in target_state.items():
        if name.startswith("classifier."):
            continue
        source_tensor = source_state.get(name)
        if source_tensor is None or source_tensor.shape != target_tensor.shape:
            raise ValueError(
                f"Checkpoint model architecture does not match at {name}."
            )
        target_tensor.copy_(source_tensor)

    source_character_ids = {
        character: index + 1 for index, character in enumerate(source_alphabet)
    }
    target_character_ids = {
        character: index + 1 for index, character in enumerate(target_alphabet)
    }
    source_weights = source_state.get("classifier.weight")
    source_bias = source_state.get("classifier.bias")
    if source_weights is None or source_bias is None:
        raise ValueError("Checkpoint classifier weights are missing.")
    target_state["classifier.weight"][BLANK_ID].copy_(source_weights[BLANK_ID])
    target_state["classifier.bias"][BLANK_ID].copy_(source_bias[BLANK_ID])
    for character, source_id in source_character_ids.items():
        target_id = target_character_ids.get(character)
        if target_id is not None:
            target_state["classifier.weight"][target_id].copy_(
                source_weights[source_id]
            )
            target_state["classifier.bias"][target_id].copy_(
                source_bias[source_id]
            )
    model.load_state_dict(target_state)


def edit_distance(reference: Sequence[str], hypothesis: Sequence[str]) -> int:
    previous_row = list(range(len(hypothesis) + 1))
    for reference_index, reference_item in enumerate(reference, start=1):
        current_row = [reference_index]
        for hypothesis_index, hypothesis_item in enumerate(hypothesis, start=1):
            current_row.append(
                min(
                    current_row[-1] + 1,
                    previous_row[hypothesis_index] + 1,
                    previous_row[hypothesis_index - 1]
                    + (reference_item != hypothesis_item),
                )
            )
        previous_row = current_row
    return previous_row[-1]


def validate(
    model: CRNN,
    args: argparse.Namespace,
    device: torch.device,
    cfg: dict[str, Any],
    alphabet: str,
) -> tuple[float, float, float, float]:
    model.eval()
    val_dataset = load_dataset(
        cfg["name"],
        revision=cfg["revision"],
        split=cfg["validation_split"],
        streaming=True,
    ).cast_column("image", DatasetImage(decode=False))
    val_loss_total = 0.0
    val_batch_count = 0
    correct_predictions = 0
    validation_samples = 0
    total_character_errors = 0
    total_characters = 0
    total_word_errors = 0
    total_words = 0
    ctc_loss = nn.CTCLoss(blank=BLANK_ID, zero_infinity=True)
    validation_total = progress_total(
        args.val_samples, cfg.get("validation_examples")
    )
    with tqdm(
        total=validation_total,
        desc="Validation",
        unit="sample",
        miniters=progress_miniters(validation_total, args.batch_size),
    ) as progress:
        with torch.inference_mode():
            for images, targets, target_lengths, image_widths in batches(
                val_dataset,
                args.batch_size,
                args.val_samples,
                cfg["label_column"],
                {character: index + 1 for index, character in enumerate(alphabet)},
            ):
                images = images.to(device)
                logits = model(images)
                log_probs = logits.log_softmax(dim=2)
                input_lengths = cnn_output_lengths(image_widths)
                val_loss_total += ctc_loss(
                    log_probs, targets, input_lengths, target_lengths
                ).item()
                val_batch_count += 1

                predictions = ctc_greedy_decode(logits, input_lengths, alphabet)
                target_sequences = targets.split(target_lengths.tolist())
                character_errors = 0
                character_count = 0
                word_errors = 0
                word_count = 0
                for pred_text, target_seq in zip(predictions, target_sequences):
                    target_text = "".join(alphabet[i - 1] for i in target_seq)
                    if pred_text == target_text:
                        correct_predictions += 1
                    character_errors += edit_distance(target_text, pred_text)
                    character_count += len(target_text)
                    reference_words = target_text.split()
                    predicted_words = pred_text.split()
                    word_errors += edit_distance(reference_words, predicted_words)
                    word_count += len(reference_words)
                total_character_errors += character_errors
                total_characters += character_count
                total_word_errors += word_errors
                total_words += word_count
                validation_samples += len(target_sequences)
                progress.update(len(target_sequences))

    if val_batch_count == 0:
        raise RuntimeError("The validation split produced no batches.")
    return (
        val_loss_total / val_batch_count,
        correct_predictions / validation_samples,
        total_character_errors / max(1, total_characters),
        total_word_errors / max(1, total_words),
    )


def save_loss_plot(
    train_losses: list[float],
    validation_epochs: list[int],
    validation_losses: list[float],
    output_path: Path,
) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output_path.parent.mkdir(parents=True, exist_ok=True)
    plt.figure()
    plt.plot(range(1, len(train_losses) + 1), train_losses, label="Training")
    if validation_losses:
        plt.plot(
            validation_epochs,
            validation_losses,
            marker="o",
            label="Validation",
        )
    plt.xlabel("Epoch")
    plt.ylabel("CTC loss")
    plt.title("CRNN training and validation loss")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    temporary_path = output_path.with_name(
        f".{output_path.stem}.tmp{output_path.suffix}"
    )
    try:
        plt.savefig(temporary_path, dpi=150)
        temporary_path.replace(output_path)
    finally:
        plt.close()
        temporary_path.unlink(missing_ok=True)


def train(args: argparse.Namespace) -> None:
    torch.manual_seed(args.seed)
    configs = [DATASETS[args.dataset]]
    cfg = configs[0]
    if len(configs) > 1:
        alphabet = IAM_ALPHABET
    else:
        alphabet = cfg["alphabet"]
    char_to_id = {
        character: index + 1 for index, character in enumerate(alphabet)
    }
    alphabet_size = len(alphabet) + 1  # CTC blank is class 0.
    best_val_loss = float("inf")
    train_losses: list[float] = []
    validation_epochs: list[int] = []
    validation_losses: list[float] = []

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if args.evaluate_only:
        if args.initialize_from is not None:
            raise ValueError("--initialize-from cannot be used with --evaluate-only.")
        model = load_checkpoint_model(args.checkpoint, device, alphabet)
        validation_loss, validation_accuracy, cer, wer = validate(
            model, args, device, cfg, alphabet
        )
        print(
            f"Dataset: {args.dataset} | Checkpoint: {args.checkpoint} | "
            f"val_loss={validation_loss:.4f} | "
            f"val_exact_accuracy={validation_accuracy:.4f} | "
            f"val_CER={cer:.4f} | val_WER={wer:.4f}"
        )
        return

    model = CRNN(num_classes=alphabet_size, hidden_size=args.hidden_size).to(device)
    if args.initialize_from is not None:
        initialize_from_checkpoint(
            model, args.initialize_from, device, alphabet
        )
        print(f"Initialized model weights from {args.initialize_from}")
    source_checkpoint_sha256 = (
        sha256_file(args.initialize_from)
        if args.initialize_from is not None
        else None
    )
    training_config = {
        "dataset": args.dataset,
        "dataset_id": [cfg["name"]],
        "dataset_revision": cfg["revision"],
        "train_split": cfg["train_split"],
        "validation_split": cfg["validation_split"],
        "samples_per_epoch": args.samples,
        "validation_samples": args.val_samples,
        "batch_size": args.batch_size,
        "epochs_requested": args.epochs,
        "learning_rate": args.learning_rate,
        "seed": args.seed,
        "shuffle_buffer": args.shuffle_buffer,
        "validation_frequency": args.validation_frequency,
        "initialize_from": str(args.initialize_from) if args.initialize_from else None,
        "initialize_from_sha256": source_checkpoint_sha256,
        "device": str(device),
        "python_version": sys.version.split()[0],
        "torch_version": str(torch.__version__),
        "datasets_version": datasets.__version__,
        "pillow_version": PIL.__version__,
    }
    optimizer = AdamW(model.parameters(), lr=args.learning_rate)
    ctc_loss = nn.CTCLoss(blank=BLANK_ID, zero_infinity=True)
    args.checkpoint.parent.mkdir(parents=True, exist_ok=True)

    for epoch in range(args.epochs):
        model.train()
        if epoch == 1 and args.initialize_from is not None:
            dataset = normalize_dataset(cfg)

            if args.shuffle_buffer > 1:
                dataset = dataset.shuffle(
                    seed=args.seed + epoch,
                    buffer_size=args.shuffle_buffer,
                )

        else:
            from datasets import interleave_datasets
            train_datasets = []
            for source_cfg in configs:
                dataset = normalize_dataset(source_cfg)
                if args.shuffle_buffer > 1:
                    dataset = dataset.shuffle(
                        seed=args.seed + epoch,
                        buffer_size=args.shuffle_buffer,
                )
                train_datasets.append(dataset)

            dataset = interleave_datasets(
                train_datasets,
                probabilities=[0.5, 0.5],
                seed=args.seed + epoch,
                stopping_strategy="all_exhausted",
            )

        epoch_loss = 0.0
        batch_count = 0
        train_total = progress_total(
            args.samples, cfg.get("train_examples")
        )
        with tqdm(
            total=train_total,
            desc=f"Epoch {epoch + 1}/{args.epochs}",
            unit="sample",
            miniters=progress_miniters(train_total, args.batch_size),
        ) as progress:
            for images, targets, target_lengths, image_widths in batches(
                dataset,
                args.batch_size,
                args.samples,
                cfg["label_column"],
                char_to_id,
            ):
                images = images.to(device)
                logits = model(images)
                log_probs = logits.log_softmax(dim=2)
                input_lengths = cnn_output_lengths(image_widths)
                loss = ctc_loss(log_probs, targets, input_lengths, target_lengths)

                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                optimizer.step()

                epoch_loss += loss.item()
                batch_count += 1
                progress.update(images.shape[0])

        if batch_count == 0:
            raise RuntimeError("The dataset produced no training batches.")

        train_loss = epoch_loss / batch_count
        train_losses.append(train_loss)
        if epoch > 0 and epoch % args.validation_frequency != 0:
            print(
                f"Epoch {epoch + 1}/{args.epochs} | "
                f"train_loss={train_loss:.4f} | validation_skipped"
            )
            save_loss_plot(
                train_losses,
                validation_epochs,
                validation_losses,
                args.loss_plot,
            )
            continue

        validation_loss, validation_accuracy, cer, wer = validate(
            model, args, device, cfg, alphabet
        )
        validation_epochs.append(epoch + 1)
        validation_losses.append(validation_loss)
        print(
            f"Epoch {epoch + 1}/{args.epochs} | "
            f"train_loss={train_loss:.4f} | "
            f"val_loss={validation_loss:.4f} | "
            f"val_exact_accuracy={validation_accuracy:.4f} | "
            f"val_CER={cer:.4f} | val_WER={wer:.4f}"
        )
        if validation_loss < best_val_loss:
            best_val_loss = validation_loss
            torch.save(
                {
                    "epoch": epoch + 1,
                    "model_state_dict": model.state_dict(),
                    "optimizer_state_dict": optimizer.state_dict(),
                    "alphabet": alphabet,
                    "blank_id": BLANK_ID,
                    "image_height": IMAGE_HEIGHT,
                    "hidden_size": args.hidden_size,
                    "validation_loss": validation_loss,
                    "dataset": args.dataset,
                    "training_config": training_config,
                },
                args.checkpoint,
            )
            print(f"Saved best checkpoint to {args.checkpoint}")

        save_loss_plot(
            train_losses,
            validation_epochs,
            validation_losses,
            args.loss_plot,
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        choices=DATASETS,
        default="mjsynth",
        help="Dataset profile: mjsynth or iam-line.",
    )
    parser.add_argument(
        "--dataset2",
        choices=DATASETS,
        default="null",
        help="Second dataset profile: mjsynth or iam-line.",
    )

    parser.add_argument("--samples", type=int, default=32, help="Rows to stream per epoch; 0 means all.")
    parser.add_argument(
        "--val-samples",
        type=int,
        default=256,
        help="Validation rows per epoch; 0 means the whole validation split.",
    )
    parser.add_argument(
        "--shuffle-buffer",
        type=int,
        default=10000,
        help="Rows held for approximate streaming shuffle; larger values use more memory.",
    )
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--hidden-size", type=int, default=128)
    parser.add_argument("--learning-rate", type=float, default=1e-3)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--evaluate-only",
        action="store_true",
        help="Evaluate --checkpoint on the selected dataset's validation split without training or saving.",
    )
    parser.add_argument(
        "--initialize-from",
        type=Path,
        help="Initialize model weights from a checkpoint, transferring shared characters if needed.",
    )
    parser.add_argument(
        "--validation-frequency",
        type=int,
        default=1,
        help="Validate on the first epoch and then every N epochs.",
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=None,
        help="Where to save the trained model.",
    )
    parser.add_argument(
        "--loss-plot",
        type=Path,
        default=None,
        help="Where to save the training/validation loss graph.",
    )
    args = parser.parse_args()
    if args.samples < 0 or args.val_samples < 0:
        parser.error("--samples and --val-samples must be 0 (all rows) or positive integers.")
    if args.batch_size < 1 or args.epochs < 1 or args.hidden_size < 1:
        parser.error("--batch-size, --epochs, and --hidden-size must be positive.")
    if args.validation_frequency < 1:
        parser.error("--validation-frequency must be positive.")
    if args.shuffle_buffer < 1:
        parser.error("--shuffle-buffer must be positive.")
    if args.evaluate_only and args.initialize_from is not None:
        parser.error("--initialize-from cannot be used with --evaluate-only.")
    checkpoint_prefix = "crnn_iam" if args.dataset == "iam-line" else "crnn"
    if args.checkpoint is None:
        args.checkpoint = Path(f"{checkpoint_prefix}_checkpoint.pt")
    if args.loss_plot is None:
        args.loss_plot = Path(f"{checkpoint_prefix}_loss.png")
    return args


if __name__ == "__main__":
    train(parse_args())