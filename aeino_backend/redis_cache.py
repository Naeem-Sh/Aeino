"""Redis helpers: session pool (DB 0), cache pool (DB 1), and cache utilities.

Session pool (DB 0): used by auth module for session storage.
Cache pool (DB 1): used by GET endpoints for read-heavy caching.

Cache failures degrade gracefully — a Redis outage becomes a cache miss,
not a 500. The first failure is logged loudly so devs notice; subsequent
failures are silenced to avoid log spam.

Adapted from cc_fullstack/cc_backend/redis_cache.py with Aeino-specific
pool names and session/cache separation.
"""

import json
import logging
from collections.abc import Awaitable, Callable
from functools import wraps
from typing import TypeVar

import redis.asyncio as aioredis

from settings import settings

logger = logging.getLogger(__name__)

_redis_failure_logged = False


def _log_redis_failure(op: str, err: Exception) -> None:
    global _redis_failure_logged
    if not _redis_failure_logged:
        logger.warning(
            "Redis cache unavailable (%s failed: %s). All cache_get calls will "
            "miss — every cached endpoint will hit the DB. Subsequent failures silenced.",
            op,
            err,
        )
        _redis_failure_logged = True


# ─────────────────── Connection pools (lazy singletons) ──────────────────

_session_pool: aioredis.Redis | None = None
_cache_pool: aioredis.Redis | None = None


def _base_url() -> str:
    return settings.redis_url.rsplit("/", 1)[0]


def get_session_redis() -> aioredis.Redis:
    """Connection pool for Redis DB 0 — sessions. Shared across requests."""
    global _session_pool
    if _session_pool is None:
        _session_pool = aioredis.from_url(  # type: ignore[no-untyped-call]
            f"{_base_url()}/0",
            decode_responses=True,
            max_connections=settings.redis_session_pool_max,
            socket_connect_timeout=settings.redis_socket_timeout_seconds,
            socket_timeout=settings.redis_socket_timeout_seconds,
        )
        logger.info("Redis session pool created")
    return _session_pool


def get_cache_redis() -> aioredis.Redis:
    """Connection pool for Redis DB 1 — cache. Shared across requests."""
    global _cache_pool
    if _cache_pool is None:
        _cache_pool = aioredis.from_url(  # type: ignore[no-untyped-call]
            f"{_base_url()}/{settings.redis_cache_db}",
            decode_responses=True,
            max_connections=settings.redis_cache_pool_max,
            socket_connect_timeout=settings.redis_socket_timeout_seconds,
            socket_timeout=settings.redis_socket_timeout_seconds,
        )
        logger.info("Redis cache pool created")
    return _cache_pool


async def close_redis_pools() -> None:
    """Gracefully close both pools. Called from app lifespan shutdown."""
    global _session_pool, _cache_pool
    for name, pool in [("session", _session_pool), ("cache", _cache_pool)]:
        if pool is not None:
            await pool.aclose()
            logger.info("Redis %s pool closed", name)
    _session_pool = None
    _cache_pool = None


# ─────────────────── Cache helpers (DB 1 only) ───────────────────────────


async def cache_get(key: str) -> object | None:
    """Return a cached Python object or None on miss/error."""
    try:
        raw: str | None = await get_cache_redis().get(key)
        if raw is not None:
            return json.loads(raw)  # type: ignore[no-any-return]
    except Exception as err:
        _log_redis_failure("cache_get", err)
    return None


async def cache_set(key: str, value: object, ttl: int = 1800) -> None:
    """Store a Python object as JSON. Default TTL 30 min. Silently fails."""
    try:
        await get_cache_redis().set(key, json.dumps(value, default=str, ensure_ascii=False), ex=ttl)
    except Exception as err:
        _log_redis_failure("cache_set", err)


async def cache_delete(key: str) -> None:
    """Delete a single cache key. Silently fails."""
    try:
        await get_cache_redis().delete(key)
    except Exception as err:
        _log_redis_failure("cache_delete", err)


async def cache_delete_pattern(pattern: str) -> None:
    """Delete all keys matching a glob pattern using SCAN (non-blocking)."""
    try:
        r = get_cache_redis()
        cursor = 0
        while True:
            cursor, keys = await r.scan(cursor=cursor, match=pattern, count=100)
            if keys:
                await r.delete(*keys)
            if cursor == 0:
                break
    except Exception as err:
        _log_redis_failure("cache_delete_pattern", err)


# ──────────────── `cached` decorator (stub — not yet implemented) ─────────

T = TypeVar("T")

_CachedDec = Callable[[Callable[..., Awaitable[T]]], Callable[..., Awaitable[T]]]


def cached(*, key: str, ttl_seconds: int) -> _CachedDec[T]:
    """Decorator stub — replace with a real cache-aside impl when needed."""
    _ = key, ttl_seconds

    def decorator(func: Callable[..., Awaitable[T]]) -> Callable[..., Awaitable[T]]:
        @wraps(func)
        async def wrapper(*args: object, **kwargs: object) -> T:
            return await func(*args, **kwargs)

        return wrapper

    return decorator
