"""Thread-safe IndoBERT model manager with atomic checkpoint activation (NFR-04)."""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Protocol

from ml.preprocessing import normalize_text
from ml.security import resolve_model_dir


class ModelBackend(Protocol):
    model_version: str
    num_labels: int
    device: str

    def predict_proba(self, cleaned_text: str) -> dict[str, float]:
        ...


class ModelNotReadyError(RuntimeError):
    """Raised when inference or evaluation is requested before a model is loaded."""


class IndoBertModelArtifact:
    """Loaded Hugging Face IndoBERT sequence classifier for intent inference."""

    def __init__(
        self,
        model_dir: Path,
        model_version: str,
        max_seq_length: int = 128,
    ) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        label_map_path = model_dir / "label_map.json"
        if not label_map_path.is_file():
            raise FileNotFoundError(f"Missing label_map.json in {model_dir}")

        label_map_data = json.loads(label_map_path.read_text(encoding="utf-8"))
        self.id_to_intent: dict[int, str] = {
            int(k): v for k, v in label_map_data["id_to_intent"].items()
        }
        self.model_version = model_version
        self.num_labels = len(self.id_to_intent)
        self.max_seq_length = max_seq_length
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

        self._torch = torch
        self._tokenizer = AutoTokenizer.from_pretrained(str(model_dir))
        self._model = AutoModelForSequenceClassification.from_pretrained(str(model_dir))
        self._model.to(self.device)
        self._model.eval()

    def predict_proba(self, cleaned_text: str) -> dict[str, float]:
        torch = self._torch
        encoded = self._tokenizer(
            cleaned_text,
            truncation=True,
            max_length=self.max_seq_length,
            return_tensors="pt",
        )
        encoded = {k: v.to(self.device) for k, v in encoded.items()}
        with torch.no_grad():
            logits = self._model(**encoded).logits
            probs = torch.softmax(logits, dim=-1).squeeze(0).detach().cpu().tolist()
        if isinstance(probs, float):
            probs = [probs]
        return {self.id_to_intent[idx]: float(prob) for idx, prob in enumerate(probs)}


class ModelManager:
    """Manages active model reference, atomic `active_model.json` swaps, and retention."""

    def __init__(
        self,
        storage_dir: Path,
        base_model_name: str,
        oos_threshold: float = 0.65,
        max_seq_length: int = 128,
        max_backups: int = 1,
    ) -> None:
        self.storage_dir = Path(storage_dir)
        self.base_model_name = base_model_name
        self.oos_threshold = oos_threshold
        self.max_seq_length = max_seq_length
        self.max_backups = max_backups
        self._lock = threading.RLock()
        self._model: ModelBackend | None = None
        self._active_version: str | None = None
        self._version_history: list[str] = []

    @property
    def active_model_version(self) -> str | None:
        with self._lock:
            return self._active_version

    def get_health_info(self, is_training: bool = False) -> dict[str, Any]:
        with self._lock:
            return {
                "status": "ok",
                "model_loaded": self._model is not None,
                "active_model_version": self._active_version,
                "base_model": self.base_model_name,
                "num_labels": self._model.num_labels if self._model is not None else 0,
                "oos_threshold": self.oos_threshold,
                "device": self._model.device if self._model is not None else "cpu",
                "is_training": is_training,
            }

    def get_active_model(self) -> ModelBackend:
        with self._lock:
            if self._model is None:
                raise ModelNotReadyError("No active IndoBERT model checkpoint is loaded.")
            return self._model

    def predict(self, text: str, top_k: int = 3) -> dict[str, Any]:
        start = time.perf_counter()
        cleaned = normalize_text(text)
        if not cleaned:
            raise ValueError("Input text is empty after normalization")

        with self._lock:
            if self._model is None or self._active_version is None:
                raise ModelNotReadyError("No active IndoBERT model checkpoint is loaded.")
            probs = self._model.predict_proba(cleaned)
            model_version = self._active_version

        ranked = sorted(probs.items(), key=lambda item: item[1], reverse=True)
        top_code, top_conf = ranked[0]
        top_conf_rounded = round(float(top_conf), 6)
        top_candidates = [
            {"intent_code": code, "confidence": round(float(conf), 6)}
            for code, conf in ranked[:top_k]
        ]
        latency_ms = round((time.perf_counter() - start) * 1000.0, 3)

        return {
            "text_clean": cleaned,
            "predicted_intent_code": top_code,
            "confidence": top_conf_rounded,
            "threshold": self.oos_threshold,
            "is_in_scope": top_conf_rounded >= self.oos_threshold,
            "top_k": top_candidates,
            "model_version": model_version,
            "latency_ms": latency_ms,
        }

    def activate_model(self, model: ModelBackend, model_version: str) -> None:
        """Atomically persist `active_model.json`, hot-swap reference, and prune old backups."""
        # Validate version identifier & containment before touching disk
        resolve_model_dir(self.storage_dir, model_version)

        with self._lock:
            self.storage_dir.mkdir(parents=True, exist_ok=True)
            pointer_path = self.storage_dir / "active_model.json"
            tmp_path = self.storage_dir / f".active_model.{os.getpid()}.tmp"
            payload = {"active_model_version": model_version}
            tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(tmp_path, pointer_path)

            self._model = model
            self._active_version = model_version
            if model_version in self._version_history:
                self._version_history.remove(model_version)
            self._version_history.append(model_version)

        self._prune_old_checkpoints()

    def _prune_old_checkpoints(self) -> None:
        models_dir = self.storage_dir / "models"
        if not models_dir.is_dir():
            return

        keep_count = 1 + self.max_backups
        with self._lock:
            keep_versions = set(self._version_history[-keep_count:])
            if self._active_version:
                keep_versions.add(self._active_version)

        for entry in sorted(models_dir.iterdir()):
            if entry.is_dir() and entry.name not in keep_versions:
                shutil.rmtree(entry, ignore_errors=True)

    def load_active_from_disk(self) -> bool:
        """Load the checkpoint referenced by `active_model.json` on startup, if present."""
        pointer_path = self.storage_dir / "active_model.json"
        if not pointer_path.is_file():
            return False
        data = json.loads(pointer_path.read_text(encoding="utf-8"))
        version = data.get("active_model_version")
        if not version:
            return False
        model_dir = resolve_model_dir(self.storage_dir, version)
        if not model_dir.is_dir():
            return False
        artifact = IndoBertModelArtifact(
            model_dir=model_dir,
            model_version=version,
            max_seq_length=self.max_seq_length,
        )
        with self._lock:
            self._model = artifact
            self._active_version = version
            if version not in self._version_history:
                self._version_history.append(version)
        return True
