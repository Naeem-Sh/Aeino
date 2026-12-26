"""Activity-log middleware — captures every request and enqueues an audit row.

Order in stack (per Starlette processing):
  CORS → RateLimit → BodySize → InputSanitize → ConcurrencyGuard →
  ActivityLog → SecurityHeaders → handler

This middleware is the deepest *before* the handler, so it sees the final
status code regardless of the handler's outcome (including raised HTTPException
mapped by the exception handler).
"""

import json
import logging
import time
import uuid
from typing import Any

from fastapi import Request
from redis.asyncio import Redis
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from redis_cache import get_session_redis

from .sanitize import sanitize_value
from .writer import enqueue_audit

logger = logging.getLogger(__name__)

# Paths excluded entirely (avoid recursion + noise)
_EXCLUDE_PATHS = {
    "/health",
    "/api/docs",
    "/api/openapi.json",
    "/api/redoc",
    "/favicon.ico",
}

# Paths where we should NOT capture the request body even after sanitization
# (typically very large or binary uploads — currently none in Aeino).
_NO_BODY_PATHS: set[str] = set()


def _client_ip(request: Request) -> str:
    """Return real client IP via the single trusted-proxy-aware resolver.

    Prevents audit-log IP spoofing (G-07): net_utils.client_ip trusts only the
    unspoofable proxy anchor (X-Real-IP / rightmost appended hop), never the
    client-supplied leftmost X-Forwarded-For token.
    """
    from net_utils import client_ip

    return client_ip(request)


async def _resolve_actor(request: Request, redis: Redis) -> dict[str, Any]:
    """Best-effort identification of the actor from cookies.

    Lazy — no DB read; uses Redis session lookup only. Returns an empty dict
    if no session is found.
    """
    out: dict[str, Any] = {}
    aeino_adm = request.cookies.get("aeino_adm")
    aeino_dash = request.cookies.get("aeino_dash")
    aeino_pub = request.cookies.get("aeino_pub")

    try:
        if aeino_adm:
            raw = await redis.get(f"admin_session:{aeino_adm}")
            if raw:
                data = json.loads(raw)
                out["actor_user_id"] = int(data["user_id"])
                out["actor_type"] = "admin"
                out["actor_role"] = str(data.get("role", "admin"))
                if email := data.get("email"):
                    out["actor_email"] = str(email)
        elif aeino_dash or aeino_pub:
            # Host session ids are stored hashed — go through get_session (which
            # hashes the raw cookie), never a direct `session:{sid}` read.
            from operations.auth.session import get_session

            sid = aeino_dash or aeino_pub
            data = await get_session(redis, str(sid))
            if data:
                out["actor_user_id"] = int(str(data["user_id"]))
                out["actor_type"] = "host"
                out["actor_role"] = "host"
                if phone := data.get("phone"):
                    out["actor_phone"] = str(phone)
    except Exception:  # noqa: S110  # log1: ignore — best-effort session parse; silence is correct here
        pass
    return out


class ActivityLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        if path in _EXCLUDE_PATHS or path.endswith((".ico", ".png", ".jpg", ".svg")):
            return await call_next(request)

        start = time.perf_counter()
        request_id = uuid.uuid4().hex[:16]
        # Stash request_id on the request state for handlers to use
        request.state.request_id = request_id

        # Read body BEFORE the handler consumes it — only for JSON content
        body_json: Any = None
        method = request.method.upper()
        if method in ("POST", "PUT", "PATCH", "DELETE") and path not in _NO_BODY_PATHS:
            content_type = request.headers.get("content-type", "")
            if "application/json" in content_type:
                try:
                    raw = await request.body()
                    if raw and len(raw) < 64_000:
                        try:
                            body_json = json.loads(raw)
                        except json.JSONDecodeError:
                            body_json = None

                    # Repackage so downstream call_next can re-read the body
                    async def _receive(_raw: bytes = raw):
                        return {"type": "http.request", "body": _raw, "more_body": False}

                    request._receive = _receive
                except Exception:
                    body_json = None

        response: Response | None = None
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
        finally:
            duration_ms = int((time.perf_counter() - start) * 1000)
            # Resolve actor from cookies (best effort, no DB)
            try:
                redis: Redis = get_session_redis()
                actor = await _resolve_actor(request, redis)
            except Exception:
                actor = {}

            payload = {
                "actor_user_id": actor.get("actor_user_id"),
                "actor_type": actor.get("actor_type"),
                "actor_role": actor.get("actor_role"),
                "actor_email": actor.get("actor_email"),
                "actor_phone": actor.get("actor_phone"),
                "request_method": method,
                "request_path": path[:500],
                "query_string": (str(request.url.query) or None),
                "ip_address": _client_ip(request),
                "user_agent": (request.headers.get("user-agent") or "")[:500] or None,
                "request_id": request_id,
                "status_code": status_code,
                "duration_ms": duration_ms,
                "request_body": sanitize_value(body_json) if body_json is not None else None,
            }
            try:
                await enqueue_audit(payload)
            except Exception as err:
                logger.exception("audit_enqueue_failed: %s", err)

        # Attach request_id to the response for client-side debugging
        if response is not None:
            response.headers["X-Request-ID"] = request_id
            return response
        # Should not happen — call_next raises through, never returns None.
        from starlette.responses import PlainTextResponse

        return PlainTextResponse("internal error", status_code=500)
