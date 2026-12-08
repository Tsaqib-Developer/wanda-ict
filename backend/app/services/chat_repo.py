"""Native PostgreSQL user-scoped chat repository & canonical answer lookup."""

from __future__ import annotations

from typing import Any, Protocol

from backend.app.db import PostgresDatabase


class ChatRepositoryProtocol(Protocol):
    def get_canonical_answer(self, intent_code: str) -> str | None:
        ...

    def get_representative_questions(self, intent_codes: list[str]) -> dict[str, str]:
        ...

    def create_session(self, user_id: str, access_token: str, title: str) -> dict[str, Any]:
        ...

    def get_session(self, user_id: str, access_token: str, session_id: str) -> dict[str, Any] | None:
        ...

    def add_message(
        self,
        user_id: str,
        access_token: str,
        session_id: str,
        sender: str,
        content: str,
        predicted_intent_code: str | None = None,
        confidence: float | None = None,
        is_in_scope: bool | None = None,
        model_version: str | None = None,
    ) -> dict[str, Any]:
        ...

    def list_sessions(
        self, user_id: str, access_token: str, page: int, page_size: int
    ) -> tuple[list[dict[str, Any]], int]:
        ...

    def get_session_messages(
        self, user_id: str, access_token: str, session_id: str
    ) -> list[dict[str, Any]]:
        ...

    def delete_session(self, user_id: str, access_token: str, session_id: str) -> bool:
        ...

    def delete_message(self, user_id: str, access_token: str, message_id: str) -> bool:
        ...


class PostgresChatRepository:
    """Parameterized PostgreSQL chat repository enforcing strict per-user `user_id` isolation."""

    def __init__(self, db: PostgresDatabase) -> None:
        self.db = db

    def get_canonical_answer(self, intent_code: str) -> str | None:
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT canonical_answer
                    FROM public.intents
                    WHERE intent_code = %s AND is_active = TRUE
                    LIMIT 1
                    """,
                    (intent_code,),
                )
                row = cur.fetchone()
                return str(row["canonical_answer"]) if row else None

    def get_representative_questions(self, intent_codes: list[str]) -> dict[str, str]:
        if not intent_codes:
            return {}
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT DISTINCT ON (i.intent_code)
                           i.intent_code,
                           q.question_text
                    FROM public.intents i
                    JOIN public.intent_questions q ON q.intent_id = i.id
                    WHERE i.intent_code = ANY(%s)
                      AND i.is_active = TRUE
                    ORDER BY i.intent_code, q.created_at ASC, q.ctid ASC
                    """,
                    (intent_codes,),
                )
                return {str(row["intent_code"]): str(row["question_text"]) for row in cur.fetchall()}

    def create_session(self, user_id: str, access_token: str, title: str) -> dict[str, Any]:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.chat_sessions (user_id, title)
                    VALUES (%s::uuid, %s)
                    RETURNING id::text AS id, title, created_at, updated_at
                    """,
                    (user_id, title),
                )
                row = cur.fetchone()
            conn.commit()
        assert row is not None
        return dict(row)

    def get_session(self, user_id: str, access_token: str, session_id: str) -> dict[str, Any] | None:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id::text AS id, title, created_at, updated_at
                    FROM public.chat_sessions
                    WHERE id = %s::uuid AND user_id = %s::uuid
                    LIMIT 1
                    """,
                    (session_id, user_id),
                )
                row = cur.fetchone()
                return dict(row) if row else None

    def add_message(
        self,
        user_id: str,
        access_token: str,
        session_id: str,
        sender: str,
        content: str,
        predicted_intent_code: str | None = None,
        confidence: float | None = None,
        is_in_scope: bool | None = None,
        model_version: str | None = None,
    ) -> dict[str, Any]:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.chat_messages (
                        session_id, user_id, sender, content,
                        predicted_intent_code, confidence, is_in_scope, model_version
                    )
                    VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s)
                    RETURNING id::text AS id, session_id::text AS session_id,
                              user_id::text AS user_id, sender, content,
                              predicted_intent_code, confidence, is_in_scope,
                              model_version, created_at
                    """,
                    (
                        session_id,
                        user_id,
                        sender,
                        content,
                        predicted_intent_code,
                        confidence,
                        is_in_scope,
                        model_version,
                    ),
                )
                created = cur.fetchone()
                cur.execute(
                    """
                    UPDATE public.chat_sessions
                    SET updated_at = NOW()
                    WHERE id = %s::uuid AND user_id = %s::uuid
                    """,
                    (session_id, user_id),
                )
            conn.commit()
        assert created is not None
        return dict(created)

    def list_sessions(
        self, user_id: str, access_token: str, page: int, page_size: int
    ) -> tuple[list[dict[str, Any]], int]:
        del access_token
        offset = (page - 1) * page_size
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) AS total FROM public.chat_sessions WHERE user_id = %s::uuid",
                    (user_id,),
                )
                total_row = cur.fetchone()
                total = int(total_row["total"]) if total_row else 0

                cur.execute(
                    """
                    SELECT id::text AS id, title, created_at, updated_at
                    FROM public.chat_sessions
                    WHERE user_id = %s::uuid
                    ORDER BY updated_at DESC
                    LIMIT %s OFFSET %s
                    """,
                    (user_id, page_size, offset),
                )
                items = [dict(r) for r in cur.fetchall()]
        return items, total

    def get_session_messages(
        self, user_id: str, access_token: str, session_id: str
    ) -> list[dict[str, Any]]:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id::text AS id, sender, content,
                           predicted_intent_code, confidence, is_in_scope, created_at
                    FROM public.chat_messages
                    WHERE session_id = %s::uuid AND user_id = %s::uuid
                    ORDER BY created_at ASC
                    """,
                    (session_id, user_id),
                )
                return [dict(r) for r in cur.fetchall()]

    def delete_session(self, user_id: str, access_token: str, session_id: str) -> bool:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DELETE FROM public.chat_sessions
                    WHERE id = %s::uuid AND user_id = %s::uuid
                    RETURNING id::text
                    """,
                    (session_id, user_id),
                )
                deleted = cur.fetchone() is not None
            conn.commit()
        return deleted

    def delete_message(self, user_id: str, access_token: str, message_id: str) -> bool:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DELETE FROM public.chat_messages
                    WHERE id = %s::uuid AND user_id = %s::uuid
                    RETURNING id::text
                    """,
                    (message_id, user_id),
                )
                deleted = cur.fetchone() is not None
            conn.commit()
        return deleted
