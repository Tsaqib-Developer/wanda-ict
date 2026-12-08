"""Security helpers for the Decoupled ML Microservice (JURU-010)."""

from __future__ import annotations

import hmac
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

_MODEL_VERSION_RE = re.compile(r"^[a-zA-Z0-9._-]+$")


def verify_internal_api_key(provided_key: str | None, expected_key: str) -> bool:
    """Verify `X-Internal-API-Key` using constant-time comparison."""
    if not provided_key or not expected_key:
        return False
    return hmac.compare_digest(provided_key.encode("utf-8"), expected_key.encode("utf-8"))


def generate_model_version() -> str:
    """Generate a server-side safe version tag: `vYYYYMMDD-HHMMSS-<6hex>`."""
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    suffix = uuid.uuid4().hex[:6]
    return f"v{timestamp}-{suffix}"


def resolve_model_dir(storage_dir: Path, model_version: str) -> Path:
    """Resolve `storage_dir/models/<model_version>` with strict path-traversal containment."""
    if not model_version or not _MODEL_VERSION_RE.fullmatch(model_version):
        raise ValueError(f"Invalid model_version identifier: {model_version!r}")
    if model_version in (".", "..") or ".." in model_version:
        raise ValueError(f"Path traversal segment rejected: {model_version!r}")

    models_root = (storage_dir / "models").resolve()
    target = (models_root / model_version).resolve()
    if not target.is_relative_to(models_root) or target == models_root:
        raise ValueError(f"Resolved model path escapes storage root: {model_version!r}")
    return target
