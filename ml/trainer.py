"""Unified IndoBERT (`indobenchmark/indobert-base-p1`) training & evaluation core (JURU-010).

Shared by both CLI offline experiments and `/internal/v1/train` UI-triggered retraining.
Enforces Windows 11 / RTX 3050 6 GB VRAM guardrails (`max_length=128`, `fp16`,
small batch size + gradient accumulation, and `torch.cuda.empty_cache()`).
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
from pathlib import Path
from typing import Any

from ml.config import MLSettings
from ml.dataset_loader import (
    DEFAULT_ANSWER_DIR,
    DEFAULT_INTENT_DIR,
    load_and_validate_yaml_dataset,
)
from ml.evaluator import evaluate_model
from ml.model_manager import IndoBertModelArtifact, ModelManager
from ml.prepare_dataset import stratified_split
from ml.preprocessing import normalize_text
from ml.security import generate_model_version, resolve_model_dir


def _clear_cuda_cache() -> None:
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass


def train_indobert_model(
    dataset_records: list[dict[str, str]],
    output_dir: Path,
    model_version: str,
    settings: MLSettings,
    epochs: int = 4,
    learning_rate: float = 3e-5,
    seed: int = 42,
) -> tuple[IndoBertModelArtifact, dict[str, Any]]:
    """Fine-tune IndoBERT on stratified 80/10/10 split, save safetensors, and evaluate."""
    import numpy as np
    import torch
    from transformers import (
        AutoModelForSequenceClassification,
        AutoTokenizer,
        Trainer,
        TrainingArguments,
    )

    class _IntentTorchDataset(torch.utils.data.Dataset):
        def __init__(self, encodings: dict[str, Any], labels: list[int]) -> None:
            self.encodings = encodings
            self.labels = labels

        def __len__(self) -> int:
            return len(self.labels)

        def __getitem__(self, idx: int) -> dict[str, Any]:
            item = {k: torch.tensor(v[idx]) for k, v in self.encodings.items()}
            item["labels"] = torch.tensor(self.labels[idx], dtype=torch.long)
            return item

    # Seed determinism
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)

    normalized_records = [
        {
            "Intent": rec["intent_code"],
            "question": rec["question"],
            "question_clean": normalize_text(rec["question"]),
        }
        for rec in dataset_records
    ]

    train_rows, val_rows, test_rows = stratified_split(
        normalized_records, train_ratio=0.80, val_ratio=0.10, test_ratio=0.10, seed=seed
    )

    sorted_intents = sorted({row["Intent"] for row in normalized_records})
    intent_to_id = {code: idx for idx, code in enumerate(sorted_intents)}
    id_to_intent = {str(idx): code for idx, code in enumerate(sorted_intents)}

    _clear_cuda_cache()
    checkpoints_tmp = output_dir / "_hf_runs"
    try:
        tokenizer = AutoTokenizer.from_pretrained(settings.base_model_name)
        train_enc = tokenizer(
            [r["question_clean"] for r in train_rows],
            truncation=True,
            padding=True,
            max_length=settings.max_seq_length,
        )
        val_enc = tokenizer(
            [r["question_clean"] for r in val_rows],
            truncation=True,
            padding=True,
            max_length=settings.max_seq_length,
        )

        train_ds = _IntentTorchDataset(train_enc, [intent_to_id[r["Intent"]] for r in train_rows])
        val_ds = _IntentTorchDataset(val_enc, [intent_to_id[r["Intent"]] for r in val_rows])

        model = AutoModelForSequenceClassification.from_pretrained(
            settings.base_model_name,
            num_labels=len(sorted_intents),
            id2label={idx: code for idx, code in enumerate(sorted_intents)},
            label2id=intent_to_id,
        )

        output_dir.mkdir(parents=True, exist_ok=True)
        use_fp16 = bool(settings.use_fp16 and torch.cuda.is_available())

        training_args = TrainingArguments(
            output_dir=str(checkpoints_tmp),
            num_train_epochs=epochs,
            learning_rate=learning_rate,
            per_device_train_batch_size=settings.train_batch_size,
            per_device_eval_batch_size=settings.train_batch_size,
            gradient_accumulation_steps=settings.grad_accum_steps,
            fp16=use_fp16,
            eval_strategy="epoch",
            save_strategy="no",
            logging_strategy="epoch",
            seed=seed,
            report_to="none",
        )

        trainer = Trainer(
            model=model,
            args=training_args,
            train_dataset=train_ds,
            eval_dataset=val_ds,
        )
        trainer.train()

        # Save final checkpoint in safetensors format + label_map.json
        model.save_pretrained(str(output_dir), safe_serialization=True)
        tokenizer.save_pretrained(str(output_dir))
        (output_dir / "label_map.json").write_text(
            json.dumps(
                {
                    "num_intents": len(sorted_intents),
                    "intent_to_id": intent_to_id,
                    "id_to_intent": id_to_intent,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        # Release training tensors before loading inference artifact for evaluation
        del trainer, model
        _clear_cuda_cache()

        artifact = IndoBertModelArtifact(
            model_dir=output_dir,
            model_version=model_version,
            max_seq_length=settings.max_seq_length,
        )
        test_records = [
            {"intent_code": r["Intent"], "question": r["question_clean"]} for r in test_rows
        ]
        evaluation = evaluate_model(
            model=artifact,
            records=test_records,
            oos_threshold=settings.oos_threshold,
        )
        return artifact, evaluation
    finally:
        if checkpoints_tmp.exists():
            shutil.rmtree(checkpoints_tmp, ignore_errors=True)
        _clear_cuda_cache()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Offline IndoBERT training & evaluation CLI (paired YAML dataset standard)"
    )
    parser.add_argument("--intent-dir", type=Path, default=DEFAULT_INTENT_DIR)
    parser.add_argument("--answer-dir", type=Path, default=DEFAULT_ANSWER_DIR)
    parser.add_argument("--epochs", type=int, default=8)
    parser.add_argument("--learning-rate", type=float, default=3e-5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--activate",
        action="store_true",
        help="Atomically set the newly trained checkpoint as active in active_model.json",
    )
    args = parser.parse_args()

    settings = MLSettings()
    loaded = load_and_validate_yaml_dataset(
        intent_dir=args.intent_dir,
        answer_dir=args.answer_dir,
    )
    dataset_records = [
        {"intent_code": r["Intent"], "question": r["question_clean"]} for r in loaded.records
    ]
    version = generate_model_version()
    output_dir = resolve_model_dir(settings.model_storage_dir, version)

    artifact, evaluation = train_indobert_model(
        dataset_records=dataset_records,
        output_dir=output_dir,
        model_version=version,
        settings=settings,
        epochs=args.epochs,
        learning_rate=args.learning_rate,
        seed=args.seed,
    )
    if args.activate:
        manager = ModelManager(
            storage_dir=settings.model_storage_dir,
            base_model_name=settings.base_model_name,
            oos_threshold=settings.oos_threshold,
            max_seq_length=settings.max_seq_length,
            max_backups=settings.max_backups,
        )
        manager.activate_model(artifact, version)
    print(
        json.dumps(
            {
                "model_version": version,
                "activated": args.activate,
                "domains": loaded.domains,
                "num_intents": len(loaded.canonical_answers),
                "total_questions": len(loaded.records),
                "dataset_sha256": loaded.dataset_sha256,
                "evaluation": evaluation,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
