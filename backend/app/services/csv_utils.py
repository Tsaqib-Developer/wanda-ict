"""Secure CSV import validation & formula-safe CSV export utilities (FR-ADM-02)."""

from __future__ import annotations

import csv
import io
import re

from backend.app.errors import APIError
from ml.preprocessing import normalize_answer, normalize_text

MAX_CSV_BYTES = 5 * 1024 * 1024  # 5 MB (docs/SECURITY_DESIGN.md Section 5)
MAX_CSV_ROWS = 10_000
REQUIRED_CSV_COLUMNS = ("Intent", "question", "answer")
INTENT_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{2,128}$")
ALLOWED_CSV_CONTENT_TYPES = {
    "text/csv",
    "application/csv",
    "application/vnd.ms-excel",
    "application/octet-stream",
}
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def parse_dataset_csv(
    *,
    filename: str | None,
    content_type: str | None,
    raw_bytes: bytes,
) -> tuple[list[dict[str, str]], list[str]]:
    """Validate and parse an uploaded dataset CSV into normalized rows + row errors."""
    fname = (filename or "").strip().lower()
    ctype = (content_type or "").split(";", 1)[0].strip().lower()
    if not fname.endswith(".csv") or (ctype and ctype not in ALLOWED_CSV_CONTENT_TYPES):
        raise APIError(
            400,
            "INVALID_FILE_TYPE",
            "Berkas harus berupa CSV (.csv) dengan tipe konten text/csv.",
        )

    if len(raw_bytes) > MAX_CSV_BYTES:
        raise APIError(
            413,
            "PAYLOAD_TOO_LARGE",
            "Ukuran berkas CSV melebihi batas maksimum 5 MB.",
        )

    try:
        decoded = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise APIError(
            422,
            "INVALID_CSV_ENCODING",
            "Berkas CSV harus menggunakan encoding UTF-8 atau UTF-8-BOM.",
        ) from exc

    reader = csv.DictReader(io.StringIO(decoded))
    if (
        not reader.fieldnames
        or len(reader.fieldnames) != len(REQUIRED_CSV_COLUMNS)
        or set(reader.fieldnames) != set(REQUIRED_CSV_COLUMNS)
    ):
        raise APIError(
            422,
            "INVALID_CSV_HEADERS",
            "Header CSV harus tepat terdiri dari kolom: Intent, question, answer.",
        )

    parsed_rows: list[dict[str, str]] = []
    errors: list[str] = []

    for row_num, raw_row in enumerate(reader, start=2):
        if row_num - 1 > MAX_CSV_ROWS:
            raise APIError(
                422,
                "CSV_ROW_LIMIT_EXCEEDED",
                f"Jumlah baris CSV melebihi batas maksimum {MAX_CSV_ROWS} baris.",
            )

        intent_code = (raw_row.get("Intent") or "").strip()
        question_clean = normalize_text(raw_row.get("question") or "")
        answer_clean = normalize_answer(raw_row.get("answer") or "")

        if not INTENT_CODE_RE.match(intent_code):
            errors.append(f"Baris {row_num}: kode Intent '{intent_code}' tidak valid.")
            continue
        if not question_clean or len(question_clean) > 500:
            errors.append(f"Baris {row_num}: panjang pertanyaan harus 1..500 karakter.")
            continue
        if not answer_clean or len(answer_clean) > 10000:
            errors.append(f"Baris {row_num}: panjang jawaban kanonis harus 1..10000 karakter.")
            continue

        parsed_rows.append(
            {
                "intent_code": intent_code,
                "question_text": question_clean,
                "question_normalized": question_clean.lower(),
                "canonical_answer": answer_clean,
            }
        )

    return parsed_rows, errors


def neutralize_csv_cell(value: str) -> str:
    """Prevent spreadsheet CSV formula injection (`docs/SECURITY_DESIGN.md` Section 5)."""
    if value and value[0] in FORMULA_PREFIXES:
        return f"'{value}"
    return value


def export_dataset_csv(rows: list[dict[str, str]]) -> bytes:
    """Serialize active dataset rows as UTF-8-BOM CSV with formula injection guard."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(REQUIRED_CSV_COLUMNS)
    for row in rows:
        writer.writerow(
            [
                neutralize_csv_cell(row["intent_code"]),
                neutralize_csv_cell(row["question"]),
                neutralize_csv_cell(row["answer"]),
            ]
        )
    return buf.getvalue().encode("utf-8-sig")
