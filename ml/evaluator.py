"""Reproducible IndoBERT evaluation metrics computation (JURU-010)."""

from __future__ import annotations

from collections import Counter
from typing import Any, Protocol

from sklearn.metrics import accuracy_score, f1_score, precision_recall_fscore_support

from ml.preprocessing import normalize_text


class PredictableModel(Protocol):
    model_version: str

    def predict_proba(self, cleaned_text: str) -> dict[str, float]:
        ...


def evaluate_model(
    model: PredictableModel,
    records: list[dict[str, str]],
    oos_threshold: float = 0.65,
    oos_queries: list[str] | None = None,
    top_confused_limit: int = 20,
) -> dict[str, Any]:
    """Evaluate a model on labeled in-scope records and optional OOS queries."""
    if not records:
        raise ValueError("records must contain at least one labeled sample")

    y_true: list[str] = []
    y_pred: list[str] = []
    confused_pairs: Counter[tuple[str, str]] = Counter()

    for rec in records:
        true_code = rec["intent_code"]
        cleaned = normalize_text(rec["question"])
        probs = model.predict_proba(cleaned)
        pred_code = max(probs.items(), key=lambda item: item[1])[0]
        y_true.append(true_code)
        y_pred.append(pred_code)
        if pred_code != true_code:
            confused_pairs[(true_code, pred_code)] += 1

    labels = sorted(set(y_true) | set(y_pred))
    accuracy = float(accuracy_score(y_true, y_pred))
    macro_f1 = float(f1_score(y_true, y_pred, labels=labels, average="macro", zero_division=0))
    weighted_f1 = float(
        f1_score(y_true, y_pred, labels=labels, average="weighted", zero_division=0)
    )

    precisions, recalls, f1s, supports = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average=None, zero_division=0
    )
    per_class_metrics = {
        label: {
            "precision": round(float(prec), 6),
            "recall": round(float(rec), 6),
            "f1": round(float(f1), 6),
            "support": int(sup),
        }
        for label, prec, rec, f1, sup in zip(labels, precisions, recalls, f1s, supports)
    }

    confusion_matrix_summary = {
        "total_samples": len(y_true),
        "total_errors": sum(confused_pairs.values()),
        "top_confused_pairs": [
            {"actual": actual, "predicted": predicted, "count": count}
            for (actual, predicted), count in confused_pairs.most_common(top_confused_limit)
        ],
    }

    oos_metrics: dict[str, Any] | None = None
    if oos_queries:
        cleaned_oos = [normalize_text(q) for q in oos_queries if normalize_text(q)]
        if cleaned_oos:
            rejected = 0
            for query in cleaned_oos:
                probs = model.predict_proba(query)
                top_conf = max(probs.values()) if probs else 0.0
                if top_conf < oos_threshold:
                    rejected += 1
            total_oos = len(cleaned_oos)
            false_accepted = total_oos - rejected
            oos_metrics = {
                "total_oos": total_oos,
                "rejected_as_oos": rejected,
                "false_accepted": false_accepted,
                "oos_rejection_rate": round(rejected / total_oos, 6),
                "false_accept_rate": round(false_accepted / total_oos, 6),
            }

    return {
        "oos_threshold": oos_threshold,
        "accuracy": round(accuracy, 6),
        "macro_f1": round(macro_f1, 6),
        "weighted_f1": round(weighted_f1, 6),
        "per_class_metrics": per_class_metrics,
        "confusion_matrix_summary": confusion_matrix_summary,
        "oos_metrics": oos_metrics,
    }
