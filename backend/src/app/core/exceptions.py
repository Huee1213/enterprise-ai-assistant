"""Unified application exception hierarchy and FastAPI exception handlers."""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from app.core.logging import get_request_id

logger = structlog.get_logger(__name__)


class AppException(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        detail: str,
        headers: dict[str, str] | None = None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail
        self.headers = headers
        self.meta = meta


class UnauthorizedError(AppException):
    def __init__(
        self,
        detail: str = "未登录或会话已过期",
        code: str = "UNAUTHORIZED",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(401, code, detail, meta=meta)


class ForbiddenError(AppException):
    def __init__(self, detail: str = "没有权限执行此操作", code: str = "FORBIDDEN") -> None:
        super().__init__(403, code, detail)


class NotFoundError(AppException):
    def __init__(self, detail: str = "资源不存在", code: str = "NOT_FOUND") -> None:
        super().__init__(404, code, detail)


class ConflictError(AppException):
    def __init__(
        self,
        detail: str = "资源冲突",
        code: str = "CONFLICT",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(409, code, detail, meta=meta)


class BadRequestError(AppException):
    def __init__(
        self,
        detail: str = "请求参数无效",
        code: str = "BAD_REQUEST",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(400, code, detail, meta=meta)


class TooManyRequestsError(AppException):
    def __init__(
        self,
        detail: str = "请求过于频繁或配额已用尽",
        code: str = "QUOTA_EXCEEDED",
        headers: dict[str, str] | None = None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(429, code, detail, headers=headers, meta=meta)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppException)
    async def _app_exc_handler(_request: Request, exc: AppException) -> JSONResponse:
        content: dict[str, Any] = {
            "code": exc.code,
            "detail": exc.detail,
            "request_id": get_request_id(),
        }
        if exc.meta is not None:
            content["meta"] = exc.meta
        return JSONResponse(
            status_code=exc.status_code,
            content=content,
            headers=exc.headers,
        )

    @app.exception_handler(HTTPException)
    async def _http_exc_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "code": f"HTTP_{exc.status_code}",
                "detail": exc.detail if isinstance(exc.detail, str) else str(exc.detail),
                "request_id": get_request_id(),
            },
        )

    @app.exception_handler(Exception)
    async def _unhandled_exc_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_exception", error=str(exc))
        return JSONResponse(
            status_code=500,
            content={
                "code": "INTERNAL_ERROR",
                "detail": "服务器内部错误，请稍后重试",
                "request_id": get_request_id(),
            },
        )
