"""Minimal, non-destructive Bahasa Indonesia text preprocessing for IndoBERT.

`indobenchmark/indobert-base-p1` is a pretrained uncased WordPiece Transformer;
avoid destructive stemming or stopword removal. Apply consistent Unicode NFKC
normalization, control-character removal, and whitespace collapsing across
training and inference.
"""

from __future__ import annotations

import re
import unicodedata

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    """Normalize a student question for IndoBERT tokenization."""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = _CONTROL_CHARS_RE.sub("", normalized)
    return _WHITESPACE_RE.sub(" ", normalized).strip()


def normalize_answer(text: str) -> str:
    """Normalize a canonical answer while preserving internal line breaks and exact wording."""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = _CONTROL_CHARS_RE.sub("", normalized)
    return normalized.strip()
