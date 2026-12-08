"""Idempotent paired YAML-to-PostgreSQL dataset seeder for JuruIF.

Reads the authoritative paired YAML datasets (`data/intent/Intents_<Topic>.yaml`
and `data/answer/Answers_<Topic>.yaml`) strictly read-only via `ml.dataset_loader`,
validates schema compliance (`yaml_v1`), renders structured answer blocks into
canonical answers, and supports:
  - `--dry-run` (default): validate dataset integrity with zero side effects.
  - `--output-sql <path>`: emit idempotent PostgreSQL `INSERT ... ON CONFLICT DO NOTHING` SQL.
  - `--apply`: seed PostgreSQL idempotently via `psycopg` using `DATABASE_URL`.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys

import psycopg

from backend.app.config import BackendSettings
from ml.dataset_loader import (
    DEFAULT_ANSWER_DIR,
    DEFAULT_INTENT_DIR,
    DatasetStandardError,
    load_and_validate_yaml_dataset,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class SeedValidationError(ValueError):
    """Raised when the source YAML datasets violate JuruIF schema or integrity invariants."""


@dataclass(frozen=True)
class IntentSeedRecord:
    intent_code: str
    display_name: str
    canonical_answer: str


@dataclass(frozen=True)
class QuestionSeedRecord:
    intent_code: str
    question_text: str
    question_normalized: str


def load_seed_dataset(
    intent_dir: Path = DEFAULT_INTENT_DIR,
    answer_dir: Path = DEFAULT_ANSWER_DIR,
) -> tuple[list[IntentSeedRecord], list[QuestionSeedRecord]]:
    """Load and validate intents and question variations read-only from paired YAML datasets."""
    try:
        loaded = load_and_validate_yaml_dataset(
            intent_dir=intent_dir,
            answer_dir=answer_dir,
        )
    except DatasetStandardError as exc:
        raise SeedValidationError(str(exc)) from exc

    sorted_intents = [
        IntentSeedRecord(
            intent_code=intent_code,
            display_name=intent_code,
            canonical_answer=loaded.canonical_answers[intent_code],
        )
        for intent_code in sorted(loaded.canonical_answers.keys())
    ]
    questions = [
        QuestionSeedRecord(
            intent_code=rec["Intent"],
            question_text=rec["question_clean"],
            question_normalized=rec["question_clean"].lower(),
        )
        for rec in loaded.records
    ]

    if not sorted_intents or not questions:
        raise SeedValidationError("YAML dataset contains zero valid rows")

    return sorted_intents, questions


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def render_idempotent_seed_sql(
    intents: list[IntentSeedRecord],
    questions: list[QuestionSeedRecord],
) -> str:
    """Render an idempotent PostgreSQL seed script using ON CONFLICT DO NOTHING."""
    lines: list[str] = [
        "-- Auto-generated idempotent JuruIF PostgreSQL seed script",
        "BEGIN;",
        "",
        "-- 1. Upsert intents (preserve any admin-edited canonical answers)",
    ]
    for intent in intents:
        lines.append(
            "INSERT INTO public.intents (intent_code, display_name, canonical_answer) "
            f"VALUES ({_sql_literal(intent.intent_code)}, {_sql_literal(intent.display_name)}, "
            f"{_sql_literal(intent.canonical_answer)}) "
            "ON CONFLICT (intent_code) DO NOTHING;"
        )

    lines.append("")
    lines.append("-- 2. Insert question variations idempotently")
    for q in questions:
        lines.append(
            "INSERT INTO public.intent_questions (intent_id, question_text, question_normalized) "
            f"SELECT id, {_sql_literal(q.question_text)}, {_sql_literal(q.question_normalized)} "
            f"FROM public.intents WHERE intent_code = {_sql_literal(q.intent_code)} "
            "ON CONFLICT (question_normalized) DO NOTHING;"
        )

    lines.append("")
    lines.append("COMMIT;")
    lines.append("")
    return "\n".join(lines)


def apply_seed_to_postgres(
    intents: list[IntentSeedRecord],
    questions: list[QuestionSeedRecord],
    database_url: str,
) -> dict[str, int]:
    """Idempotently seed `public.intents` and `public.intent_questions` directly in PostgreSQL."""
    if not database_url.strip():
        raise ValueError("DATABASE_URL is required for --apply")

    with psycopg.connect(database_url, autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO public.intents (intent_code, display_name, canonical_answer)
                VALUES (%s, %s, %s)
                ON CONFLICT (intent_code) DO NOTHING
                """,
                [(i.intent_code, i.display_name, i.canonical_answer) for i in intents],
            )
            cur.execute("SELECT id, intent_code FROM public.intents")
            code_to_id = {row[1]: row[0] for row in cur.fetchall()}

            missing_codes = [i.intent_code for i in intents if i.intent_code not in code_to_id]
            if missing_codes:
                raise RuntimeError(f"Missing intent UUIDs after upsert: {missing_codes[:5]}")

            cur.executemany(
                """
                INSERT INTO public.intent_questions (intent_id, question_text, question_normalized)
                VALUES (%s, %s, %s)
                ON CONFLICT (question_normalized) DO NOTHING
                """,
                [
                    (code_to_id[q.intent_code], q.question_text, q.question_normalized)
                    for q in questions
                ],
            )
        conn.commit()

    return {
        "intents_processed": len(intents),
        "questions_processed": len(questions),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Idempotent JuruIF paired YAML PostgreSQL seeder")
    parser.add_argument("--intent-dir", type=Path, default=DEFAULT_INTENT_DIR)
    parser.add_argument("--answer-dir", type=Path, default=DEFAULT_ANSWER_DIR)
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL", "") or BackendSettings().database_url,
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate dataset integrity without side effects (default)",
    )
    mode_group.add_argument(
        "--output-sql",
        type=Path,
        default=None,
        help="Write an idempotent PostgreSQL seed script to the given path",
    )
    mode_group.add_argument(
        "--apply",
        action="store_true",
        help="Apply seed directly to PostgreSQL via psycopg",
    )
    args = parser.parse_args(argv)

    intents, questions = load_seed_dataset(
        intent_dir=args.intent_dir,
        answer_dir=args.answer_dir,
    )

    if args.output_sql is not None:
        args.output_sql.parent.mkdir(parents=True, exist_ok=True)
        args.output_sql.write_text(
            render_idempotent_seed_sql(intents, questions),
            encoding="utf-8",
        )
        print(
            json.dumps(
                {
                    "mode": "output-sql",
                    "output_path": str(args.output_sql),
                    "intents": len(intents),
                    "questions": len(questions),
                }
            )
        )
        return 0

    if args.apply:
        summary = apply_seed_to_postgres(
            intents=intents,
            questions=questions,
            database_url=args.database_url,
        )
        print(json.dumps({"mode": "apply", **summary}))
        return 0

    print(
        json.dumps(
            {
                "mode": "dry-run",
                "intent_dir": str(args.intent_dir),
                "answer_dir": str(args.answer_dir),
                "intents": len(intents),
                "questions": len(questions),
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
