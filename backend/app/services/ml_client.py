"""HTTP client for the Decoupled ML Microservice (`/internal/v1/*`)."""

from __future__ import annotations

from typing import Any, Protocol

import httpx


class MLServiceUnavailableError(RuntimeError):
    """Raised when the ML microservice is unreachable, times out, or has no model ready."""


class MLConflictError(RuntimeError):
    """Raised when the ML microservice rejects a request with 409 Conflict (GPU lock busy)."""


class MLClientProtocol(Protocol):
    def check_health(self) -> dict[str, Any]:
        ...

    def predict(self, text: str, top_k: int = 3) -> dict[str, Any]:
        ...

    def trigger_training(
        self,
        *,
        job_id: str,
        dataset_records: list[dict[str, str]],
        dataset_sha256: str,
        epochs: int,
        learning_rate: float,
        seed: int,
    ) -> dict[str, Any]:
        ...

    def get_job_status(self, job_id: str) -> dict[str, Any] | None:
        ...

    def evaluate(
        self,
        *,
        dataset_records: list[dict[str, str]],
        oos_queries: list[str],
    ) -> dict[str, Any]:
        ...


class HttpMLClient:
    """Synchronous `httpx` client communicating with `/internal/v1/*` over internal network."""

    def __init__(self, base_url: str, internal_api_key: str, timeout_seconds: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.internal_api_key = internal_api_key
        self.timeout = httpx.Timeout(timeout_seconds, connect=3.0)
        self.eval_timeout = httpx.Timeout(max(timeout_seconds, 120.0), connect=3.0)

    def _auth_headers(self) -> dict[str, str]:
        return {"X-Internal-API-Key": self.internal_api_key}

    def check_health(self) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.get(f"{self.base_url}/internal/v1/health")
            if resp.status_code != 200:
                raise MLServiceUnavailableError(f"ML health returned HTTP {resp.status_code}")
            return resp.json()
        except httpx.HTTPError as exc:
            raise MLServiceUnavailableError("ML microservice health check failed") from exc

    def predict(self, text: str, top_k: int = 3) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    f"{self.base_url}/internal/v1/predict",
                    json={"text": text, "top_k": top_k},
                    headers=self._auth_headers(),
                )
            if resp.status_code == 503:
                raise MLServiceUnavailableError("ML model is not ready")
            if resp.status_code != 200:
                raise MLServiceUnavailableError(f"ML predict returned HTTP {resp.status_code}")
            return resp.json()
        except httpx.HTTPError as exc:
            raise MLServiceUnavailableError("ML microservice prediction failed") from exc

    def trigger_training(
        self,
        *,
        job_id: str,
        dataset_records: list[dict[str, str]],
        dataset_sha256: str,
        epochs: int,
        learning_rate: float,
        seed: int,
    ) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    f"{self.base_url}/internal/v1/train",
                    json={
                        "job_id": job_id,
                        "dataset_records": dataset_records,
                        "dataset_sha256": dataset_sha256,
                        "epochs": epochs,
                        "learning_rate": learning_rate,
                        "seed": seed,
                    },
                    headers=self._auth_headers(),
                )
            if resp.status_code == 409:
                raise MLConflictError("TRAINING_JOB_ALREADY_RUNNING")
            if resp.status_code != 202:
                raise MLServiceUnavailableError(f"ML train returned HTTP {resp.status_code}")
            return resp.json()
        except httpx.HTTPError as exc:
            raise MLServiceUnavailableError("ML microservice training trigger failed") from exc

    def get_job_status(self, job_id: str) -> dict[str, Any] | None:
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.get(
                    f"{self.base_url}/internal/v1/jobs/{job_id}",
                    headers=self._auth_headers(),
                )
            if resp.status_code == 404:
                return None
            if resp.status_code != 200:
                raise MLServiceUnavailableError(f"ML job status returned HTTP {resp.status_code}")
            return resp.json()
        except httpx.HTTPError as exc:
            raise MLServiceUnavailableError("ML microservice job status check failed") from exc

    def evaluate(
        self,
        *,
        dataset_records: list[dict[str, str]],
        oos_queries: list[str],
    ) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=self.eval_timeout) as client:
                resp = client.post(
                    f"{self.base_url}/internal/v1/evaluate",
                    json={
                        "dataset_records": dataset_records,
                        "oos_queries": oos_queries,
                    },
                    headers=self._auth_headers(),
                )
            if resp.status_code == 409:
                raise MLConflictError("TRAINING_JOB_ALREADY_RUNNING")
            if resp.status_code == 503:
                raise MLServiceUnavailableError("ML model is not ready")
            if resp.status_code != 200:
                raise MLServiceUnavailableError(f"ML evaluate returned HTTP {resp.status_code}")
            return resp.json()
        except httpx.HTTPError as exc:
            raise MLServiceUnavailableError("ML microservice evaluation failed") from exc
