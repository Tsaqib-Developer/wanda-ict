"""Strict multi-domain YAML dataset loader & validator for JuruIF.

Establishes the authoritative JuruIF YAML Dataset Standard (`yaml_v1`):
  - Intents directory: `data/intent/Intents_<Topic>.yaml`
  - Answers directory: `data/answer/Answers_<Topic>.yaml`

Every future dataset addition MUST adhere to this paired structure and pass
`python -m ml.dataset_loader --validate` before training or database seeding.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
import yaml

from ml.preprocessing import normalize_answer, normalize_text

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INTENT_DIR = PROJECT_ROOT / "data" / "intent"
DEFAULT_ANSWER_DIR = PROJECT_ROOT / "data" / "answer"

DATASET_STANDARD_VERSION = "yaml_v1"
INTENT_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{2,128}$")
DOMAIN_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
INTENT_FILE_RE = re.compile(r"^Intents_([A-Za-z0-9]+)\.yaml$")
ANSWER_FILE_RE = re.compile(r"^Answers_([A-Za-z0-9]+)\.yaml$")
URL_RE = re.compile(r"^https?://\S+$")

VARIATION_CATEGORIES = ("formal", "nonformal", "typo", "singkatan")
MIN_QUESTIONS_PER_INTENT = 10
MAX_QUESTION_LENGTH = 500
MAX_ANSWER_LENGTH = 10_000


class DatasetStandardError(ValueError):
    """Raised when any YAML dataset file violates the JuruIF YAML Dataset Standard."""


class QuestionVariationsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    formal: list[str] = Field(..., min_length=1)
    nonformal: list[str] = Field(..., min_length=1)
    typo: list[str] = Field(..., min_length=1)
    singkatan: list[str] = Field(..., min_length=1)

    @field_validator("formal", "nonformal", "typo", "singkatan")
    @classmethod
    def _validate_non_empty_strings(cls, items: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in items:
            text = normalize_text(str(item))
            if not text:
                raise ValueError("Question variation item cannot be blank")
            if len(text) > MAX_QUESTION_LENGTH:
                raise ValueError(
                    f"Question variation exceeds {MAX_QUESTION_LENGTH} characters: {text[:60]}..."
                )
            cleaned.append(text)
        return cleaned


class IntentEntryModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: str = Field(..., min_length=2, max_length=128)
    description: str = Field(..., min_length=1)
    question_variations: QuestionVariationsModel
    questions: list[str] = Field(..., min_length=MIN_QUESTIONS_PER_INTENT)

    @field_validator("intent")
    @classmethod
    def _validate_intent_code(cls, value: str) -> str:
        code = value.strip()
        if not INTENT_CODE_RE.match(code):
            raise ValueError(
                f"Intent code '{code}' must match {INTENT_CODE_RE.pattern}"
            )
        return code

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str) -> str:
        cleaned = normalize_text(value)
        if not cleaned:
            raise ValueError("Intent description cannot be blank")
        return cleaned

    @field_validator("questions")
    @classmethod
    def _validate_questions(cls, items: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in items:
            text = normalize_text(str(item))
            if not text:
                raise ValueError("Question cannot be blank")
            if len(text) > MAX_QUESTION_LENGTH:
                raise ValueError(
                    f"Question exceeds {MAX_QUESTION_LENGTH} characters: {text[:60]}..."
                )
            cleaned.append(text)
        return cleaned

    @model_validator(mode="after")
    def _validate_questions_match_variations(self) -> IntentEntryModel:
        flattened: list[str] = []
        for category in VARIATION_CATEGORIES:
            flattened.extend(getattr(self.question_variations, category))

        if sorted(flattened) != sorted(self.questions):
            missing = sorted(set(flattened) - set(self.questions))
            extra = sorted(set(self.questions) - set(flattened))
            raise ValueError(
                f"Intent '{self.intent}': `questions` must exactly match flattened "
                f"`question_variations` (missing={missing[:3]}, extra={extra[:3]})"
            )
        return self


class IntentFileModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: str = Field(..., min_length=2, max_length=64)
    source_document: str = Field(..., min_length=1)
    intents: list[IntentEntryModel] = Field(..., min_length=1)

    @field_validator("domain")
    @classmethod
    def _validate_domain(cls, value: str) -> str:
        cleaned = value.strip()
        if not DOMAIN_RE.match(cleaned):
            raise ValueError(f"Domain '{cleaned}' must match snake_case pattern {DOMAIN_RE.pattern}")
        return cleaned

    @field_validator("source_document")
    @classmethod
    def _validate_source_document(cls, value: str) -> str:
        cleaned = normalize_text(value)
        if not cleaned:
            raise ValueError("source_document cannot be blank")
        return cleaned


class AnswerListModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    style: Literal["alpha", "numeric", "bullet"]
    items: list[str] = Field(..., min_length=1)

    @field_validator("items")
    @classmethod
    def _validate_items(cls, items: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in items:
            text = normalize_answer(str(item))
            if not text:
                raise ValueError("Answer list item cannot be blank")
            cleaned.append(text)
        return cleaned


class AnswerBlockModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str | None = None
    list: AnswerListModel | None = None
    link: str | None = None

    @model_validator(mode="after")
    def _validate_exactly_one_block_type(self) -> AnswerBlockModel:
        present = [
            name
            for name in ("text", "list", "link")
            if getattr(self, name) is not None
        ]
        if len(present) != 1:
            raise ValueError(
                "Each answer block must contain exactly one of 'text', 'list', or 'link'"
            )
        if self.text is not None:
            cleaned = normalize_answer(self.text)
            if not cleaned:
                raise ValueError("Answer text block cannot be blank")
            self.text = cleaned
        if self.link is not None:
            cleaned_link = self.link.strip()
            if not URL_RE.match(cleaned_link):
                raise ValueError(f"Answer link must be a valid http(s) URL: {cleaned_link!r}")
            self.link = cleaned_link
        return self


class AnswerEntryModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: str = Field(..., min_length=2, max_length=128)
    answer: list[AnswerBlockModel] = Field(..., min_length=1)
    source_reference: str = Field(..., min_length=1)
    section: list[str] = Field(..., min_length=1)
    page: str | int
    last_update: date | str

    @field_validator("intent")
    @classmethod
    def _validate_intent_code(cls, value: str) -> str:
        code = value.strip()
        if not INTENT_CODE_RE.match(code):
            raise ValueError(f"Intent code '{code}' must match {INTENT_CODE_RE.pattern}")
        return code

    @field_validator("source_reference")
    @classmethod
    def _validate_source_reference(cls, value: str) -> str:
        cleaned = normalize_text(value)
        if not cleaned:
            raise ValueError("source_reference cannot be blank")
        return cleaned

    @field_validator("section")
    @classmethod
    def _validate_section(cls, items: list[str]) -> list[str]:
        cleaned = [normalize_text(str(s)) for s in items if normalize_text(str(s))]
        if not cleaned:
            raise ValueError("section must contain at least one non-empty entry")
        return cleaned

    @field_validator("page")
    @classmethod
    def _validate_page(cls, value: str | int) -> str:
        cleaned = str(value).strip()
        if not cleaned:
            raise ValueError("page cannot be blank")
        return cleaned

    @field_validator("last_update")
    @classmethod
    def _validate_last_update(cls, value: date | str) -> str:
        if isinstance(value, date):
            return value.isoformat()
        cleaned = str(value).strip()
        try:
            return date.fromisoformat(cleaned).isoformat()
        except ValueError as exc:
            raise ValueError(
                f"last_update must be an ISO date YYYY-MM-DD, got {value!r}"
            ) from exc


class AnswerFileModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: str = Field(..., min_length=2, max_length=64)
    source_document: str = Field(..., min_length=1)
    answers: list[AnswerEntryModel] = Field(..., min_length=1)

    @field_validator("domain")
    @classmethod
    def _validate_domain(cls, value: str) -> str:
        cleaned = value.strip()
        if not DOMAIN_RE.match(cleaned):
            raise ValueError(f"Domain '{cleaned}' must match snake_case pattern {DOMAIN_RE.pattern}")
        return cleaned

    @field_validator("source_document")
    @classmethod
    def _validate_source_document(cls, value: str) -> str:
        cleaned = normalize_text(value)
        if not cleaned:
            raise ValueError("source_document cannot be blank")
        return cleaned


def _alpha_marker(index: int) -> str:
    """Return alphabetic list prefix: a., b., ..., z., aa., ab., ..."""
    chars: list[str] = []
    n = index
    while True:
        chars.append(chr(ord("a") + (n % 26)))
        n = n // 26 - 1
        if n < 0:
            break
    return "".join(reversed(chars)) + "."


def render_answer_blocks(blocks: list[AnswerBlockModel]) -> str:
    """Deterministically render structured YAML answer blocks to canonical text."""
    parts: list[str] = []
    for block in blocks:
        if block.text is not None:
            parts.append(block.text)
        elif block.list is not None:
            lines: list[str] = []
            for idx, item in enumerate(block.list.items):
                if block.list.style == "alpha":
                    prefix = _alpha_marker(idx)
                elif block.list.style == "numeric":
                    prefix = f"{idx + 1}."
                else:
                    prefix = "-"
                lines.append(f"{prefix} {item}")
            parts.append("\n".join(lines))
        elif block.link is not None:
            parts.append(block.link)
    return normalize_answer("\n\n".join(part for part in parts if part))


@dataclass(frozen=True)
class LoadedDataset:
    records: list[dict[str, str]]
    canonical_answers: dict[str, str]
    intent_metadata: dict[str, dict[str, Any]]
    intent_files: list[str]
    answer_files: list[str]
    domains: list[str]
    dataset_sha256: str


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return path.name


def discover_dataset_pairs(
    intent_dir: Path = DEFAULT_INTENT_DIR,
    answer_dir: Path = DEFAULT_ANSWER_DIR,
) -> list[tuple[Path, Path]]:
    """Discover and validate paired `Intents_<Topic>.yaml` and `Answers_<Topic>.yaml` files."""
    if not intent_dir.is_dir():
        raise DatasetStandardError(f"Intent dataset directory not found: {intent_dir}")
    if not answer_dir.is_dir():
        raise DatasetStandardError(f"Answer dataset directory not found: {answer_dir}")

    intent_by_topic: dict[str, Path] = {}
    for path in sorted(intent_dir.iterdir()):
        if not path.is_file() or path.name.startswith("."):
            continue
        if path.suffix.lower() not in (".yaml", ".yml"):
            raise DatasetStandardError(
                f"Unsupported file in {intent_dir}: {path.name} (expected Intents_<Topic>.yaml)"
            )
        match = INTENT_FILE_RE.match(path.name)
        if not match:
            raise DatasetStandardError(
                f"Intent filename '{path.name}' violates standard pattern 'Intents_<Topic>.yaml'"
            )
        intent_by_topic[match.group(1)] = path

    answer_by_topic: dict[str, Path] = {}
    for path in sorted(answer_dir.iterdir()):
        if not path.is_file() or path.name.startswith("."):
            continue
        if path.suffix.lower() not in (".yaml", ".yml"):
            raise DatasetStandardError(
                f"Unsupported file in {answer_dir}: {path.name} (expected Answers_<Topic>.yaml)"
            )
        match = ANSWER_FILE_RE.match(path.name)
        if not match:
            raise DatasetStandardError(
                f"Answer filename '{path.name}' violates standard pattern 'Answers_<Topic>.yaml'"
            )
        answer_by_topic[match.group(1)] = path

    if not intent_by_topic:
        raise DatasetStandardError(f"No Intents_<Topic>.yaml files found in {intent_dir}")

    missing_answers = sorted(set(intent_by_topic) - set(answer_by_topic))
    if missing_answers:
        raise DatasetStandardError(
            f"Missing matching Answers_<Topic>.yaml for topics: {missing_answers}"
        )

    missing_intents = sorted(set(answer_by_topic) - set(intent_by_topic))
    if missing_intents:
        raise DatasetStandardError(
            f"Missing matching Intents_<Topic>.yaml for topics: {missing_intents}"
        )

    return [(intent_by_topic[topic], answer_by_topic[topic]) for topic in sorted(intent_by_topic)]


def _parse_yaml_file(path: Path) -> Any:
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DatasetStandardError(f"Failed to read YAML file {path}: {exc}") from exc
    try:
        parsed = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise DatasetStandardError(f"Invalid YAML syntax in {path.name}: {exc}") from exc
    if not isinstance(parsed, dict):
        raise DatasetStandardError(f"YAML root must be a mapping in {path.name}")
    return parsed


def load_and_validate_yaml_dataset(
    intent_dir: Path = DEFAULT_INTENT_DIR,
    answer_dir: Path = DEFAULT_ANSWER_DIR,
    pairs: list[tuple[Path, Path]] | None = None,
) -> LoadedDataset:
    """Load and strictly validate all paired YAML intent/answer files."""
    resolved_pairs = pairs if pairs is not None else discover_dataset_pairs(intent_dir, answer_dir)
    if not resolved_pairs:
        raise DatasetStandardError("No intent/answer YAML pairs provided")

    records: list[dict[str, str]] = []
    canonical_answers: dict[str, str] = {}
    intent_metadata: dict[str, dict[str, Any]] = {}
    intent_files: list[str] = []
    answer_files: list[str] = []
    domains: list[str] = []

    seen_domains: set[str] = set()
    seen_intents: set[str] = set()
    seen_normalized_questions: dict[str, str] = {}
    hasher = hashlib.sha256()

    for intent_path, answer_path in resolved_pairs:
        if not intent_path.is_file():
            raise DatasetStandardError(f"Intent YAML file not found: {intent_path}")
        if not answer_path.is_file():
            raise DatasetStandardError(f"Answer YAML file not found: {answer_path}")

        intent_disp = _display_path(intent_path)
        answer_disp = _display_path(answer_path)
        intent_files.append(intent_disp)
        answer_files.append(answer_disp)

        for disp, path in ((intent_disp, intent_path), (answer_disp, answer_path)):
            hasher.update(disp.encode("utf-8"))
            hasher.update(b"\0")
            hasher.update(path.read_bytes())
            hasher.update(b"\0")

        raw_intents = _parse_yaml_file(intent_path)
        raw_answers = _parse_yaml_file(answer_path)

        try:
            intent_doc = IntentFileModel.model_validate(raw_intents)
        except ValidationError as exc:
            raise DatasetStandardError(
                f"Schema validation failed for {intent_path.name}: {exc}"
            ) from exc

        try:
            answer_doc = AnswerFileModel.model_validate(raw_answers)
        except ValidationError as exc:
            raise DatasetStandardError(
                f"Schema validation failed for {answer_path.name}: {exc}"
            ) from exc

        if intent_doc.domain != answer_doc.domain:
            raise DatasetStandardError(
                f"Domain mismatch between {intent_path.name} ('{intent_doc.domain}') "
                f"and {answer_path.name} ('{answer_doc.domain}')"
            )
        if intent_doc.source_document != answer_doc.source_document:
            raise DatasetStandardError(
                f"source_document mismatch between {intent_path.name} and {answer_path.name}"
            )
        if intent_doc.domain in seen_domains:
            raise DatasetStandardError(f"Duplicate domain '{intent_doc.domain}' across dataset files")
        seen_domains.add(intent_doc.domain)
        domains.append(intent_doc.domain)

        # Validate 1-to-1 intent parity within the pair
        pair_intent_codes: list[str] = [entry.intent for entry in intent_doc.intents]
        if len(pair_intent_codes) != len(set(pair_intent_codes)):
            raise DatasetStandardError(f"Duplicate intent codes detected inside {intent_path.name}")

        pair_answer_map: dict[str, AnswerEntryModel] = {}
        for ans_entry in answer_doc.answers:
            if ans_entry.intent in pair_answer_map:
                raise DatasetStandardError(
                    f"Duplicate answer intent '{ans_entry.intent}' inside {answer_path.name}"
                )
            pair_answer_map[ans_entry.intent] = ans_entry

        intent_set = set(pair_intent_codes)
        answer_set = set(pair_answer_map.keys())
        if intent_set != answer_set:
            only_intents = sorted(intent_set - answer_set)
            only_answers = sorted(answer_set - intent_set)
            raise DatasetStandardError(
                f"1-to-1 intent/answer mismatch in domain '{intent_doc.domain}': "
                f"missing_answers={only_intents[:5]}, missing_intents={only_answers[:5]}"
            )

        for entry in intent_doc.intents:
            if entry.intent in seen_intents:
                raise DatasetStandardError(
                    f"Duplicate intent code '{entry.intent}' across dataset files"
                )
            seen_intents.add(entry.intent)

            ans_entry = pair_answer_map[entry.intent]
            rendered_answer = render_answer_blocks(ans_entry.answer)
            if not rendered_answer or len(rendered_answer) > MAX_ANSWER_LENGTH:
                raise DatasetStandardError(
                    f"Rendered canonical answer for '{entry.intent}' must be 1..{MAX_ANSWER_LENGTH} chars"
                )

            canonical_answers[entry.intent] = rendered_answer
            intent_metadata[entry.intent] = {
                "domain": intent_doc.domain,
                "description": entry.description,
                "source_document": intent_doc.source_document,
                "source_reference": ans_entry.source_reference,
                "section": ans_entry.section,
                "page": ans_entry.page,
                "last_update": ans_entry.last_update,
                "answer_blocks": [
                    blk.model_dump(exclude_none=True) for blk in ans_entry.answer
                ],
            }

            # Map each question back to its variation category for traceability
            category_by_q: dict[str, str] = {}
            for category in VARIATION_CATEGORIES:
                for q in getattr(entry.question_variations, category):
                    category_by_q[q] = category

            for q_clean in entry.questions:
                q_norm = q_clean.lower()
                if q_norm in seen_normalized_questions:
                    prev_intent = seen_normalized_questions[q_norm]
                    raise DatasetStandardError(
                        f"Duplicate normalized question '{q_clean}' in '{entry.intent}' "
                        f"(already exists in '{prev_intent}')"
                    )
                seen_normalized_questions[q_norm] = entry.intent
                records.append(
                    {
                        "Intent": entry.intent,
                        "question": q_clean,
                        "question_clean": q_clean,
                        "domain": intent_doc.domain,
                        "variation_type": category_by_q.get(q_clean, "unknown"),
                    }
                )

    return LoadedDataset(
        records=records,
        canonical_answers=canonical_answers,
        intent_metadata=intent_metadata,
        intent_files=intent_files,
        answer_files=answer_files,
        domains=domains,
        dataset_sha256=hasher.hexdigest(),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate JuruIF paired YAML intent/answer datasets against the yaml_v1 standard."
    )
    parser.add_argument("--intent-dir", type=Path, default=DEFAULT_INTENT_DIR)
    parser.add_argument("--answer-dir", type=Path, default=DEFAULT_ANSWER_DIR)
    parser.add_argument("--validate", action="store_true", help="Validate and print dataset summary")
    args = parser.parse_args(argv)

    try:
        loaded = load_and_validate_yaml_dataset(
            intent_dir=args.intent_dir,
            answer_dir=args.answer_dir,
        )
    except DatasetStandardError as exc:
        print(f"DATASET VALIDATION FAILED: {exc}", file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "status": "valid",
                "standard_version": DATASET_STANDARD_VERSION,
                "domains": loaded.domains,
                "intent_files": loaded.intent_files,
                "answer_files": loaded.answer_files,
                "num_intents": len(loaded.canonical_answers),
                "total_questions": len(loaded.records),
                "dataset_sha256": loaded.dataset_sha256,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
