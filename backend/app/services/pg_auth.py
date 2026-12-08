"""Native PostgreSQL Authentication & Profile service (`backend/app/services/pg_auth.py`)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Protocol

from psycopg.errors import UniqueViolation

from backend.app.db import PostgresDatabase
from backend.app.errors import APIError
from backend.app.security import (
    create_jwt_token,
    hash_password,
    verify_jwt_token,
    verify_password,
)


class AuthServiceProtocol(Protocol):
    def register_student(
        self, nim: str, synthetic_email: str, password: str, full_name: str | None
    ) -> dict[str, Any]:
        ...

    def login_with_email(self, email: str, password: str) -> dict[str, Any]:
        ...

    def get_profile(self, user_id: str, access_token: str) -> dict[str, Any] | None:
        ...

    def logout(self, access_token: str) -> None:
        ...


class PostgresAuthService:
    """PostgreSQL-backed authentication service using `scrypt` passwords and HS256 JWTs."""

    def __init__(
        self,
        db: PostgresDatabase,
        jwt_secret: str,
        jwt_expires_seconds: int = 86400,
    ) -> None:
        self.db = db
        self.jwt_secret = jwt_secret
        self.jwt_expires_seconds = jwt_expires_seconds

    def _issue_session(self, profile: dict[str, Any]) -> dict[str, Any]:
        access_token = create_jwt_token(
            user_id=str(profile["id"]),
            role=profile["role"],
            jwt_secret=self.jwt_secret,
            expires_seconds=self.jwt_expires_seconds,
            token_type="access",
        )
        refresh_token = create_jwt_token(
            user_id=str(profile["id"]),
            role=profile["role"],
            jwt_secret=self.jwt_secret,
            expires_seconds=self.jwt_expires_seconds * 7,
            token_type="refresh",
        )
        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "user": {
                "id": str(profile["id"]),
                "role": profile["role"],
                "nim": profile["nim"],
                "full_name": profile["full_name"],
            },
        }

    def register_student(
        self, nim: str, synthetic_email: str, password: str, full_name: str | None
    ) -> dict[str, Any]:
        """Atomically create a student account (`role='student'`) in `public.users`."""
        pw_hash = hash_password(password)
        normalized_email = synthetic_email.strip().lower()
        with self.db.connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO public.users (email, password_hash, role, nim, full_name)
                        VALUES (%s, %s, 'student', %s, %s)
                        RETURNING id::text AS id, role, nim, full_name
                        """,
                        (normalized_email, pw_hash, nim, full_name),
                    )
                    profile = cur.fetchone()
                conn.commit()
            except UniqueViolation as exc:
                conn.rollback()
                raise APIError(409, "NIM_ALREADY_REGISTERED", "NIM sudah terdaftar.") from exc

        if profile is None:
            raise APIError(500, "AUTH_PROVIDER_ERROR", "Gagal mendaftarkan akun mahasiswa.")
        return self._issue_session(profile)

    def login_with_email(self, email: str, password: str) -> dict[str, Any]:
        normalized_email = email.strip().lower()
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id::text AS id, role, nim, full_name, password_hash
                    FROM public.users
                    WHERE lower(email) = %s
                    LIMIT 1
                    """,
                    (normalized_email,),
                )
                row = cur.fetchone()

        if row is None or not verify_password(password, row["password_hash"]):
            raise APIError(401, "INVALID_CREDENTIALS", "NIM/email atau kata sandi tidak valid.")

        return self._issue_session(row)

    def get_profile(self, user_id: str, access_token: str) -> dict[str, Any] | None:
        jti: str | None = None
        try:
            claims = verify_jwt_token(access_token, self.jwt_secret)
            raw_jti = claims.get("jti")
            if isinstance(raw_jti, str) and raw_jti:
                jti = raw_jti
        except APIError:
            return None

        with self.db.connection() as conn:
            with conn.cursor() as cur:
                if jti:
                    cur.execute(
                        "SELECT 1 FROM public.revoked_tokens WHERE jti = %s LIMIT 1",
                        (jti,),
                    )
                    if cur.fetchone() is not None:
                        return None

                cur.execute(
                    """
                    SELECT id::text AS id, role, nim, full_name
                    FROM public.users
                    WHERE id = %s::uuid
                    LIMIT 1
                    """,
                    (user_id,),
                )
                row = cur.fetchone()
                return dict(row) if row is not None else None

    def logout(self, access_token: str) -> None:
        try:
            claims = verify_jwt_token(access_token, self.jwt_secret)
        except APIError:
            return
        jti = claims.get("jti")
        exp = claims.get("exp")
        if not isinstance(jti, str) or not jti or not isinstance(exp, (int, float)):
            return

        expires_at = datetime.fromtimestamp(exp, tz=timezone.utc)
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.revoked_tokens (jti, expires_at)
                    VALUES (%s, %s)
                    ON CONFLICT (jti) DO NOTHING
                    """,
                    (jti, expires_at),
                )
            conn.commit()
