"""Service layer for IP blocklist — business logic + cache invalidation."""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from redis_cache import get_cache_redis

from .crud import crud_block_ip, crud_get_blocked_ip, crud_list_blocked_ips, crud_unblock_ip
from .schema import IpBlocklistListOut, IpBlocklistOut

logger = logging.getLogger(__name__)

_BLOCKLIST_CACHE_TTL = 300  # 5 minutes — matches middleware cache TTL


def _cache_key(ip: str) -> str:
    return f"ip_block:{ip}"


async def _invalidate_cache(ip: str) -> None:
    """Remove cached block entry so middleware re-checks DB on next request."""
    try:
        cache = get_cache_redis()
        await cache.delete(_cache_key(ip))
    except Exception:
        logger.warning("ip_blocklist: cache invalidation failed for ip=%s", ip)


async def svc_block_ip(
    db: AsyncSession,
    ip: str,
    reason: str,
    blocked_by_user_id: int | None,
    expires_at: datetime | None,
) -> IpBlocklistOut:
    existing = await crud_get_blocked_ip(db, ip)
    if existing:
        raise app_error(409, ErrorCode.IP_BLOCKLIST_ALREADY_BLOCKED)
    entry = await crud_block_ip(db, ip, reason, blocked_by_user_id, expires_at)
    await db.commit()
    await db.refresh(entry)
    await _invalidate_cache(ip)
    logger.info("ip_blocked ip=%s by_user=%s reason=%s", ip, blocked_by_user_id, reason[:50])
    return IpBlocklistOut.model_validate(entry)


async def svc_unblock_ip(db: AsyncSession, ip: str) -> None:
    removed = await crud_unblock_ip(db, ip)
    await db.commit()
    await _invalidate_cache(ip)
    if not removed:
        raise app_error(404, ErrorCode.IP_BLOCKLIST_NOT_FOUND)
    logger.info("ip_unblocked ip=%s", ip)


async def svc_list_blocked_ips(db: AsyncSession, page: int, page_size: int) -> IpBlocklistListOut:
    items, total = await crud_list_blocked_ips(db, page, page_size)
    return IpBlocklistListOut(
        items=[IpBlocklistOut.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )
