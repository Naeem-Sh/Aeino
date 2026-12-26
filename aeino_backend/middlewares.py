"""Security middleware stack for Aeino.

Register via ``register_middlewares(app)`` in ``main.py``.

Middleware execution order (Starlette processes last-added first):
  CORSMiddleware → RateLimitMiddleware → BodySizeLimit
  → InputSanitizationMiddleware → ConcurrencyGuardMiddleware
  → AuditMiddleware → SecurityHeaders → route handler

Adapted from cc_fullstack/cc_backend/security/middlewares.py and
cc_fullstack/cc_backend/security/advanced_middlewares.py with Aeino-specific
adjustments (cookie names, CSP policy, limits).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from collections import defaultdict
from typing import ClassVar

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from settings import settings

logger = logging.getLogger(__name__)


# ─────────────────────────── Security Headers ────────────────────────────


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Inject OWASP-recommended HTTP security headers on every response."""

    async def dispatch(self, request: Request, call_next) -> Response:
        resp: Response = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        # geolocation=(self): the public host surface (ceremony page) uses the
        # browser geolocation API via the Neshan MapPicker. An empty allowlist
        # geolocation=() disables it for every origin including this one, which
        # is what produces "geolocation has been disabled in this document by
        # permission policy". (self) allows only same-origin top-level documents;
        # it grants nothing to embedded frames. Kept in step with the edge proxy
        # header (Docker_Compose/nginx/proxy-ssl.conf) so the two never intersect
        # to a stricter policy on /api responses.
        resp.headers["Permissions-Policy"] = "geolocation=(self), microphone=(), camera=()"
        if settings.environment != "dev":
            resp.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains; preload"
            )
            # CSP: tightened in prod; kept loose in dev so Vite HMR works.
            resp.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; "
                "font-src 'self'; "
                "connect-src 'self'; "
                "frame-ancestors 'none'; "
                "object-src 'none'; "
                "base-uri 'self';"
            )
        return resp


# ────────────────────────────── Body Size ────────────────────────────────


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject requests whose Content-Length exceeds the configured limit.

    A small set of paths legitimately upload binary files (e.g. the admin
    agreement-document .docx upload) and need a larger ceiling than the JSON
    default. ``upload_paths`` lifts those paths to ``upload_max_bytes`` — a
    coarse infrastructure cap checked here from the Content-Length header. The
    precise, operator-tunable business limit (``legal.max_upload_bytes``) is
    enforced in the handler against the actual file size; this ceiling only
    bounds memory before the request reaches the DB.
    """

    def __init__(
        self,
        app,
        max_bytes: int = 1_000_000,  # 1 MB default for JSON bodies
        upload_paths: set[str] | None = None,
        upload_max_bytes: int = 10_000_000,  # hard cap for file-upload paths (~10 MB)
    ):
        super().__init__(app)
        self.max_bytes = max_bytes
        self.upload_paths = upload_paths or set()
        self.upload_max_bytes = upload_max_bytes

    async def dispatch(self, request: Request, call_next) -> Response:
        limit = self.upload_max_bytes if request.url.path in self.upload_paths else self.max_bytes
        cl = request.headers.get("content-length")
        if cl and int(cl) > limit:
            return Response("Payload too large", status_code=413)
        return await call_next(request)


# ─────────────────────────────── Rate Limit ──────────────────────────────


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-IP sliding window rate limiter (in-memory).

    Suitable for MVP; replace with Redis-backed limiter under heavy load.
    """

    _EXCLUDE: ClassVar[set[str]] = {
        "/health",
        "/api/docs",
        "/api/openapi.json",
        "/api/redoc",
    }

    def __init__(self, app, max_requests: int = 100, window_seconds: int = 60):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, list[float]] = defaultdict(list)
        self._cleanup_counter = 0

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in self._EXCLUDE:
            return await call_next(request)

        ip = _client_ip(request)
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._buckets[ip] = [t for t in self._buckets[ip] if t > cutoff]

        if len(bucket) >= self.max_requests:
            logger.warning("rate_limit ip=%s count=%d", ip, len(bucket))
            return JSONResponse(
                {"detail": {"code": "error.rate_limited"}},
                status_code=429,
                headers={"Retry-After": str(self.window_seconds)},
            )

        bucket.append(now)
        self._cleanup_counter += 1
        if self._cleanup_counter >= 500:
            self._cleanup_counter = 0
            cutoff2 = now - self.window_seconds * 2
            stale = [k for k, v in self._buckets.items() if not v or v[-1] < cutoff2]
            for k in stale:
                del self._buckets[k]

        return await call_next(request)


# ──────────────────────────── Input Sanitization ─────────────────────────


_SQL_RE = re.compile(
    r"(\b(UNION|SELECT|INSERT|UPDATE|DELETE|DROP|ALTER|EXEC|EXECUTE)\b\s"
    r"|--+"
    r"|;\s*\b(SELECT|DROP|INSERT|DELETE|UPDATE)\b"
    r"|\b(OR|AND)\b\s+\d+\s*=\s*\d+)",
    re.IGNORECASE,
)

_XSS_RE = re.compile(
    r"(<\s*script|javascript\s*:|on(load|error|click|mouseover)\s*="
    r"|<\s*img[^>]+\bonerror\b|<\s*iframe|<\s*object|<\s*embed|<\s*svg[^>]+\bonload\b)",
    re.IGNORECASE,
)


class InputSanitizationMiddleware(BaseHTTPMiddleware):
    """Block SQL injection and XSS patterns in URL path and query string.

    Body is intentionally skipped — Pydantic validation handles it.
    """

    def __init__(self, app, exclude_paths: list[str] | None = None):
        super().__init__(app)
        self._exclude = set(exclude_paths or [])

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in self._exclude:
            return await call_next(request)

        target = request.url.path + "?" + str(request.url.query)
        if _SQL_RE.search(target) or _XSS_RE.search(target):
            logger.warning("suspicious_input ip=%s path=%s", _client_ip(request), request.url.path)
            return JSONResponse({"detail": {"code": "error.invalid_input"}}, status_code=400)

        return await call_next(request)


# ─────────────────────────── Concurrency Guard ───────────────────────────


class ConcurrencyGuardMiddleware(BaseHTTPMiddleware):
    """Deduplicate concurrent state-changing requests within a short window.

    Fingerprint: session-cookie-hash + method + path.
    Prevents double-gift-submission from rapid tapping on mobile.
    """

    def __init__(self, app, lock_seconds: float = 3.0):
        super().__init__(app)
        self.lock_seconds = lock_seconds
        self._active: dict[str, float] = {}
        self._lock = asyncio.Lock()
        self._counter = 0

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return await call_next(request)

        # Use whichever session cookie is present
        sid = (
            request.cookies.get("aeino_pub")
            or request.cookies.get("aeino_dash")
            or _client_ip(request)
        )
        fp = f"{hashlib.md5(sid.encode()).hexdigest()[:8]}:{request.method}:{request.url.path}"  # noqa: S324 — non-cryptographic fingerprint
        now = time.monotonic()

        async with self._lock:
            self._counter += 1
            if self._counter >= 100:
                self._counter = 0
                stale = [k for k, t in self._active.items() if now - t > self.lock_seconds * 2]
                for k in stale:
                    del self._active[k]

            last = self._active.get(fp)
            if last and (now - last) < self.lock_seconds:
                logger.info("duplicate_request fp=%s", fp)
                return JSONResponse(
                    {"detail": {"code": "error.duplicate_request"}}, status_code=429
                )
            self._active[fp] = now

        try:
            return await call_next(request)
        finally:
            async with self._lock:
                self._active.pop(fp, None)


# ─────────────────────────────── Audit ──────────────────────────────────


class AuditMiddleware(BaseHTTPMiddleware):
    """Log all 401 / 403 responses with IP and user-agent."""

    async def dispatch(self, request: Request, call_next) -> Response:
        resp: Response = await call_next(request)
        if resp.status_code in (401, 403):
            logger.warning(
                "access_denied ip=%s method=%s path=%s status=%d ua=%s",
                _client_ip(request),
                request.method,
                request.url.path,
                resp.status_code,
                request.headers.get("user-agent", "")[:120],
            )
        return resp


# ───────────────────── Admin Origin Check (defense-in-depth) ─────────────


class AdminOriginCheckMiddleware(BaseHTTPMiddleware):
    """Reject /api/admin/** requests whose ``Origin`` is not in the allowlist.

    Per Aeino CLAUDE.md § Admin Surface Security: admin endpoints must only
    accept requests from the dedicated admin host (``admin.aeino.ir`` in
    production). CSRF double-submit already protects against cross-site
    forgery, but a wrong-origin check is cheap belt-and-suspenders defense.

    Rules:
    * Path must start with ``/api/admin/`` — non-admin paths bypass.
    * If ``Origin`` header is present and not in the allowlist → 403.
    * Missing ``Origin`` is allowed (server-to-server, healthcheck, curl)
      since the CSRF check still gates state-changing requests behind a
      session-bound token. In ``dev`` everything is permissive.
    """

    _PREFIX = "/api/admin/"

    def __init__(self, app, allowed_origins: list[str], dev_mode: bool = False):
        super().__init__(app)
        self._allowed = {o.strip().rstrip("/") for o in allowed_origins if o.strip()}
        self._dev_mode = dev_mode

    async def dispatch(self, request: Request, call_next) -> Response:
        if not request.url.path.startswith(self._PREFIX):
            return await call_next(request)

        if self._dev_mode:
            return await call_next(request)

        origin = request.headers.get("origin")
        if origin is None:
            # No browser-supplied origin — let CSRF + auth handle it.
            return await call_next(request)

        if origin.rstrip("/") not in self._allowed:
            logger.warning(
                "admin_origin_rejected ip=%s origin=%s path=%s",
                _client_ip(request),
                origin,
                request.url.path,
            )
            return JSONResponse(
                {"detail": {"code": "error.admin_origin_not_allowed"}},
                status_code=403,
            )

        return await call_next(request)


# ────────────────────────────── IP Blocklist ─────────────────────────────


class IpBlocklistMiddleware(BaseHTTPMiddleware):
    """Reject requests from IPs in the ip_blocklist table.

    Checks Redis first (TTL=5 min) to avoid a DB round-trip on every request.
    Cache miss → DB check → cache the result. Cache key: ``ip_block:<ip>``.
    Only active (non-expired) blocks are enforced; expired rows are ignored.
    """

    _CACHE_TTL = 300  # 5 minutes
    _EXCLUDE: ClassVar[frozenset[str]] = frozenset(
        {"/health", "/api/ping", "/api/docs", "/api/openapi.json"}
    )

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in self._EXCLUDE:
            return await call_next(request)

        ip = _client_ip(request)
        if await self._is_blocked(ip):
            logger.warning("ip_blocked_request ip=%s path=%s", ip, request.url.path)
            return JSONResponse(
                {"detail": {"code": "security.ip.blocked"}},
                status_code=403,
            )
        return await call_next(request)

    async def _is_blocked(self, ip: str) -> bool:
        cache_key = f"ip_block:{ip}"
        try:
            from redis_cache import get_cache_redis

            cache = get_cache_redis()
            cached = await cache.get(cache_key)
            if cached is not None:
                return cached == "1"
        except Exception:
            pass  # Redis unavailable — fall through to DB check

        # DB check (late import avoids circular deps at module load time)
        try:
            from database import AsyncSessionLocal
            from operations.admin.ip_blocklist.crud import crud_is_ip_blocked

            async with AsyncSessionLocal() as db:
                blocked = await crud_is_ip_blocked(db, ip)

            try:
                from redis_cache import get_cache_redis

                cache = get_cache_redis()
                await cache.setex(cache_key, self._CACHE_TTL, "1" if blocked else "0")
            except Exception:
                pass
            return blocked
        except Exception:
            return False  # DB unavailable — fail open (don't block legitimate users)


# ────────────────────────────── Helpers ──────────────────────────────────


def _client_ip(request: Request) -> str:
    # Delegate to the single trusted-proxy-aware resolver. Parsing XFF inline here
    # let a blocked attacker forge the leftmost token to (a) evade their own block
    # and (b) poison the `ip_block:{ip}` cache key for arbitrary IPs.
    from net_utils import client_ip

    return client_ip(request)


# ─────────────────────────── Registration ────────────────────────────────


def register_middlewares(app: FastAPI) -> None:
    """Add the full middleware stack to the FastAPI app.

    Starlette processes last-added middleware first, so we add in reverse order
    of intended execution. CORS is always outermost (handles browser preflight
    before any other check runs).
    """
    # Late import to avoid cycle (middleware imports redis_cache which imports settings)
    from operations.admin.audit.middleware import ActivityLogMiddleware

    # Innermost — runs just before the route handler
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(ActivityLogMiddleware)  # ActivityLog is deepest meaningful layer
    app.add_middleware(AuditMiddleware)
    app.add_middleware(ConcurrencyGuardMiddleware, lock_seconds=3.0)
    app.add_middleware(InputSanitizationMiddleware)
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=1_000_000,
        # Admin agreement .docx upload needs headroom over the JSON default; the
        # precise limit (legal.max_upload_bytes, default 5 MB) is checked in the
        # handler. This ceiling is the hard infrastructure cap for that path.
        upload_paths={"/api/admin/agreement/upload"},
        upload_max_bytes=10_000_000,
    )
    app.add_middleware(
        RateLimitMiddleware,
        max_requests=settings.rate_limit_max_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )
    # IpBlocklistMiddleware: added after RateLimitMiddleware so it runs BEFORE it in the pipeline
    # (Starlette processes last-added first) — blocked IPs are rejected before consuming rate slots
    app.add_middleware(IpBlocklistMiddleware)
    app.add_middleware(
        AdminOriginCheckMiddleware,
        allowed_origins=settings.admin_allowed_origins.split(","),
        dev_mode=(settings.environment == "dev"),
    )
    # Outermost — first to see the request
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            *settings.allowed_origins.split(","),
            *settings.admin_allowed_origins.split(","),
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
