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
        "label_column": "text",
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




def normalize_dataset(
    cfg: dict[str, Any], split: str | None = None
) -> datasets.IterableDataset:
    stream = load_dataset(
        cfg["name"],
        revision=cfg["revision"],
        split=split or cfg["train_split"],
        streaming=True,
    ).cast_column("image", DatasetImage(decode=False))

    source_label_column = cfg["label_column"]
    if source_label_column != "label":
        stream = stream.rename_column(source_label_column, "label")

    return stream.select_columns(["image", "label"])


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
    checkpoint_path: Path,
    device: torch.device,
    alphabet: str,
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
    configs: list[dict[str, Any]],
    alphabet: str,
) -> tuple[float, float, float, float]:
    model.eval()
    ctc_loss = nn.CTCLoss(blank=BLANK_ID, zero_infinity=True)
    char_to_id = {character: index + 1 for index, character in enumerate(alphabet)}
    source_metrics: list[dict[str, float | int | str]] = []
    known_validation_examples = [
        cfg["validation_examples"]
        for cfg in configs
        if "validation_examples" in cfg
    ]
    if len(known_validation_examples) == len(configs):
        if args.val_samples > 0:
            validation_total = sum(
                min(args.val_samples, count)
                for count in known_validation_examples
            )
        else:
            validation_total = sum(known_validation_examples)
    else:
        validation_total = (
            args.val_samples * len(configs) if args.val_samples > 0 else None
        )
    with tqdm(
        total=validation_total,
        desc="Validation",
        unit="sample",
        miniters=progress_miniters(validation_total, args.batch_size),
    ) as progress:
        with torch.inference_mode():
            for cfg in configs:
                val_stream = normalize_dataset(cfg, split=cfg["validation_split"])
                metrics: dict[str, float | int | str] = {
                    "name": cfg["name"],
                    "loss_total": 0.0,
                    "batches": 0,
                    "samples": 0,
                    "correct": 0,
                    "character_errors": 0,
                    "characters": 0,
                    "word_errors": 0,
                    "words": 0,
                }
                for images, targets, target_lengths, image_widths in batches(
                    val_stream,
                    args.batch_size,
                    args.val_samples,
                    "label",
                    char_to_id,
                ):
                    images = images.to(device)
                    logits = model(images)
                    log_probs = logits.log_softmax(dim=2)
                    input_lengths = cnn_output_lengths(image_widths)
                    metrics["loss_total"] += ctc_loss(
                        log_probs, targets, input_lengths, target_lengths
                    ).item()
                    metrics["batches"] += 1

                    predictions = ctc_greedy_decode(logits, input_lengths, alphabet)
                    target_sequences = targets.split(target_lengths.tolist())
                    for prediction, target_sequence in zip(
                        predictions, target_sequences
                    ):
                        target = "".join(
                            alphabet[index - 1] for index in target_sequence
                        )
                        metrics["correct"] += prediction == target
                        metrics["character_errors"] += edit_distance(
                            target, prediction
                        )
                        metrics["characters"] += len(target)
                        metrics["word_errors"] += edit_distance(
                            target.split(), prediction.split()
                        )
                        metrics["words"] += len(target.split())
                    metrics["samples"] += len(target_sequences)
                    progress.update(len(target_sequences))
                if metrics["batches"] == 0:
                    raise RuntimeError(
                        f"Validation split for {cfg['name']} produced no batches."
                    )
                source_metrics.append(metrics)

    if not source_metrics:
        raise RuntimeError("The validation split produced no batches.")
    total_samples = sum(int(metrics["samples"]) for metrics in source_metrics)
    total_correct = sum(int(metrics["correct"]) for metrics in source_metrics)
    total_character_errors = sum(
        int(metrics["character_errors"]) for metrics in source_metrics
    )
    total_characters = sum(int(metrics["characters"]) for metrics in source_metrics)
    total_word_errors = sum(
        int(metrics["word_errors"]) for metrics in source_metrics
    )
    total_words = sum(int(metrics["words"]) for metrics in source_metrics)
    for metrics in source_metrics:
        print(
            f"Validation {metrics['name']} | "
            f"loss={float(metrics['loss_total']) / int(metrics['batches']):.4f} | "
            f"exact_accuracy={int(metrics['correct']) / max(1, int(metrics['samples'])):.4f} | "
            f"CER={int(metrics['character_errors']) / max(1, int(metrics['characters'])):.4f} | "
            f"WER={int(metrics['word_errors']) / max(1, int(metrics['words'])):.4f}"
        )
    return (
        sum(
            float(metrics["loss_total"]) / int(metrics["batches"])
            for metrics in source_metrics
        )
        / len(source_metrics),
        total_correct / max(1, total_samples),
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
    dataset_names = (
        args.dataset if isinstance(args.dataset, list) else [args.dataset]
    )
    if len(set(dataset_names)) != len(dataset_names):
        raise ValueError("Dataset profiles must be unique.")

    configs: list[dict[str, Any]] = []
    for name in dataset_names:
        if name not in DATASETS:
            raise ValueError(f"Unknown dataset profile: {name}")
        configs.append(DATASETS[name])
    multiple_datasets = len(configs) > 1
    alphabet = IAM_ALPHABET if multiple_datasets else configs[0]["alphabet"]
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
            model, args, device, configs, alphabet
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
        "dataset_id": [config["name"] for config in configs],
        "dataset_revision": [config["revision"] for config in configs],
        "train_split": [config["train_split"] for config in configs],
        "validation_split": [config["validation_split"] for config in configs],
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
        train_streams = []
        for source_index, cfg in enumerate(configs):
            stream = normalize_dataset(cfg)
            if args.shuffle_buffer > 1:
                stream = stream.shuffle(
                    seed=args.seed + epoch + source_index,
                    buffer_size=args.shuffle_buffer,
                )
            train_streams.append(stream)

        if multiple_datasets:
            from datasets import interleave_datasets

            train_dataset = interleave_datasets(
                train_streams,
                probabilities=[1 / len(train_streams)] * len(train_streams),
                seed=args.seed + epoch,
                stopping_strategy="first_exhausted",
            )
        else:
            train_dataset = train_streams[0]

        epoch_loss = 0.0
        batch_count = 0
        known_train_examples = [
            cfg["train_examples"]
            for cfg in configs
            if "train_examples" in cfg
        ]
        if args.samples > 0:
            train_total = args.samples
        elif len(known_train_examples) == len(configs):
            train_total = (
                min(known_train_examples) * len(configs)
                if multiple_datasets
                else known_train_examples[0]
            )
        else:
            train_total = None
        with tqdm(
            total=train_total,
            desc=f"Epoch {epoch + 1}/{args.epochs}",
            unit="sample",
            miniters=progress_miniters(train_total, args.batch_size),
        ) as progress:
            for images, targets, target_lengths, image_widths in batches(
                train_dataset,
                args.batch_size,
                args.samples,
                "label",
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
            model, args, device, configs, alphabet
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
                    "dataset": dataset_names,
                    "dataset_revisions": [
                        cfg["revision"] for cfg in configs
                    ],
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
        nargs="+",
        choices=DATASETS,
        default=["mjsynth"],
        help="Dataset profile: mjsynth or iam-line.",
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
    dataset_names = args.dataset if isinstance(args.dataset, list) else [args.dataset]
    checkpoint_prefix = (
        "crnn_iam"
        if dataset_names == ["iam-line"]
        else "crnn_mixed"
        if len(dataset_names) > 1
        else "crnn"
    )
    if args.checkpoint is None:
        args.checkpoint = Path(f"{checkpoint_prefix}_checkpoint.pt")
    if args.loss_plot is None:
        args.loss_plot = Path(f"{checkpoint_prefix}_loss.png")
    return args


if __name__ == "__main__":
    train(parse_args())