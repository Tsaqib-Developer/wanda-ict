"""Native PostgreSQL repository for Admin CRUD, Training Jobs, Evaluations & Audit Logs."""

from __future__ import annotations

from typing import Any, Protocol

from psycopg.errors import ForeignKeyViolation, UniqueViolation
from psycopg.types.json import Jsonb

from backend.app.db import PostgresDatabase
from backend.app.errors import APIError


class AdminRepositoryProtocol(Protocol):
    def list_intents(
        self,
        access_token: str,
        *,
        page: int,
        page_size: int,
        search: str | None = None,
        is_active: bool | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        ...

    def get_intent(self, access_token: str, intent_id: str) -> dict[str, Any] | None:
        ...

    def get_intent_by_code(self, access_token: str, intent_code: str) -> dict[str, Any] | None:
        ...

    def create_intent(
        self,
        access_token: str,
        *,
        intent_code: str,
        display_name: str | None,
        canonical_answer: str,
        is_active: bool,
    ) -> dict[str, Any]:
        ...

    def update_intent(
        self, access_token: str, intent_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        ...

    def delete_intent(self, access_token: str, intent_id: str) -> bool:
        ...

    def list_questions(
        self,
        access_token: str,
        *,
        page: int,
        page_size: int,
        intent_id: str | None = None,
        search: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        ...

    def create_question(
        self,
        access_token: str,
        *,
        intent_id: str,
        question_text: str,
        question_normalized: str,
    ) -> dict[str, Any]:
        ...

    def update_question(
        self, access_token: str, question_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        ...

    def delete_question(self, access_token: str, question_id: str) -> bool:
        ...

    def get_active_dataset_rows(self, access_token: str) -> list[dict[str, str]]:
        ...

    def has_active_training_job(self, access_token: str) -> bool:
        ...

    def create_training_job(
        self,
        access_token: str,
        *,
        triggered_by: str,
        base_model: str,
        dataset_row_count: int,
        num_intents: int,
        dataset_sha256: str,
        hyperparams: dict[str, Any],
    ) -> dict[str, Any]:
        ...

    def update_training_job(
        self, access_token: str, job_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        ...

    def list_training_jobs(
        self, access_token: str, *, page: int, page_size: int
    ) -> tuple[list[dict[str, Any]], int]:
        ...

    def get_training_job(self, access_token: str, job_id: str) -> dict[str, Any] | None:
        ...

    def list_evaluations(
        self,
        access_token: str,
        *,
        page: int,
        page_size: int,
        trigger_source: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        ...

    def get_evaluation(self, access_token: str, report_id: str) -> dict[str, Any] | None:
        ...

    def get_evaluation_by_training_job(
        self, access_token: str, training_job_id: str
    ) -> dict[str, Any] | None:
        ...

    def create_evaluation(
        self,
        access_token: str,
        *,
        training_job_id: str | None,
        trigger_source: str,
        model_version: str,
        dataset_version: str,
        oos_threshold: float,
        accuracy: float,
        macro_f1: float,
        weighted_f1: float | None,
        per_class_metrics: dict[str, Any],
        confusion_matrix_summary: dict[str, Any],
        oos_metrics: dict[str, Any] | None,
        evaluated_by: str | None,
    ) -> dict[str, Any]:
        ...

    def write_audit_log(
        self,
        access_token: str,
        *,
        admin_id: str,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        ...


class PostgresAdminRepository:
    """Parameterized PostgreSQL repository for Admin operations."""

    _INTENT_UPDATE_ALLOWLIST = frozenset({"display_name", "canonical_answer", "is_active"})
    _QUESTION_UPDATE_ALLOWLIST = frozenset({"intent_id", "question_text", "question_normalized"})
    _TRAINING_JOB_UPDATE_ALLOWLIST = frozenset(
        {"status", "model_version", "error_message", "started_at", "completed_at"}
    )

    def __init__(self, db: PostgresDatabase) -> None:
        self.db = db

    # --- Intents ---
    def list_intents(
        self,
        access_token: str,
        *,
        page: int,
        page_size: int,
        search: str | None = None,
        is_active: bool | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        del access_token
        offset = (page - 1) * page_size
        clauses: list[str] = []
        params: list[Any] = []

        if is_active is not None:
            clauses.append("i.is_active = %s")
            params.append(is_active)
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            clauses.append(
                "(i.intent_code ILIKE %s OR COALESCE(i.display_name, '') ILIKE %s OR i.canonical_answer ILIKE %s)"
            )
            params.extend([pattern, pattern, pattern])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT COUNT(*) AS total FROM public.intents i {where_sql}",
                    params,
                )
                total_row = cur.fetchone()
                total = int(total_row["total"]) if total_row else 0

                cur.execute(
                    f"""
                    SELECT i.id::text AS id, i.intent_code, i.display_name,
                           i.canonical_answer, i.is_active,
                           COUNT(q.id)::int AS question_count,
                           i.created_at, i.updated_at
                    FROM public.intents i
                    LEFT JOIN public.intent_questions q ON q.intent_id = i.id
                    {where_sql}
                    GROUP BY i.id
                    ORDER BY i.intent_code ASC
                    LIMIT %s OFFSET %s
                    """,
                    [*params, page_size, offset],
                )
                items = [dict(r) for r in cur.fetchall()]
        return items, total

    def get_intent(self, access_token: str, intent_id: str) -> dict[str, Any] | None:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT i.id::text AS id, i.intent_code, i.display_name,
                           i.canonical_answer, i.is_active,
                           COUNT(q.id)::int AS question_count,
                           i.created_at, i.updated_at
                    FROM public.intents i
                    LEFT JOIN public.intent_questions q ON q.intent_id = i.id
                    WHERE i.id = %s::uuid
                    GROUP BY i.id
                    LIMIT 1
                    """,
                    (intent_id,),
                )
                row = cur.fetchone()
                return dict(row) if row else None

    def get_intent_by_code(self, access_token: str, intent_code: str) -> dict[str, Any] | None:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT i.id::text AS id, i.intent_code, i.display_name,
                           i.canonical_answer, i.is_active,
                           COUNT(q.id)::int AS question_count,
                           i.created_at, i.updated_at
                    FROM public.intents i
                    LEFT JOIN public.intent_questions q ON q.intent_id = i.id
                    WHERE i.intent_code = %s
                    GROUP BY i.id
                    LIMIT 1
                    """,
                    (intent_code,),
                )
                row = cur.fetchone()
                return dict(row) if row else None

    def create_intent(
        self,
        access_token: str,
        *,
        intent_code: str,
        display_name: str | None,
        canonical_answer: str,
        is_active: bool,
    ) -> dict[str, Any]:
        del access_token
        with self.db.connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO public.intents (intent_code, display_name, canonical_answer, is_active)
                        VALUES (%s, %s, %s, %s)
                        RETURNING id::text AS id, intent_code, display_name,
                                  canonical_answer, is_active,
                                  0::int AS question_count, created_at, updated_at
                        """,
                        (intent_code, display_name, canonical_answer, is_active),
                    )
                    row = cur.fetchone()
                conn.commit()
            except UniqueViolation as exc:
                conn.rollback()
                raise APIError(
                    409, "INTENT_ALREADY_EXISTS", f"Intent '{intent_code}' sudah terdaftar."
                ) from exc
        assert row is not None
        return dict(row)

    def update_intent(
        self, access_token: str, intent_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        filtered = {k: v for k, v in updates.items() if k in self._INTENT_UPDATE_ALLOWLIST}
        if not filtered:
            return self.get_intent(access_token, intent_id)

        set_sql = ", ".join(f"{col} = %s" for col in filtered)
        params = [*filtered.values(), intent_id]

        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    UPDATE public.intents
                    SET {set_sql}
                    WHERE id = %s::uuid
                    RETURNING id::text AS id
                    """,
                    params,
                )
                updated = cur.fetchone()
            conn.commit()
        if updated is None:
            return None
        return self.get_intent(access_token, intent_id)

    def delete_intent(self, access_token: str, intent_id: str) -> bool:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM public.intents WHERE id = %s::uuid RETURNING id::text",
                    (intent_id,),
                )
                deleted = cur.fetchone() is not None
            conn.commit()
        return deleted

    # --- Dataset Questions ---
    def list_questions(
        self,
        access_token: str,
        *,
        page: int,
        page_size: int,
        intent_id: str | None = None,
        search: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        del access_token
        offset = (page - 1) * page_size
        clauses: list[str] = []
        params: list[Any] = []

        if intent_id:
            clauses.append("q.intent_id = %s::uuid")
            params.append(intent_id)
        if search and search.strip():
            clauses.append("q.question_text ILIKE %s")
            params.append(f"%{search.strip()}%")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT COUNT(*) AS total FROM public.intent_questions q {where_sql}",
                    params,
                )
                total_row = cur.fetchone()
                total = int(total_row["total"]) if total_row else 0

                cur.execute(
                    f"""
                    SELECT q.id::text AS id, q.intent_id::text AS intent_id,
                           i.intent_code, q.question_text, q.question_normalized,
                           q.created_at, q.updated_at
                    FROM public.intent_questions q
                    JOIN public.intents i ON i.id = q.intent_id
                    {where_sql}
                    ORDER BY q.created_at DESC
                    LIMIT %s OFFSET %s
                    """,
                    [*params, page_size, offset],
                )
                items = [dict(r) for r in cur.fetchall()]
        return items, total

    def create_question(
        self,
        access_token: str,
        *,
        intent_id: str,
        question_text: str,
        question_normalized: str,
    ) -> dict[str, Any]:
        del access_token
        with self.db.connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO public.intent_questions (intent_id, question_text, question_normalized)
                        VALUES (%s::uuid, %s, %s)
                        RETURNING id::text AS id, intent_id::text AS intent_id,
                                  question_text, question_normalized, created_at, updated_at
                        """,
                        (intent_id, question_text, question_normalized),
                    )
                    row = cur.fetchone()
                    assert row is not None
                    cur.execute(
                        "SELECT intent_code FROM public.intents WHERE id = %s::uuid",
                        (intent_id,),
                    )
                    intent_row = cur.fetchone()
                conn.commit()
            except UniqueViolation as exc:
                conn.rollback()
                raise APIError(
                    409, "QUESTION_ALREADY_EXISTS", "Pertanyaan serupa sudah ada di dataset."
                ) from exc
            except ForeignKeyViolation as exc:
                conn.rollback()
                raise APIError(404, "INTENT_NOT_FOUND", "Intent tidak ditemukan.") from exc
        return {
            **dict(row),
            "intent_code": str(intent_row["intent_code"]) if intent_row else "",
        }

    def update_question(
        self, access_token: str, question_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        del access_token
        filtered = {k: v for k, v in updates.items() if k in self._QUESTION_UPDATE_ALLOWLIST}
        if not filtered:
            return None

        set_parts: list[str] = []
        params: list[Any] = []
        for col, val in filtered.items():
            if col == "intent_id":
                set_parts.append(f"{col} = %s::uuid")
            else:
                set_parts.append(f"{col} = %s")
            params.append(val)
        params.append(question_id)

        with self.db.connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        f"""
                        UPDATE public.intent_questions
                        SET {', '.join(set_parts)}
                        WHERE id = %s::uuid
                        RETURNING id::text AS id, intent_id::text AS intent_id,
                                  question_text, question_normalized, created_at, updated_at
                        """,
                        params,
                    )
                    row = cur.fetchone()
                    if row is None:
                        conn.rollback()
                        return None
                    cur.execute(
                        "SELECT intent_code FROM public.intents WHERE id = %s::uuid",
                        (row["intent_id"],),
                    )
                    intent_row = cur.fetchone()
                conn.commit()
            except UniqueViolation as exc:
                conn.rollback()
                raise APIError(
                    409, "QUESTION_ALREADY_EXISTS", "Pertanyaan serupa sudah ada di dataset."
                ) from exc
            except ForeignKeyViolation as exc:
                conn.rollback()
                raise APIError(404, "INTENT_NOT_FOUND", "Intent tidak ditemukan.") from exc
        return {
            **dict(row),
            "intent_code": str(intent_row["intent_code"]) if intent_row else "",
        }

    def delete_question(self, access_token: str, question_id: str) -> bool:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM public.intent_questions WHERE id = %s::uuid RETURNING id::text",
                    (question_id,),
                )
                deleted = cur.fetchone() is not None
            conn.commit()
        return deleted

    def get_active_dataset_rows(self, access_token: str) -> list[dict[str, str]]:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT i.intent_code, q.question_text AS question, i.canonical_answer AS answer
                    FROM public.intent_questions q
                    JOIN public.intents i ON i.id = q.intent_id
                    WHERE i.is_active = TRUE
                    ORDER BY i.intent_code ASC, q.question_normalized ASC
                    """
                )
                return [dict(r) for r in cur.fetchall()]

    # --- Training Jobs ---
    def has_active_training_job(self, access_token: str) -> bool:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT 1 FROM public.training_jobs
                    WHERE status IN ('queued', 'running')
                    LIMIT 1
                    """
                )
                return cur.fetchone() is not None

    def create_training_job(
        self,
        access_token: str,
        *,
        triggered_by: str,
        base_model: str,
        dataset_row_count: int,
        num_intents: int,
        dataset_sha256: str,
        hyperparams: dict[str, Any],
    ) -> dict[str, Any]:
        del access_token
        with self.db.connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO public.training_jobs (
                            triggered_by, status, base_model, dataset_row_count,
                            num_intents, dataset_sha256, hyperparams
                        )
                        VALUES (%s::uuid, 'queued', %s, %s, %s, %s, %s)
                        RETURNING id::text AS id, triggered_by::text AS triggered_by,
                                  status, model_version, base_model, dataset_row_count,
                                  num_intents, dataset_sha256, hyperparams,
                                  error_message, started_at, completed_at, created_at
                        """,
                        (
                            triggered_by,
                            base_model,
                            dataset_row_count,
                            num_intents,
                            dataset_sha256,
                            Jsonb(hyperparams),
                        ),
                    )
                    row = cur.fetchone()
                conn.commit()
            except UniqueViolation as exc:
                conn.rollback()
                raise APIError(
                    409,
                    "TRAINING_JOB_ALREADY_RUNNING",
                    "Proses retraining lain sedang berjalan.",
                ) from exc
        assert row is not None
        return dict(row)

    def update_training_job(
        self, access_token: str, job_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        del access_token
        filtered = {k: v for k, v in updates.items() if k in self._TRAINING_JOB_UPDATE_ALLOWLIST}
        if not filtered:
            return self.get_training_job("", job_id)

        set_sql = ", ".join(f"{col} = %s" for col in filtered)
        params = [*filtered.values(), job_id]
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    UPDATE public.training_jobs
                    SET {set_sql}
                    WHERE id = %s::uuid
                    RETURNING id::text AS id, triggered_by::text AS triggered_by,
                              status, model_version, base_model, dataset_row_count,
                              num_intents, dataset_sha256, hyperparams,
                              error_message, started_at, completed_at, created_at
                    """,
                    params,
                )
                row = cur.fetchone()
            conn.commit()
        return dict(row) if row else None

    def list_training_jobs(
        self, access_token: str, *, page: int, page_size: int
    ) -> tuple[list[dict[str, Any]], int]:
        del access_token
        offset = (page - 1) * page_size
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS total FROM public.training_jobs")
                total_row = cur.fetchone()
                total = int(total_row["total"]) if total_row else 0

                cur.execute(
                    """
                    SELECT id::text AS id, triggered_by::text AS triggered_by,
                           status, model_version, base_model, dataset_row_count,
                           num_intents, dataset_sha256, hyperparams,
                           error_message, started_at, completed_at, created_at
                    FROM public.training_jobs
                    ORDER BY created_at DESC
                    LIMIT %s OFFSET %s
                    """,
                    (page_size, offset),
                )
                items = [dict(r) for r in cur.fetchall()]
        return items, total

    def get_training_job(self, access_token: str, job_id: str) -> dict[str, Any] | None:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id::text AS id, triggered_by::text AS triggered_by,
                           status, model_version, base_model, dataset_row_count,
                           num_intents, dataset_sha256, hyperparams,
                           error_message, started_at, completed_at, created_at
                    FROM public.training_jobs
                    WHERE id = %s::uuid
                    LIMIT 1
                    """,
                    (job_id,),
                )
                row = cur.fetchone()
                return dict(row) if row else None

    # --- Evaluations ---
    def list_evaluations(
        self,
        access_token: str,
        *,
        page: int,
        page_size: int,
        trigger_source: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        del access_token
        offset = (page - 1) * page_size
        where_sql = "WHERE trigger_source = %s" if trigger_source else ""
        params: list[Any] = [trigger_source] if trigger_source else []

        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT COUNT(*) AS total FROM public.evaluation_reports {where_sql}",
                    params,
                )
                total_row = cur.fetchone()
                total = int(total_row["total"]) if total_row else 0

                cur.execute(
                    f"""
                    SELECT id::text AS id, training_job_id::text AS training_job_id,
                           trigger_source, model_version, dataset_version,
                           oos_threshold, accuracy, macro_f1, weighted_f1,
                           per_class_metrics, confusion_matrix_summary,
                           oos_metrics, evaluated_by::text AS evaluated_by, created_at
                    FROM public.evaluation_reports
                    {where_sql}
                    ORDER BY created_at DESC
                    LIMIT %s OFFSET %s
                    """,
                    [*params, page_size, offset],
                )
                items = [dict(r) for r in cur.fetchall()]
        return items, total

    def get_evaluation(self, access_token: str, report_id: str) -> dict[str, Any] | None:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id::text AS id, training_job_id::text AS training_job_id,
                           trigger_source, model_version, dataset_version,
                           oos_threshold, accuracy, macro_f1, weighted_f1,
                           per_class_metrics, confusion_matrix_summary,
                           oos_metrics, evaluated_by::text AS evaluated_by, created_at
                    FROM public.evaluation_reports
                    WHERE id = %s::uuid
                    LIMIT 1
                    """,
                    (report_id,),
                )
                row = cur.fetchone()
                return dict(row) if row else None

    def get_evaluation_by_training_job(
        self, access_token: str, training_job_id: str
    ) -> dict[str, Any] | None:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id::text AS id, training_job_id::text AS training_job_id,
                           trigger_source, model_version, dataset_version,
                           oos_threshold, accuracy, macro_f1, weighted_f1,
                           per_class_metrics, confusion_matrix_summary,
                           oos_metrics, evaluated_by::text AS evaluated_by, created_at
                    FROM public.evaluation_reports
                    WHERE training_job_id = %s::uuid
                    LIMIT 1
                    """,
                    (training_job_id,),
                )
                row = cur.fetchone()
                return dict(row) if row else None

    def create_evaluation(
        self,
        access_token: str,
        *,
        training_job_id: str | None,
        trigger_source: str,
        model_version: str,
        dataset_version: str,
        oos_threshold: float,
        accuracy: float,
        macro_f1: float,
        weighted_f1: float | None,
        per_class_metrics: dict[str, Any],
        confusion_matrix_summary: dict[str, Any],
        oos_metrics: dict[str, Any] | None,
        evaluated_by: str | None,
    ) -> dict[str, Any]:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.evaluation_reports (
                        training_job_id, trigger_source, model_version, dataset_version,
                        oos_threshold, accuracy, macro_f1, weighted_f1,
                        per_class_metrics, confusion_matrix_summary, oos_metrics, evaluated_by
                    )
                    VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::uuid)
                    RETURNING id::text AS id, training_job_id::text AS training_job_id,
                              trigger_source, model_version, dataset_version,
                              oos_threshold, accuracy, macro_f1, weighted_f1,
                              per_class_metrics, confusion_matrix_summary,
                              oos_metrics, evaluated_by::text AS evaluated_by, created_at
                    """,
                    (
                        training_job_id,
                        trigger_source,
                        model_version,
                        dataset_version,
                        oos_threshold,
                        accuracy,
                        macro_f1,
                        weighted_f1,
                        Jsonb(per_class_metrics),
                        Jsonb(confusion_matrix_summary),
                        Jsonb(oos_metrics) if oos_metrics is not None else None,
                        evaluated_by,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        assert row is not None
        return dict(row)

    # --- Audit Logs ---
    def write_audit_log(
        self,
        access_token: str,
        *,
        admin_id: str,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        del access_token
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.admin_audit_logs (
                        admin_id, action, resource_type, resource_id, details
                    )
                    VALUES (%s::uuid, %s, %s, %s, %s)
                    """,
                    (admin_id, action, resource_type, resource_id, Jsonb(details or {})),
                )
            conn.commit()
