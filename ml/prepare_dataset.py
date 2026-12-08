"""Phase 3 dataset preparation & deterministic stratified 80/10/10 split pipeline.

Reads the authoritative paired YAML datasets (`data/intent/Intents_<Topic>.yaml`
and `data/answer/Answers_<Topic>.yaml`) via `ml.dataset_loader`, validates strict
schema compliance (`yaml_v1`), and writes reproducible train/val/test splits +
label mappings to `data/processed/`.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import random
from typing import Any

from ml.dataset_loader import (
    DATASET_STANDARD_VERSION,
    DEFAULT_ANSWER_DIR,
    DEFAULT_INTENT_DIR,
    PROJECT_ROOT,
    load_and_validate_yaml_dataset,
)

DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "processed"


def stratified_split(
    records: list[dict[str, str]],
    train_ratio: float = 0.80,
    val_ratio: float = 0.10,
    test_ratio: float = 0.10,
    seed: int = 42,
) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, str]]]:
    """Perform a deterministic, per-intent stratified train/val/test split."""
    if abs((train_ratio + val_ratio + test_ratio) - 1.0) > 1e-9:
        raise ValueError("train_ratio + val_ratio + test_ratio must equal 1.0")

    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for rec in records:
        grouped[rec["Intent"]].append(rec)

    rng = random.Random(seed)
    train_rows: list[dict[str, str]] = []
    val_rows: list[dict[str, str]] = []
    test_rows: list[dict[str, str]] = []

    for intent in sorted(grouped.keys()):
        items = list(grouped[intent])
        rng.shuffle(items)
        total = len(items)
        n_train = round(total * train_ratio)
        n_val = round(total * val_ratio)
        n_test = total - n_train - n_val

        if n_train <= 0 or n_val <= 0 or n_test <= 0:
            raise ValueError(
                f"Intent '{intent}' has {total} samples; cannot form non-empty 80/10/10 split"
            )

        train_rows.extend(items[:n_train])
        val_rows.extend(items[n_train : n_train + n_val])
        test_rows.extend(items[n_train + n_val :])

    return train_rows, val_rows, test_rows


def _write_split_csv(path: Path, rows: list[dict[str, str]], intent_to_id: dict[str, int]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["Intent", "label_id", "question", "question_clean"]
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "Intent": row["Intent"],
                    "label_id": intent_to_id[row["Intent"]],
                    "question": row["question"],
                    "question_clean": row["question_clean"],
                }
            )


def prepare_dataset(
    intent_dir: Path = DEFAULT_INTENT_DIR,
    answer_dir: Path = DEFAULT_ANSWER_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    train_ratio: float = 0.80,
    val_ratio: float = 0.10,
    test_ratio: float = 0.10,
    seed: int = 42,
) -> dict[str, Any]:
    """Run full Phase 3 preparation pipeline on paired YAML datasets and return metadata."""
    loaded = load_and_validate_yaml_dataset(
        intent_dir=intent_dir,
        answer_dir=answer_dir,
    )

    sorted_intents = sorted(loaded.canonical_answers.keys())
    intent_to_id = {intent: idx for idx, intent in enumerate(sorted_intents)}
    id_to_intent = {str(idx): intent for idx, intent in enumerate(sorted_intents)}

    train_rows, val_rows, test_rows = stratified_split(
        loaded.records,
        train_ratio=train_ratio,
        val_ratio=val_ratio,
        test_ratio=test_ratio,
        seed=seed,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    _write_split_csv(output_dir / "train.csv", train_rows, intent_to_id)
    _write_split_csv(output_dir / "val.csv", val_rows, intent_to_id)
    _write_split_csv(output_dir / "test.csv", test_rows, intent_to_id)

    label_map = {
        "standard_version": DATASET_STANDARD_VERSION,
        "num_intents": len(sorted_intents),
        "domains": loaded.domains,
        "intent_to_id": intent_to_id,
        "id_to_intent": id_to_intent,
        "canonical_answers": {k: loaded.canonical_answers[k] for k in sorted_intents},
        "intent_metadata": {k: loaded.intent_metadata[k] for k in sorted_intents},
    }
    (output_dir / "label_map.json").write_text(
        json.dumps(label_map, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    metadata = {
        "dataset_format": DATASET_STANDARD_VERSION,
        "domains": loaded.domains,
        "intent_files": loaded.intent_files,
        "answer_files": loaded.answer_files,
        "dataset_sha256": loaded.dataset_sha256,
        "seed": seed,
        "ratios": {"train": train_ratio, "val": val_ratio, "test": test_ratio},
        "total_rows": len(loaded.records),
        "num_intents": len(sorted_intents),
        "splits": {
            "train": len(train_rows),
            "val": len(val_rows),
            "test": len(test_rows),
        },
        "model_checkpoint": "indobenchmark/indobert-base-p1",
        "out_of_scope_threshold": 0.65,
    }
    (output_dir / "split_metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare JuruIF 80/10/10 stratified dataset splits from paired YAML datasets."
    )
    parser.add_argument("--intent-dir", type=Path, default=DEFAULT_INTENT_DIR)
    parser.add_argument("--answer-dir", type=Path, default=DEFAULT_ANSWER_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    metadata = prepare_dataset(
        intent_dir=args.intent_dir,
        answer_dir=args.answer_dir,
        output_dir=args.output_dir,
        seed=args.seed,
    )
    print(json.dumps(metadata, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
