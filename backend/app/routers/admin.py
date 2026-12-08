"""Admin API router (`/api/v1/admin/*`, JURU-012 — FR-ADM-01..05)."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Callable, Literal
import uuid

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile

from backend.app.config import BackendSettings
from backend.app.errors import APIError
from backend.app.schemas.admin import (
    CsvImportResponse,
    DatasetQuestionCreateRequest,
    DatasetQuestionItem,
    DatasetQuestionUpdateRequest,
    EvaluationImportRequest,
    EvaluationReportItem,
    EvaluationRunRequest,
    IntentCreateRequest,
    IntentItem,
    IntentUpdateRequest,
    LiveChatbotTestRequest,
    LiveChatbotTestResponse,
    PaginatedDatasetQuestions,
    PaginatedEvaluations,
    PaginatedIntents,
    PaginatedTrainingJobs,
    TopKCandidate,
    TrainingJobAcceptedResponse,
    TrainingJobCreateRequest,
    TrainingJobItem,
)
from backend.app.schemas.auth import UserProfile
from backend.app.services.admin_repo import AdminRepositoryProtocol
from backend.app.services.chat_repo import ChatRepositoryProtocol
from backend.app.services.csv_utils import (
    MAX_CSV_BYTES,
    export_dataset_csv,
    parse_dataset_csv,
)
from backend.app.services.ml_client import (
    MLClientProtocol,
    MLConflictError,
    MLServiceUnavailableError,
)
from ml.preprocessing import normalize_text

DEFAULT_BASE_MODEL = "indobenchmark/indobert-base-p1"
MIN_INTENTS_FOR_TRAINING = 2
MIN_SAMPLES_PER_INTENT_FOR_SPLIT = 3


def _compute_dataset_sha256(records: list[dict[str, str]]) -> str:
    canonical = json.dumps(
        [{"intent_code": r["intent_code"], "question": r["question"]} for r in records],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def build_admin_router(
    *,
    cfg: BackendSettings,
    require_admin: Callable[..., tuple[UserProfile, str]],
    ml: MLClientProtocol,
    chat_repo: ChatRepositoryProtocol,
    admin_repo: AdminRepositoryProtocol,
    oos_fallback_copy: str,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

    # --- 2.4.1 Intent & Canonical Answer Management (FR-ADM-01) ---
    @router.get("/intents", response_model=PaginatedIntents)
    def list_intents(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        search: str | None = Query(default=None, max_length=120),
        is_active: bool | None = Query(default=None),
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> PaginatedIntents:
        _, token = current
        items, total = admin_repo.list_intents(
            token, page=page, page_size=page_size, search=search, is_active=is_active
        )
        return PaginatedIntents(
            items=[IntentItem(**item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
        )

    @router.post("/intents", status_code=201, response_model=IntentItem)
    def create_intent(
        payload: IntentCreateRequest,
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> IntentItem:
        profile, token = current
        created = admin_repo.create_intent(
            token,
            intent_code=payload.intent_code,
            display_name=payload.display_name,
            canonical_answer=payload.canonical_answer,
            is_active=payload.is_active,
        )
        admin_repo.write_audit_log(
            token,
            admin_id=profile.id,
            action="intent.create",
            resource_type="intent",
            resource_id=created["id"],
            details={"intent_code": created["intent_code"]},
        )
        return IntentItem(**created)

    @router.patch("/intents/{intent_id}", response_model=IntentItem)
    def update_intent(
        intent_id: uuid.UUID,
        payload: IntentUpdateRequest,
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> IntentItem:
        profile, token = current
        updates = payload.model_dump(exclude_unset=True)
        if not updates:
            raise APIError(422, "VALIDATION_ERROR", "Minimal satu kolom harus diubah.")
        updated = admin_repo.update_intent(token, str(intent_id), updates)
        if updated is None:
            raise APIError(404, "INTENT_NOT_FOUND", "Intent tidak ditemukan.")
        admin_repo.write_audit_log(
            token,
            admin_id=profile.id,
            action="intent.update",
            resource_type="intent",
            resource_id=str(intent_id),
            details={"fields": sorted(updates.keys())},
        )
        return IntentItem(**updated)

    @router.delete("/intents/{intent_id}", status_code=204)
    def delete_intent(
        intent_id: uuid.UUID,
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> Response:
        profile, token = current
        deleted = admin_repo.delete_intent(token, str(intent_id))
        if not deleted:
            raise APIError(404, "INTENT_NOT_FOUND", "Intent tidak ditemukan.")
        admin_repo.write_audit_log(
            token,
            admin_id=profile.id,
            action="intent.delete",
            resource_type="intent",
            resource_id=str(intent_id),
        )
        return Response(status_code=204)

    # --- 2.4.2 Dataset Question Management & CSV Import/Export (FR-ADM-02) ---
    @router.get("/dataset", response_model=PaginatedDatasetQuestions)
    def list_dataset_questions(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        intent_id: uuid.UUID | None = Query(default=None),
        search: str | None = Query(default=None, max_length=120),
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> PaginatedDatasetQuestions:
        _, token = current
        items, total = admin_repo.list_questions(
            token,
            page=page,
            page_size=page_size,
            intent_id=str(intent_id) if intent_id else None,
            search=search,
        )
        return PaginatedDatasetQuestions(
            items=[DatasetQuestionItem(**item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
        )

    @router.post("/dataset", status_code=201, response_model=DatasetQuestionItem)
    def create_dataset_question(
        payload: DatasetQuestionCreateRequest,
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> DatasetQuestionItem:
        profile, token = current
        cleaned = normalize_text(payload.question_text)
        if not cleaned or len(cleaned) > 500:
            raise APIError(422, "VALIDATION_ERROR", "Pertanyaan harus 1..500 karakter.")
        created = admin_repo.create_question(
            token,
            intent_id=str(payload.intent_id),
            question_text=cleaned,
            question_normalized=cleaned.lower(),
        )
        admin_repo.write_audit_log(
            token,
            admin_id=profile.id,
            action="dataset.create",
            resource_type="intent_question",
            resource_id=created["id"],
            details={"intent_id": str(payload.intent_id)},
        )
        return DatasetQuestionItem(**created)

    @router.patch("/dataset/{question_id}", response_model=DatasetQuestionItem)
    def update_dataset_question(
        question_id: uuid.UUID,
        payload: DatasetQuestionUpdateRequest,
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> DatasetQuestionItem:
        profile, token = current
        updates: dict[str, Any] = {}
        if payload.intent_id is not None:
            updates["intent_id"] = str(payload.intent_id)
        if payload.question_text is not None:
            cleaned = normalize_text(payload.question_text)
            if not cleaned or len(cleaned) > 500:
                raise APIError(422, "VALIDATION_ERROR", "Pertanyaan harus 1..500 karakter.")
            updates["question_text"] = cleaned
            updates["question_normalized"] = cleaned.lower()
        if not updates:
            raise APIError(422, "VALIDATION_ERROR", "Minimal satu kolom harus diubah.")
        updated = admin_repo.update_question(token, str(question_id), updates)
        if updated is None:
            raise APIError(404, "QUESTION_NOT_FOUND", "Pertanyaan dataset tidak ditemukan.")
        admin_repo.write_audit_log(
            token,
            admin_id=profile.id,
            action="dataset.update",
            resource_type="intent_question",
            resource_id=str(question_id),
            details={"fields": sorted(updates.keys())},
        )
        return DatasetQuestionItem(**updated)

    @router.delete("/dataset/{question_id}", status_code=204)
    def delete_dataset_question(
        question_id: uuid.UUID,
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> Response:
        profile, token = current
        deleted = admin_repo.delete_question(token, str(question_id))
        if not deleted:
            raise APIError(404, "QUESTION_NOT_FOUND", "Pertanyaan dataset tidak ditemukan.")
        admin_repo.write_audit_log(
            token,
            admin_id=profile.id,
            action="dataset.delete",
            resource_type="intent_question",
            resource_id=str(question_id),
        )
        return Response(status_code=204)

    @router.post("/dataset/import", response_model=CsvImportResponse)
    def import_dataset_csv(
        file: UploadFile = File(...),
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> CsvImportResponse:
        profile, token = current
        raw_bytes = file.file.read(MAX_CSV_BYTES + 1)
        parsed_rows, errors = parse_dataset_csv(
            filename=file.filename,
            content_type=file.content_type,
            raw_bytes=raw_bytes,
        )

        intents_by_code: dict[str, dict[str, Any]] = {}
        intents_created = 0
        intents_updated = 0
        questions_inserted = 0
        questions_skipped_duplicate = 0

        for row in parsed_rows:
            code = row["intent_code"]
            intent = intents_by_code.get(code)
            if intent is None:
                intent = admin_repo.get_intent_by_code(token, code)
                if intent is None:
                    intent = admin_repo.create_intent(
                        token,
                        intent_code=code,
                        display_name=None,
                        canonical_answer=row["canonical_answer"],
                        is_active=True,
                    )
                    intents_created += 1
                intents_by_code[code] = intent

            if intent["canonical_answer"] != row["canonical_answer"]:
                updated_intent = admin_repo.update_intent(
                    token,
                    intent["id"],
                    {"canonical_answer": row["canonical_answer"]},
                )
                if updated_intent is not None:
                    intents_by_code[code] = updated_intent
                    intent = updated_intent
                    intents_updated += 1

            try:
                admin_repo.create_question(
                    token,
                    intent_id=intent["id"],
                    question_text=row["question_text"],
                    question_normalized=row["question_normalized"],
                )
                questions_inserted += 1
            except APIError as exc:
                if exc.status_code == 409:
                    questions_skipped_duplicate += 1
                else:
                    errors.append(f"Intent {code}: {exc.message}")

        admin_repo.write_audit_log(
            token,
            admin_id=profile.id,
            action="dataset.import_csv",
            resource_type="intent_question",
            details={
                "intents_created": intents_created,
                "intents_updated": intents_updated,
                "questions_inserted": questions_inserted,
                "questions_skipped_duplicate": questions_skipped_duplicate,
                "error_count": len(errors),
            },
        )
        return CsvImportResponse(
            intents_created=intents_created,
            intents_updated=intents_updated,
            questions_inserted=questions_inserted,
            questions_skipped_duplicate=questions_skipped_duplicate,
            errors=errors,
        )

    @router.get("/dataset/export")
    def export_dataset(
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> Response:
        _, token = current
        rows = admin_repo.get_active_dataset_rows(token)
        csv_bytes = export_dataset_csv(rows)
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="juruif_dataset.csv"'},
        )

    # --- 2.4.3 Live Chatbot Testing (FR-ADM-03) ---
    @router.post("/chatbot/test", response_model=LiveChatbotTestResponse)
    def live_chatbot_test(
        payload: LiveChatbotTestRequest,
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> LiveChatbotTestResponse:
        _profile, _token = current
        cleaned = normalize_text(payload.message)
        if not cleaned:
            raise APIError(422, "VALIDATION_ERROR", "Pesan tidak boleh kosong.")
        try:
            pred = ml.predict(cleaned, top_k=payload.top_k)
        except MLServiceUnavailableError as exc:
            raise APIError(
                503,
                "ML_SERVICE_UNAVAILABLE",
                "Layanan inferensi ML sedang tidak tersedia.",
            ) from exc

        predicted_code = str(pred["predicted_intent_code"])
        confidence = float(pred["confidence"])
        threshold = float(pred.get("threshold", cfg.oos_threshold))
        is_in_scope = bool(pred["is_in_scope"]) and confidence >= cfg.oos_threshold

        if is_in_scope:
            canonical = chat_repo.get_canonical_answer(predicted_code)
            if canonical is not None:
                returned_answer = canonical
            else:
                is_in_scope = False
                returned_answer = oos_fallback_copy
        else:
            returned_answer = oos_fallback_copy

        return LiveChatbotTestResponse(
            query_clean=str(pred.get("text_clean") or cleaned),
            predicted_intent_code=predicted_code,
            confidence=confidence,
            threshold=threshold,
            is_in_scope=is_in_scope,
            returned_answer=returned_answer,
            top_k=[TopKCandidate(**item) for item in pred.get("top_k", [])],
            model_version=str(pred["model_version"]),
            latency_ms=float(pred.get("latency_ms", 0.0)),
        )

    # --- 2.4.4 UI-Triggered Retraining Jobs (FR-ADM-04) ---
    @router.post("/training-jobs", status_code=202, response_model=TrainingJobAcceptedResponse)
    def trigger_training_job(
        payload: TrainingJobCreateRequest,
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> TrainingJobAcceptedResponse:
        profile, token = current
        if admin_repo.has_active_training_job(token):
            raise APIError(
                409,
                "TRAINING_JOB_ALREADY_RUNNING",
                "Proses pelatihan model sedang berjalan.",
            )

        active_rows = admin_repo.get_active_dataset_rows(token)
        counts = Counter(r["intent_code"] for r in active_rows)
        if len(counts) < MIN_INTENTS_FOR_TRAINING or any(
            c < MIN_SAMPLES_PER_INTENT_FOR_SPLIT for c in counts.values()
        ):
            raise APIError(
                422,
                "INSUFFICIENT_DATASET_SAMPLES",
                (
                    f"Minimal {MIN_INTENTS_FOR_TRAINING} intent aktif dengan masing-masing "
                    f"minimal {MIN_SAMPLES_PER_INTENT_FOR_SPLIT} pertanyaan diperlukan untuk pelatihan."
                ),
            )

        dataset_records = [
            {"intent_code": r["intent_code"], "question": r["question"]} for r in active_rows
        ]
        dataset_sha256 = _compute_dataset_sha256(dataset_records)
        hyperparams = {
            "epochs": payload.epochs,
            "learning_rate": payload.learning_rate,
            "seed": payload.seed,
        }

        job = admin_repo.create_training_job(
            token,
            triggered_by=profile.id,
            base_model=DEFAULT_BASE_MODEL,
            dataset_row_count=len(dataset_records),
            num_intents=len(counts),
            dataset_sha256=dataset_sha256,
            hyperparams=hyperparams,
        )

        try:
            ml.trigger_training(
                job_id=job["id"],
                dataset_records=dataset_records,
                dataset_sha256=dataset_sha256,
                epochs=payload.epochs,
                learning_rate=payload.learning_rate,
                seed=payload.seed,
            )
        except MLConflictError as exc:
            admin_repo.update_training_job(
                token,
                job["id"],
                {
                    "status": "failed",
                    "error_message": "TRAINING_JOB_ALREADY_RUNNING",
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                },
            )
            raise APIError(
                409,
                "TRAINING_JOB_ALREADY_RUNNING",
                "Proses pelatihan model sedang berjalan.",
            ) from exc
        except MLServiceUnavailableError as exc:
            admin_repo.update_training_job(
                token,
                job["id"],
                {
                    "status": "failed",
                    "error_message": "ML_SERVICE_UNAVAILABLE",
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                },
            )
            raise APIError(
                503,
                "ML_SERVICE_UNAVAILABLE",
                "Layanan pelatihan ML sedang tidak tersedia.",
            ) from exc

        admin_repo.write_audit_log(
            token,
            admin_id=profile.id,
            action="training.trigger",
            resource_type="training_job",
            resource_id=job["id"],
            details={"dataset_row_count": len(dataset_records), "num_intents": len(counts)},
        )
        return TrainingJobAcceptedResponse(
            job_id=job["id"],
            status="queued",
            base_model=job["base_model"],
            dataset_row_count=len(dataset_records),
            num_intents=len(counts),
            created_at=job["created_at"],
        )

    @router.get("/training-jobs", response_model=PaginatedTrainingJobs)
    def list_training_jobs(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> PaginatedTrainingJobs:
        _, token = current
        items, total = admin_repo.list_training_jobs(token, page=page, page_size=page_size)
        return PaginatedTrainingJobs(
            items=[TrainingJobItem(**item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
        )

    @router.get("/training-jobs/{job_id}", response_model=TrainingJobItem)
    def get_training_job(
        job_id: uuid.UUID,
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> TrainingJobItem:
        profile, token = current
        job = admin_repo.get_training_job(token, str(job_id))
        if job is None:
            raise APIError(404, "TRAINING_JOB_NOT_FOUND", "Job pelatihan tidak ditemukan.")

        eval_report_id: str | None = None
        if job["status"] in ("queued", "running"):
            try:
                ml_status = ml.get_job_status(str(job_id))
            except MLServiceUnavailableError:
                ml_status = None
            if ml_status is not None:
                updates = {
                    "status": ml_status["status"],
                    "model_version": ml_status.get("model_version"),
                    "started_at": ml_status.get("started_at"),
                    "completed_at": ml_status.get("completed_at"),
                    "error_message": ml_status.get("error_message"),
                }
                updated = admin_repo.update_training_job(token, str(job_id), updates)
                if updated is not None:
                    job = updated
                if ml_status["status"] == "completed" and ml_status.get("evaluation"):
                    existing_eval = admin_repo.get_evaluation_by_training_job(token, str(job_id))
                    if existing_eval is None:
                        ev = ml_status["evaluation"]
                        created_eval = admin_repo.create_evaluation(
                            token,
                            training_job_id=str(job_id),
                            trigger_source="ui_retrain",
                            model_version=str(ml_status.get("model_version") or "unknown"),
                            dataset_version=(job.get("dataset_sha256") or "unknown")[:12],
                            oos_threshold=float(ev.get("oos_threshold", cfg.oos_threshold)),
                            accuracy=float(ev["accuracy"]),
                            macro_f1=float(ev["macro_f1"]),
                            weighted_f1=ev.get("weighted_f1"),
                            per_class_metrics=ev.get("per_class_metrics") or {},
                            confusion_matrix_summary=ev.get("confusion_matrix_summary") or {},
                            oos_metrics=ev.get("oos_metrics"),
                            evaluated_by=profile.id,
                        )
                        eval_report_id = created_eval["id"]
                    else:
                        eval_report_id = existing_eval["id"]
        else:
            existing_eval = admin_repo.get_evaluation_by_training_job(token, str(job_id))
            if existing_eval is not None:
                eval_report_id = existing_eval["id"]

        return TrainingJobItem(**job, evaluation_report_id=eval_report_id)

    # --- 2.4.5 Evaluation Reports (FR-ADM-05) ---
    @router.get("/evaluations", response_model=PaginatedEvaluations)
    def list_evaluations(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        trigger_source: Literal["ui_retrain", "ui_eval", "offline"] | None = Query(default=None),
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> PaginatedEvaluations:
        _, token = current
        items, total = admin_repo.list_evaluations(
            token, page=page, page_size=page_size, trigger_source=trigger_source
        )
        return PaginatedEvaluations(
            items=[EvaluationReportItem(**item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
        )

    @router.get("/evaluations/{report_id}", response_model=EvaluationReportItem)
    def get_evaluation(
        report_id: uuid.UUID,
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> EvaluationReportItem:
        _, token = current
        report = admin_repo.get_evaluation(token, str(report_id))
        if report is None:
            raise APIError(404, "EVALUATION_NOT_FOUND", "Laporan evaluasi tidak ditemukan.")
        return EvaluationReportItem(**report)

    @router.post("/evaluations/run", status_code=201, response_model=EvaluationReportItem)
    def run_evaluation(
        payload: EvaluationRunRequest,
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> EvaluationReportItem:
        profile, token = current
        active_rows = admin_repo.get_active_dataset_rows(token)
        if not active_rows:
            raise APIError(422, "EMPTY_DATASET", "Dataset aktif kosong; tidak dapat mengevaluasi.")
        dataset_records = [
            {"intent_code": r["intent_code"], "question": r["question"]} for r in active_rows
        ]
        dataset_version = _compute_dataset_sha256(dataset_records)[:12]

        try:
            ml_eval = ml.evaluate(
                dataset_records=dataset_records,
                oos_queries=[normalize_text(q) for q in payload.oos_queries if normalize_text(q)],
            )
        except MLConflictError as exc:
            raise APIError(
                409,
                "TRAINING_JOB_ALREADY_RUNNING",
                "Evaluasi tidak dapat dijalankan saat pelatihan model sedang aktif.",
            ) from exc
        except MLServiceUnavailableError as exc:
            raise APIError(
                503,
                "ML_SERVICE_UNAVAILABLE",
                "Layanan evaluasi ML sedang tidak tersedia.",
            ) from exc

        created = admin_repo.create_evaluation(
            token,
            training_job_id=None,
            trigger_source="ui_eval",
            model_version=str(ml_eval["model_version"]),
            dataset_version=dataset_version,
            oos_threshold=float(ml_eval.get("oos_threshold", cfg.oos_threshold)),
            accuracy=float(ml_eval["accuracy"]),
            macro_f1=float(ml_eval["macro_f1"]),
            weighted_f1=ml_eval.get("weighted_f1"),
            per_class_metrics=ml_eval.get("per_class_metrics") or {},
            confusion_matrix_summary=ml_eval.get("confusion_matrix_summary") or {},
            oos_metrics=ml_eval.get("oos_metrics"),
            evaluated_by=profile.id,
        )
        admin_repo.write_audit_log(
            token,
            admin_id=profile.id,
            action="evaluation.run",
            resource_type="evaluation_report",
            resource_id=created["id"],
            details={"model_version": created["model_version"]},
        )
        return EvaluationReportItem(**created)

    @router.post("/evaluations/import", status_code=201, response_model=EvaluationReportItem)
    def import_evaluation(
        payload: EvaluationImportRequest,
        current: tuple[UserProfile, str] = Depends(require_admin),
    ) -> EvaluationReportItem:
        profile, token = current
        created = admin_repo.create_evaluation(
            token,
            training_job_id=None,
            trigger_source="offline",
            model_version=payload.model_version.strip(),
            dataset_version=payload.dataset_version.strip(),
            oos_threshold=payload.oos_threshold,
            accuracy=payload.accuracy,
            macro_f1=payload.macro_f1,
            weighted_f1=payload.weighted_f1,
            per_class_metrics=payload.per_class_metrics,
            confusion_matrix_summary=payload.confusion_matrix_summary,
            oos_metrics=payload.oos_metrics,
            evaluated_by=profile.id,
        )
        admin_repo.write_audit_log(
            token,
            admin_id=profile.id,
            action="evaluation.import",
            resource_type="evaluation_report",
            resource_id=created["id"],
            details={"model_version": created["model_version"]},
        )
        return EvaluationReportItem(**created)

    return router
