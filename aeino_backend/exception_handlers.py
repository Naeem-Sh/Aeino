"""Global FastAPI exception handlers.

Goal: NO raw exception text ever reaches the client. Every unhandled exception
is logged with a stack trace server-side and returned as a sanitized structured
response matching the frontend's ``mapBackendError(err, t)`` shape.

Hierarchy (most specific first):
  1. HTTPException (incl. app_error()) — pass through unchanged.
  2. RequestValidationError — Pydantic body/query validation → 422.
  3. IntegrityError — DB constraint violation → 409.
  4. SQLAlchemyError — any other DB error → 500.
  5. ValueError — service-layer invariant → 400.
  6. Exception — last-resort safety net → 500.

Anything domain-specific should still raise ``app_error(status, ErrorCode.XYZ)``;
these handlers only catch what slipped through.
"""

from __future__ import annotations

import json
import logging
import uuid

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from errors import ErrorCode

logger = logging.getLogger(__name__)


def _error_response(
    status_code: int,
    code: str,
    *,
    request_id: str | None = None,
) -> JSONResponse:
    detail: dict[str, object] = {"code": code}
    if request_id:
        detail["request_id"] = request_id
    return JSONResponse(status_code=status_code, content={"detail": detail})


def _new_request_id() -> str:
    return uuid.uuid4().hex[:12]


async def _http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    logger.info(
        "HTTPException %s on %s %s — detail=%s",
        exc.status_code,
        request.method,
        request.url.path,
        exc.detail,
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=getattr(exc, "headers", None),
    )


async def _validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    logger.info(
        "Validation error on %s %s — errors=%s",
        request.method,
        request.url.path,
        exc.errors(),
    )
    # Pydantic v2 errors may include Url objects that aren't JSON-serializable by
    # the default encoder.  Route through json.dumps with str() fallback so that
    # non-primitive values (Url, PydanticCustomError, …) become plain strings.
    errors = json.loads(json.dumps(exc.errors(), default=str))
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": errors},
    )


async def _integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    request_id = _new_request_id()
    logger.exception(
        "[req_id=%s] IntegrityError on %s %s", request_id, request.method, request.url.path
    )
    return _error_response(
        status.HTTP_409_CONFLICT, ErrorCode.DB_INTEGRITY_ERROR, request_id=request_id
    )


async def _sqlalchemy_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    request_id = _new_request_id()
    logger.exception(
        "[req_id=%s] SQLAlchemyError on %s %s", request_id, request.method, request.url.path
    )
    return _error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR, ErrorCode.DB_ERROR, request_id=request_id
    )


async def _value_error_handler(request: Request, exc: ValueError) -> JSONResponse:
    request_id = _new_request_id()
    logger.warning(
        "[req_id=%s] ValueError on %s %s — %s", request_id, request.method, request.url.path, exc
    )
    return _error_response(status.HTTP_400_BAD_REQUEST, ErrorCode.VALIDATION, request_id=request_id)


async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = _new_request_id()
    logger.exception(
        "[req_id=%s] Unhandled %s on %s %s",
        request_id,
        type(exc).__name__,
        request.method,
        request.url.path,
    )
    return _error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR, ErrorCode.INTERNAL, request_id=request_id
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Wire all handlers onto the FastAPI app. Call once from ``main.py``."""
    app.add_exception_handler(HTTPException, _http_exception_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    app.add_exception_handler(IntegrityError, _integrity_error_handler)
    app.add_exception_handler(SQLAlchemyError, _sqlalchemy_error_handler)
    app.add_exception_handler(ValueError, _value_error_handler)
    app.add_exception_handler(Exception, _unhandled_exception_handler)
