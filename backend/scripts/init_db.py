"""Idempotent PostgreSQL migration runner & admin bootstrap script for JuruIF.

Usage:
  # Apply all SQL migrations in db/migrations/
  .\.venv\Scripts\python.exe -m backend.scripts.init_db

  # Apply migrations and create/update an admin user
  .\.venv\Scripts\python.exe -m backend.scripts.init_db --admin-email admin@juruif.local --admin-password "..."
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

import psycopg

from backend.app.config import BackendSettings
from backend.app.security import hash_password

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MIGRATIONS_DIR = REPO_ROOT / "db" / "migrations"


def apply_migrations(database_url: str, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Execute all ordered `*.sql` files in `db/migrations/` idempotently."""
    if not database_url.strip():
        raise ValueError("DATABASE_URL is required to run migrations.")
    sql_files = sorted(migrations_dir.glob("*.sql"))
    if not sql_files:
        raise FileNotFoundError(f"No migration SQL files found in {migrations_dir}")

    applied: list[str] = []
    with psycopg.connect(database_url, autocommit=False) as conn:
        with conn.cursor() as cur:
            for sql_path in sql_files:
                cur.execute(sql_path.read_text(encoding="utf-8"))
                applied.append(sql_path.name)
        conn.commit()
    return applied


def ensure_admin_user(
    database_url: str,
    *,
    email: str,
    password: str,
    full_name: str = "Administrator JuruIF",
) -> dict[str, str]:
    """Idempotently create or update an admin account in `public.users`."""
    cleaned_email = email.strip().lower()
    if not cleaned_email or "@" not in cleaned_email:
        raise ValueError("A valid admin email is required.")
    if len(password) < 8:
        raise ValueError("Admin password must be at least 8 characters.")

    pw_hash = hash_password(password)
    with psycopg.connect(database_url, autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.users (email, password_hash, role, full_name)
                VALUES (%s, %s, 'admin', %s)
                ON CONFLICT (email) DO UPDATE
                SET password_hash = EXCLUDED.password_hash,
                    role = 'admin',
                    full_name = EXCLUDED.full_name
                RETURNING id::text, email, role
                """,
                (cleaned_email, pw_hash, full_name.strip() or "Administrator JuruIF"),
            )
            row = cur.fetchone()
        conn.commit()
    assert row is not None
    return {"id": row[0], "email": row[1], "role": row[2]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply JuruIF PostgreSQL migrations")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL", "") or BackendSettings().database_url,
    )
    parser.add_argument("--admin-email", default=None)
    parser.add_argument("--admin-password", default=None)
    parser.add_argument("--admin-name", default="Administrator JuruIF")
    args = parser.parse_args(argv)

    applied = apply_migrations(args.database_url)
    summary: dict[str, object] = {"status": "ok", "migrations_applied": applied}

    if args.admin_email or args.admin_password:
        if not (args.admin_email and args.admin_password):
            parser.error("Both --admin-email and --admin-password must be provided together.")
        summary["admin"] = ensure_admin_user(
            args.database_url,
            email=args.admin_email,
            password=args.admin_password,
            full_name=args.admin_name,
        )

    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
