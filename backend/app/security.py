"""Security primitives: scrypt password hashing, HS256 JWT issue/verify, NIM mapping, rate limiting."""

from __future__ import annotations

import base64
from collections import deque
import hashlib
import hmac
import json
import math
import os
import re
import threading
import time
from typing import Any
import uuid

from backend.app.errors import APIError

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def hash_password(password: str) -> str:
    """Hash a plaintext password using memory-hard stdlib `hashlib.scrypt`."""
    salt = os.urandom(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return (
        f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}$"
        f"{base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(derived).decode('ascii')}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored `scrypt` hash in constant time."""
    try:
        scheme, n_s, r_s, p_s, salt_b64, dk_b64 = stored_hash.split("$", 5)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(dk_b64.encode("ascii"))
        candidate = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(candidate, expected)
    except Exception:
        return False


def validate_nim(nim: str, nim_regex: str) -> str:
    """Validate student NIM against configured `NIM_REGEX`."""
    cleaned = nim.strip()
    if not cleaned or not re.fullmatch(nim_regex, cleaned):
        raise APIError(
            422,
            "VALIDATION_ERROR",
            "Format NIM tidak valid.",
            details={"field": "nim"},
        )
    return cleaned


def nim_to_synthetic_email(nim: str, email_domain: str) -> str:
    """Deterministically map a validated NIM to `<nim>@<NIM_EMAIL_DOMAIN>`."""
    return f"{nim}@{email_domain.strip().lower()}"


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_jwt_token(
    *,
    user_id: str,
    role: str,
    jwt_secret: str,
    expires_seconds: int = 86400,
    token_type: str = "access",
) -> str:
    """Issue a signed HS256 JWT with `sub`, `role`, `aud`, `iat`, `exp`, and `jti`."""
    if not jwt_secret:
        raise APIError(500, "AUTH_CONFIG_ERROR", "JWT_SECRET belum dikonfigurasi.")
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "role": role,
        "aud": "authenticated",
        "type": token_type,
        "iat": now,
        "exp": now + expires_seconds,
        "jti": str(uuid.uuid4()),
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def _decode_jwt_segments(token: str) -> tuple[dict[str, Any], dict[str, Any], str, str, bytes]:
    if not token:
        raise APIError(401, "UNAUTHORIZED", "Token autentikasi tidak valid atau kedaluwarsa.")

    parts = token.split(".")
    if len(parts) != 3:
        raise APIError(401, "UNAUTHORIZED", "Token autentikasi tidak valid atau kedaluwarsa.")

    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        provided_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise APIError(
            401, "UNAUTHORIZED", "Token autentikasi tidak valid atau kedaluwarsa."
        ) from exc

    if not isinstance(header, dict) or not isinstance(payload, dict) or not provided_sig:
        raise APIError(401, "UNAUTHORIZED", "Token autentikasi tidak valid atau kedaluwarsa.")

    return header, payload, header_b64, payload_b64, provided_sig


def _validate_standard_claims(payload: dict[str, Any]) -> dict[str, Any]:
    now = time.time()
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or exp <= now:
        raise APIError(401, "UNAUTHORIZED", "Sesi autentikasi Anda telah berakhir.")

    nbf = payload.get("nbf")
    if isinstance(nbf, (int, float)) and nbf > now:
        raise APIError(401, "UNAUTHORIZED", "Token autentikasi belum berlaku.")

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise APIError(401, "UNAUTHORIZED", "Token autentikasi tidak valid.")

    aud = payload.get("aud")
    if aud != "authenticated" and not (isinstance(aud, list) and "authenticated" in aud):
        raise APIError(401, "UNAUTHORIZED", "Token autentikasi tidak valid.")

    return payload


def verify_jwt_token(token: str, jwt_secret: str) -> dict[str, Any]:
    """Verify HS256 JWT signature, `exp`, `nbf`, `sub`, and `aud` claims."""
    if not token or not jwt_secret:
        raise APIError(401, "UNAUTHORIZED", "Token autentikasi tidak valid atau kedaluwarsa.")

    header, payload, header_b64, payload_b64, provided_sig = _decode_jwt_segments(token)

    if header.get("alg") != "HS256":
        raise APIError(401, "UNAUTHORIZED", "Token autentikasi tidak valid atau kedaluwarsa.")

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise APIError(401, "UNAUTHORIZED", "Token autentikasi tidak valid atau kedaluwarsa.")

    return _validate_standard_claims(payload)


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window IP rate limiter (docs/SECURITY_DESIGN.md Section 6)."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, math.ceil(bucket[0] + self.window_seconds - now))
                raise APIError(
                    429,
                    "RATE_LIMIT_EXCEEDED",
                    "Terlalu banyak permintaan. Silakan coba lagi beberapa saat lagi.",
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)
