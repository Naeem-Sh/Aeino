"""Per-IP failed-lookup rate limit for the public ceremony endpoint.

ADR 0021 § P6 defense against short_code enumeration. The limit only
counts *failed* lookups (`record_failure`) — successful guests never
get throttled, even when they reload the page repeatedly.

Storage: Redis fixed window. If Redis is unavailable the request is
allowed through (fail-open is the right trade-off here: a Redis
outage should not lock guests out of paying gifts).
"""

import logging

from fastapi import Request

from errors import ErrorCode, app_error
from net_utils import client_ip
from redis_cache import get_cache_redis
from settings import settings

logger = logging.getLogger(__name__)


def _client_ip(request: Request) -> str:
    # Single source of truth: trusts only the unspoofable proxy anchor. The old
    # inline `X-Forwarded-For.split(",")[0]` read the CLIENT-supplied token, so an
    # attacker could rotate XFF to mint unlimited rate-limit keys (enumeration
    # bypass) or pin a victim's IP to grief-429 them. See net_utils.client_ip.
    return client_ip(request)


def _key(ip: str) -> str:
    return f"rl:pub_ceremony:{ip}"


async def enforce_public_ceremony_limit(request: Request) -> None:
    """Raise 429 if this IP has already used up its failure budget.

    Called *before* the DB lookup. If the budget is exhausted we don't
    even query the DB — that is the only way the limit actually saves
    enumeration cost.
    """
    ip = _client_ip(request)
    key = _key(ip)
    try:
        redis = get_cache_redis()
        count_raw = await redis.get(key)
        count = int(count_raw) if count_raw is not None else 0
    except Exception as exc:
        logger.warning("public_ceremony_rate_limit read failed (allow-open): %s", exc)
        return
    if count >= settings.public_ceremony_lookup_max_failures:
        raise app_error(429, ErrorCode.RATE_LIMITED)


async def record_failure(request: Request) -> None:
    """Bump the per-IP failed-lookup counter (fail-open on Redis errors)."""
    ip = _client_ip(request)
    key = _key(ip)
    try:
        redis = get_cache_redis()
        new_count = await redis.incr(key)
        if new_count == 1:
            await redis.expire(key, settings.public_ceremony_lookup_window_seconds)
    except Exception as exc:
        logger.warning("public_ceremony_rate_limit write failed: %s", exc)
