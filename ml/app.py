"""FastAPI application for the JuruIF Decoupled ML Microservice (`/internal/v1/*`)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
from pathlib import Path
import shutil
import threading
from typing import Any, Callable

from fastapi import Depends, FastAPI, Header, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ml.config import MLSettings
from ml.evaluator import evaluate_model
from ml.model_manager import ModelBackend, ModelManager, ModelNotReadyError
from ml.schemas import (
    EvaluateRequest,
    EvaluateResponse,
    EvaluationMetrics,
    HealthResponse,
    JobStatusResponse,
    PredictRequest,
    PredictResponse,
    TrainAcceptedResponse,
    TrainRequest,
)
from ml.security import generate_model_version, resolve_model_dir, verify_internal_api_key
from ml.trainer import train_indobert_model

TrainRunner = Callable[[TrainRequest, Path, str], tuple[ModelBackend, dict[str, Any]]]
logger = logging.getLogger(__name__)


class _APIError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def _error_response(status_code: int, code: str, message: str, details: Any = None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details}},
    )


def create_app(
    settings: MLSettings | None = None,
    model_manager: ModelManager | None = None,
    train_runner: TrainRunner | None = None,
) -> FastAPI:
    cfg = settings or MLSettings()
    manager = model_manager or ModelManager(
        storage_dir=cfg.model_storage_dir,
        base_model_name=cfg.base_model_name,
        oos_threshold=cfg.oos_threshold,
        max_seq_length=cfg.max_seq_length,
        max_backups=cfg.max_backups,
    )

    def _default_train_runner(
        req: TrainRequest, output_dir: Path, new_version: str
    ) -> tuple[ModelBackend, dict[str, Any]]:
        records = [
            {"intent_code": rec.intent_code, "question": rec.question}
            for rec in req.dataset_records
        ]
        return train_indobert_model(
            dataset_records=records,
            output_dir=output_dir,
            model_version=new_version,
            settings=cfg,
            epochs=req.epochs,
            learning_rate=req.learning_rate,
            seed=req.seed,
        )

    runner: TrainRunner = train_runner or _default_train_runner

    gpu_lock = threading.Lock()
    jobs_lock = threading.Lock()
    training_active = threading.Event()
    jobs: dict[str, dict[str, Any]] = {}

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if model_manager is None:
            try:
                manager.load_active_from_disk()
            except Exception as exc:
                logger.warning("Failed to load active ML checkpoint on startup: %s", exc)
        yield

    app = FastAPI(title="JuruIF Decoupled ML Microservice", version="1.0.0", lifespan=lifespan)

    @app.exception_handler(_APIError)
    async def handle_api_error(_request: Request, exc: _APIError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _error_response(exc.status_code, f"HTTP_{exc.status_code}", str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            422,
            "VALIDATION_ERROR",
            "Payload permintaan tidak valid.",
            jsonable_encoder(exc.errors()),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error in ML microservice: %s", exc)
        return _error_response(500, "INTERNAL_SERVER_ERROR", "Terjadi kesalahan internal layanan ML.")

    def require_internal_key(
        x_internal_api_key: str | None = Header(default=None, alias="X-Internal-API-Key"),
    ) -> None:
        if not verify_internal_api_key(x_internal_api_key, cfg.internal_ml_api_key):
            raise _APIError(401, "UNAUTHORIZED", "Kunci API internal tidak valid.")

    @app.get("/internal/v1/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        info = manager.get_health_info(is_training=training_active.is_set())
        return HealthResponse(**info)

    @app.post(
        "/internal/v1/predict",
        response_model=PredictResponse,
        dependencies=[Depends(require_internal_key)],
    )
    def predict(payload: PredictRequest) -> PredictResponse:
        try:
            result = manager.predict(payload.text, top_k=payload.top_k)
        except ModelNotReadyError as exc:
            raise _APIError(503, "MODEL_NOT_READY", str(exc)) from exc
        except ValueError as exc:
            raise _APIError(422, "VALIDATION_ERROR", str(exc)) from exc
        return PredictResponse(**result)

    @app.post(
        "/internal/v1/train",
        status_code=202,
        response_model=TrainAcceptedResponse,
        dependencies=[Depends(require_internal_key)],
    )
    def start_training(payload: TrainRequest) -> TrainAcceptedResponse:
        if not gpu_lock.acquire(blocking=False):
            raise _APIError(
                409,
                "TRAINING_JOB_ALREADY_RUNNING",
                "Proses retraining model lain sedang berjalan.",
            )

        training_active.set()
        with jobs_lock:
            jobs[payload.job_id] = {
                "job_id": payload.job_id,
                "status": "queued",
                "model_version": None,
                "started_at": None,
                "completed_at": None,
                "error_message": None,
                "evaluation": None,
            }

        def _worker() -> None:
            new_version = generate_model_version()
            output_dir: Path | None = None
            try:
                with jobs_lock:
                    jobs[payload.job_id]["status"] = "running"
                    jobs[payload.job_id]["started_at"] = datetime.now(timezone.utc)

                output_dir = resolve_model_dir(cfg.model_storage_dir, new_version)
                new_model, evaluation = runner(payload, output_dir, new_version)
                manager.activate_model(new_model, new_version)

                with jobs_lock:
                    jobs[payload.job_id]["status"] = "completed"
                    jobs[payload.job_id]["model_version"] = new_version
                    jobs[payload.job_id]["completed_at"] = datetime.now(timezone.utc)
                    jobs[payload.job_id]["evaluation"] = EvaluationMetrics(**evaluation)
            except Exception as exc:
                if output_dir is not None and output_dir.exists():
                    shutil.rmtree(output_dir, ignore_errors=True)
                with jobs_lock:
                    jobs[payload.job_id]["status"] = "failed"
                    jobs[payload.job_id]["completed_at"] = datetime.now(timezone.utc)
                    jobs[payload.job_id]["error_message"] = str(exc)
            finally:
                training_active.clear()
                gpu_lock.release()

        thread = threading.Thread(target=_worker, name=f"train-{payload.job_id}", daemon=True)
        thread.start()
        return TrainAcceptedResponse(job_id=payload.job_id, status="queued")

    @app.get(
        "/internal/v1/jobs/{job_id}",
        response_model=JobStatusResponse,
        dependencies=[Depends(require_internal_key)],
    )
    def get_job_status(job_id: str) -> JobStatusResponse:
        with jobs_lock:
            record = jobs.get(job_id)
            if record is None:
                raise _APIError(404, "JOB_NOT_FOUND", "Pekerjaan retraining tidak ditemukan.")
            return JobStatusResponse(**record)

    @app.post(
        "/internal/v1/evaluate",
        response_model=EvaluateResponse,
        dependencies=[Depends(require_internal_key)],
    )
    def run_evaluation(payload: EvaluateRequest) -> EvaluateResponse:
        if not gpu_lock.acquire(blocking=False):
            raise _APIError(
                409,
                "TRAINING_JOB_ALREADY_RUNNING",
                "Tidak dapat menjalankan evaluasi saat retraining sedang menggunakan GPU.",
            )
        try:
            active_model = manager.get_active_model()
            records = [
                {"intent_code": rec.intent_code, "question": rec.question}
                for rec in payload.dataset_records
            ]
            metrics = evaluate_model(
                model=active_model,
                records=records,
                oos_threshold=cfg.oos_threshold,
                oos_queries=payload.oos_queries,
            )
            return EvaluateResponse(model_version=active_model.model_version, **metrics)
        except ModelNotReadyError as exc:
            raise _APIError(503, "MODEL_NOT_READY", str(exc)) from exc
        except ValueError as exc:
            raise _APIError(422, "VALIDATION_ERROR", str(exc)) from exc
        finally:
            gpu_lock.release()

    return app


app = create_app()
