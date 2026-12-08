"""FastAPI application for the JuruIF Core Backend (`/api/v1/*`, JURU-011)."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import uuid

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.app.config import BackendSettings
from backend.app.db import PostgresDatabase
from backend.app.errors import APIError, error_response
from backend.app.schemas.auth import AuthResponse, LoginRequest, RegisterRequest, UserProfile
from backend.app.schemas.chat import (
    ChatMessageItem,
    ChatRequest,
    ChatResponse,
    ChatSessionDetail,
    ChatSessionSummary,
    PaginatedChatSessions,
)
from backend.app.schemas.common import HealthResponse
from backend.app.security import (
    SlidingWindowRateLimiter,
    nim_to_synthetic_email,
    validate_nim,
    verify_jwt_token,
)
from backend.app.routers.admin import build_admin_router
from backend.app.services.admin_repo import AdminRepositoryProtocol, PostgresAdminRepository
from backend.app.services.chat_repo import ChatRepositoryProtocol, PostgresChatRepository
from backend.app.services.ml_client import (
    HttpMLClient,
    MLClientProtocol,
    MLServiceUnavailableError,
)
from backend.app.services.pg_auth import AuthServiceProtocol, PostgresAuthService
from ml.preprocessing import normalize_text

logger = logging.getLogger(__name__)

# Authoritative Out-of-Scope Fallback Copy (FR-ML-04, docs/API_SPECIFICATION.md Section 1)
OUT_OF_SCOPE_FALLBACK_COPY = (
    "Maaf, pertanyaan Anda berada di luar cakupan informasi akademik dan administrasi "
    "Jurusan Teknik Informatika UIN Sunan Gunung Djati Bandung. Untuk informasi lebih lanjut, "
    "silakan hubungi bagian administrasi Program Studi Teknik Informatika secara langsung "
    "melalui layanan akademik resmi."
)


def _extract_bearer_token(authorization: str | None) -> str | None:
    if authorization is None:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise APIError(401, "UNAUTHORIZED", "Format header Authorization tidak valid.")
    return parts[1].strip()


def _client_ip(request: Request) -> str:
    return request.client.host if request.client and request.client.host else "unknown"


def create_app(
    settings: BackendSettings | None = None,
    ml_client: MLClientProtocol | None = None,
    auth_service: AuthServiceProtocol | None = None,
    chat_repo: ChatRepositoryProtocol | None = None,
    admin_repo: AdminRepositoryProtocol | None = None,
) -> FastAPI:
    cfg = settings or BackendSettings()
    ml: MLClientProtocol = ml_client or HttpMLClient(
        base_url=cfg.ml_service_url,
        internal_api_key=cfg.internal_ml_api_key,
        timeout_seconds=cfg.ml_timeout_seconds,
    )
    pg_db: PostgresDatabase | None = None
    if auth_service is None or chat_repo is None or admin_repo is None:
        pg_db = PostgresDatabase(database_url=cfg.database_url)

    auth: AuthServiceProtocol = auth_service or PostgresAuthService(
        db=pg_db,  # type: ignore[arg-type]
        jwt_secret=cfg.jwt_secret,
        jwt_expires_seconds=cfg.jwt_expires_seconds,
    )
    repo: ChatRepositoryProtocol = chat_repo or PostgresChatRepository(
        db=pg_db,  # type: ignore[arg-type]
    )
    a_repo: AdminRepositoryProtocol = admin_repo or PostgresAdminRepository(
        db=pg_db,  # type: ignore[arg-type]
    )

    guest_limiter = SlidingWindowRateLimiter(max_requests=cfg.guest_rate_limit_per_min)
    auth_limiter = SlidingWindowRateLimiter(max_requests=cfg.auth_rate_limit_per_min)

    app = FastAPI(title="JuruIF Core Backend API", version="1.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(APIError)
    async def handle_api_error(_request: Request, exc: APIError) -> JSONResponse:
        return error_response(exc.status_code, exc.code, exc.message, exc.details, exc.headers)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return error_response(exc.status_code, f"HTTP_{exc.status_code}", str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return error_response(
            422,
            "VALIDATION_ERROR",
            "Data permintaan tidak valid.",
            jsonable_encoder(exc.errors()),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error in Core Backend: %s", exc)
        return error_response(500, "INTERNAL_SERVER_ERROR", "Terjadi kesalahan pada server.")

    def _authenticate_token(token: str) -> tuple[UserProfile, str]:
        claims = verify_jwt_token(token, cfg.jwt_secret)
        profile_data = auth.get_profile(claims["sub"], token)
        if profile_data is None:
            raise APIError(401, "UNAUTHORIZED", "Sesi autentikasi tidak valid atau telah keluar.")
        return UserProfile(**profile_data), token

    def require_auth(
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> tuple[UserProfile, str]:
        token = _extract_bearer_token(authorization)
        if token is None:
            raise APIError(401, "UNAUTHORIZED", "Autentikasi diperlukan.")
        return _authenticate_token(token)

    def require_student(
        current: tuple[UserProfile, str] = Depends(require_auth),
    ) -> tuple[UserProfile, str]:
        profile, token = current
        if profile.role != "student":
            raise APIError(
                403,
                "FORBIDDEN",
                "Hanya akun mahasiswa yang dapat mengakses riwayat percakapan ini.",
            )
        return profile, token

    def require_admin(
        current: tuple[UserProfile, str] = Depends(require_auth),
    ) -> tuple[UserProfile, str]:
        profile, token = current
        if profile.role != "admin":
            raise APIError(
                403,
                "FORBIDDEN",
                "Anda tidak memiliki izin untuk mengakses sumber daya ini.",
            )
        return profile, token

    def optional_auth(
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> tuple[UserProfile, str] | None:
        token = _extract_bearer_token(authorization)
        if token is None:
            return None
        return _authenticate_token(token)

    # --- 2.1 Health ---
    @app.get("/api/v1/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        try:
            ml_health = ml.check_health()
        except MLServiceUnavailableError as exc:
            raise APIError(
                503,
                "ML_SERVICE_UNAVAILABLE",
                "Layanan inferensi ML sedang tidak tersedia.",
            ) from exc
        return HealthResponse(
            status="ok",
            ml_service="ok",
            active_model_version=ml_health.get("active_model_version"),
        )

    # --- 2.2 Authentication ---
    @app.post("/api/v1/auth/register", status_code=201, response_model=AuthResponse)
    def register(payload: RegisterRequest, request: Request) -> AuthResponse:
        auth_limiter.check(_client_ip(request))
        nim = validate_nim(payload.nim, cfg.nim_regex)
        synthetic_email = nim_to_synthetic_email(nim, cfg.nim_email_domain)
        full_name = payload.full_name.strip() if payload.full_name else None
        result = auth.register_student(
            nim=nim,
            synthetic_email=synthetic_email,
            password=payload.password,
            full_name=full_name,
        )
        return AuthResponse(**result)

    @app.post("/api/v1/auth/login", response_model=AuthResponse)
    def login(payload: LoginRequest, request: Request) -> AuthResponse:
        auth_limiter.check(_client_ip(request))
        identifier = payload.identifier.strip()
        if "@" in identifier:
            email = identifier.lower()
        else:
            nim = validate_nim(identifier, cfg.nim_regex)
            email = nim_to_synthetic_email(nim, cfg.nim_email_domain)
        result = auth.login_with_email(email=email, password=payload.password)
        return AuthResponse(**result)

    @app.get("/api/v1/auth/me", response_model=UserProfile)
    def me(current: tuple[UserProfile, str] = Depends(require_auth)) -> UserProfile:
        profile, _ = current
        return profile

    @app.post("/api/v1/auth/logout", status_code=204)
    def logout(current: tuple[UserProfile, str] = Depends(require_auth)) -> Response:
        _, token = current
        auth.logout(token)
        return Response(status_code=204)

    # --- 2.3 Student Chat & History ---
    @app.post("/api/v1/chat", response_model=ChatResponse)
    def send_chat(
        payload: ChatRequest,
        request: Request,
        current: tuple[UserProfile, str] | None = Depends(optional_auth),
    ) -> ChatResponse:
        is_guest = current is None
        if is_guest:
            guest_limiter.check(_client_ip(request))

        cleaned_message = normalize_text(payload.message)
        if not cleaned_message:
            raise APIError(422, "VALIDATION_ERROR", "Pesan tidak boleh kosong.")

        # Validate existing session ownership before calling ML when authenticated student
        existing_session_id: str | None = None
        if current is not None and current[0].role == "student" and payload.session_id is not None:
            profile, token = current
            existing = repo.get_session(profile.id, token, str(payload.session_id))
            if existing is None:
                raise APIError(404, "SESSION_NOT_FOUND", "Sesi percakapan tidak ditemukan.")
            existing_session_id = existing["id"]

        try:
            pred = ml.predict(cleaned_message, top_k=5)
        except MLServiceUnavailableError as exc:
            raise APIError(
                503,
                "ML_SERVICE_UNAVAILABLE",
                "Layanan chatbot sedang tidak tersedia. Silakan coba lagi nanti.",
            ) from exc

        predicted_code = str(pred["predicted_intent_code"])
        confidence = float(pred["confidence"])
        threshold = float(pred.get("threshold", cfg.oos_threshold))
        model_version = str(pred["model_version"])
        is_in_scope = bool(pred["is_in_scope"]) and confidence >= cfg.oos_threshold

        # Build dynamic follow-up recommendations from top 2nd-5th ranked intents
        top_k_candidates = pred.get("top_k") or []
        followup_codes: list[str] = []
        for candidate in top_k_candidates[1:5]:
            code = str(candidate.get("intent_code", "")).strip()
            if code and code != predicted_code and code not in followup_codes:
                followup_codes.append(code)

        question_map = (
            repo.get_representative_questions(followup_codes) if followup_codes else {}
        )
        recommended_questions: list[str] = []
        seen_questions: set[str] = {cleaned_message.lower()}
        for code in followup_codes:
            q_text = (question_map.get(code) or "").strip()
            if q_text and q_text.lower() not in seen_questions:
                seen_questions.add(q_text.lower())
                recommended_questions.append(q_text)

        if is_in_scope:
            canonical = repo.get_canonical_answer(predicted_code)
            if canonical is not None:
                answer = canonical
            else:
                is_in_scope = False
                answer = OUT_OF_SCOPE_FALLBACK_COPY
        else:
            answer = OUT_OF_SCOPE_FALLBACK_COPY

        now = datetime.now(timezone.utc)

        # Guest chat (or non-student account): zero DB persistence
        if current is None or current[0].role != "student":
            return ChatResponse(
                session_id=None,
                user_message_id=None,
                assistant_message_id=None,
                answer=answer,
                predicted_intent_code=predicted_code,
                confidence=confidence,
                threshold=threshold,
                is_in_scope=is_in_scope,
                model_version=model_version,
                created_at=now,
                recommended_questions=recommended_questions,
            )

        profile, token = current
        if existing_session_id is None:
            title = cleaned_message[:80]
            created_session = repo.create_session(profile.id, token, title=title)
            session_id = created_session["id"]
        else:
            session_id = existing_session_id

        user_msg = repo.add_message(
            user_id=profile.id,
            access_token=token,
            session_id=session_id,
            sender="user",
            content=cleaned_message,
        )
        assistant_msg = repo.add_message(
            user_id=profile.id,
            access_token=token,
            session_id=session_id,
            sender="assistant",
            content=answer,
            predicted_intent_code=predicted_code,
            confidence=confidence,
            is_in_scope=is_in_scope,
            model_version=model_version,
        )

        return ChatResponse(
            session_id=session_id,
            user_message_id=user_msg["id"],
            assistant_message_id=assistant_msg["id"],
            answer=answer,
            predicted_intent_code=predicted_code,
            confidence=confidence,
            threshold=threshold,
            is_in_scope=is_in_scope,
            model_version=model_version,
            created_at=assistant_msg["created_at"],
            recommended_questions=recommended_questions,
        )

    @app.get("/api/v1/chat/sessions", response_model=PaginatedChatSessions)
    def list_chat_sessions(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        current: tuple[UserProfile, str] = Depends(require_student),
    ) -> PaginatedChatSessions:
        profile, token = current
        items, total = repo.list_sessions(profile.id, token, page=page, page_size=page_size)
        return PaginatedChatSessions(
            items=[ChatSessionSummary(**item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
        )

    @app.get("/api/v1/chat/sessions/{session_id}", response_model=ChatSessionDetail)
    def get_chat_session(
        session_id: uuid.UUID,
        current: tuple[UserProfile, str] = Depends(require_student),
    ) -> ChatSessionDetail:
        profile, token = current
        session = repo.get_session(profile.id, token, str(session_id))
        if session is None:
            raise APIError(404, "SESSION_NOT_FOUND", "Sesi percakapan tidak ditemukan.")
        messages = repo.get_session_messages(profile.id, token, str(session_id))
        return ChatSessionDetail(
            id=session["id"],
            title=session["title"],
            created_at=session["created_at"],
            updated_at=session["updated_at"],
            messages=[ChatMessageItem(**m) for m in messages],
        )

    @app.delete("/api/v1/chat/sessions/{session_id}", status_code=204)
    def delete_chat_session(
        session_id: uuid.UUID,
        current: tuple[UserProfile, str] = Depends(require_student),
    ) -> Response:
        profile, token = current
        deleted = repo.delete_session(profile.id, token, str(session_id))
        if not deleted:
            raise APIError(404, "SESSION_NOT_FOUND", "Sesi percakapan tidak ditemukan.")
        return Response(status_code=204)

    @app.delete("/api/v1/chat/messages/{message_id}", status_code=204)
    def delete_chat_message(
        message_id: uuid.UUID,
        current: tuple[UserProfile, str] = Depends(require_student),
    ) -> Response:
        profile, token = current
        deleted = repo.delete_message(profile.id, token, str(message_id))
        if not deleted:
            raise APIError(404, "MESSAGE_NOT_FOUND", "Pesan tidak ditemukan.")
        return Response(status_code=204)

    # --- 2.4 Admin APIs (/api/v1/admin/*, JURU-012) ---
    app.include_router(
        build_admin_router(
            cfg=cfg,
            require_admin=require_admin,
            ml=ml,
            chat_repo=repo,
            admin_repo=a_repo,
            oos_fallback_copy=OUT_OF_SCOPE_FALLBACK_COPY,
        )
    )

    return app


app = create_app()
