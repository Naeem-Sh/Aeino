"""Service layer for admin host-ceremonies management."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error

from .crud import crud_get_ceremony_detail, crud_list_ceremonies, crud_list_preview_samples

# How many preview targets the Content Studio's ceremony picker offers. A
# developer-level UI constant (tier 3): it shapes one dropdown and changing it
# changes nothing an operator can observe beyond that list's length.
PREVIEW_SAMPLE_LIMIT = 20


async def svc_list_ceremonies(
    db: AsyncSession,
    q: str = "",
) -> tuple[list[dict[str, Any]], int, int]:
    """List ceremonies plus the global open-report tally.

    The tally is deliberately NOT the sum of the page's own
    ``open_report_count`` values: the search box filters the rows, and an alarm
    badge that drops to zero because the operator typed a name would be worse
    than no badge at all.
    """
    from operations.ceremony_report.service import svc_count_open_reports

    items, total = await crud_list_ceremonies(db, q)
    return items, total, await svc_count_open_reports(db)


async def svc_list_preview_samples(db: AsyncSession) -> list[dict[str, Any]]:
    """Ceremonies the Content Studio may frame — newest live one first.

    Returns an empty list when no ceremony has been published yet; the Studio
    says so rather than asking the operator to invent a code that cannot exist.
    """
    return await crud_list_preview_samples(db, PREVIEW_SAMPLE_LIMIT)


async def svc_get_ceremony_detail(db: AsyncSession, ceremony_id: int) -> dict[str, Any]:
    data = await crud_get_ceremony_detail(db, ceremony_id)
    if not data:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    return data
