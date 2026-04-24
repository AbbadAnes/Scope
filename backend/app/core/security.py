from __future__ import annotations

import secrets
from dataclasses import dataclass

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

ADMIN_PREFIX = "/api/admin/"
INTERNAL_PREFIX = "/api/internal/"


@dataclass(frozen=True)
class ApiTokenConfig:
    admin_token: str | None
    internal_token: str | None


def _extract_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    value = authorization.strip()
    if not value:
        return None
    lower = value.lower()
    if not lower.startswith("bearer "):
        return None
    token = value[7:].strip()
    if not token:
        return None
    return token


def _expected_token(path: str, config: ApiTokenConfig) -> tuple[str | None, str]:
    if path.startswith(ADMIN_PREFIX):
        return config.admin_token, "admin"
    if path.startswith(INTERNAL_PREFIX):
        return config.internal_token, "internal"
    return None, "public"


def _request_token(scope: str, request: Request) -> str | None:
    if scope == "admin":
        token = request.headers.get("x-admin-token")
        if token:
            return token.strip()
    if scope == "internal":
        token = request.headers.get("x-internal-token")
        if token:
            return token.strip()
    return _extract_bearer_token(request.headers.get("authorization"))


class ApiTokenMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, *, config: ApiTokenConfig) -> None:
        super().__init__(app)
        self._config = config

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.method.upper() == "OPTIONS":
            return await call_next(request)

        expected_token, scope = _expected_token(request.url.path, self._config)
        if scope == "public":
            return await call_next(request)

        if not expected_token:
            return JSONResponse(
                status_code=503,
                content={"detail": f"{scope}_token_not_configured"},
            )

        provided_token = _request_token(scope, request)
        if not provided_token or not secrets.compare_digest(provided_token, expected_token):
            return JSONResponse(status_code=401, content={"detail": "unauthorized"})

        return await call_next(request)
