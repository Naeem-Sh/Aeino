"""Database access for ceremony reports."""

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from operations.auth.models import User
from operations.ceremony.models import Ceremony

from .models import CeremonyReport

# Statuses that still need an operator's attention — the set that drives both
# the sidebar alarm badge and the per-row flag on the ceremony table.
OPEN_STATUSES = ("new", "reviewing")


async def crud_find_ceremony_by_short_code(db: AsyncSession, short_code: str):
    stmt = select(Ceremony.id, Ceremony.short_code, Ceremony.status).where(
        Ceremony.short_code == short_code
    )
    return (await db.execute(stmt)).mappings().first()


async def crud_count_reports_by_phone_since(db: AsyncSession, phone: str, since: datetime) -> int:
    stmt = (
        select(func.count())
        .select_from(CeremonyReport)
        .where(CeremonyReport.reporter_phone == phone)
        .where(CeremonyReport.created_at >= since)
    )
    return (await db.execute(stmt)).scalar_one()


async def crud_count_open_reports_by_phone_for_ceremony(
    db: AsyncSession, phone: str, ceremony_id: int
) -> int:
    stmt = (
        select(func.count())
        .select_from(CeremonyReport)
        .where(CeremonyReport.reporter_phone == phone)
        .where(CeremonyReport.ceremony_id == ceremony_id)
        .where(CeremonyReport.status.in_(OPEN_STATUSES))
    )
    return (await db.execute(stmt)).scalar_one()


async def crud_create_report(
    db: AsyncSession,
    *,
    ceremony_id: int,
    ceremony_short_code: str,
    reporter_user_id: int | None,
    reporter_phone: str,
    description: str,
):
    report = CeremonyReport(
        ceremony_id=ceremony_id,
        ceremony_short_code=ceremony_short_code,
        reporter_user_id=reporter_user_id,
        reporter_phone=reporter_phone,
        description=description,
        status="new",
    )
    db.add(report)
    await db.flush()
    return report


# ─── admin reads ──────────────────────────────────────────────────────────────


async def crud_list_reports(db: AsyncSession, ceremony_id: int | None = None):
    stmt = (
        select(
            CeremonyReport.id,
            CeremonyReport.ceremony_id,
            CeremonyReport.ceremony_short_code,
            CeremonyReport.reporter_phone,
            CeremonyReport.reporter_user_id,
            User.full_name.label("reporter_name"),
            CeremonyReport.description,
            CeremonyReport.status,
            CeremonyReport.admin_note,
            CeremonyReport.reviewed_at,
            CeremonyReport.created_at,
        )
        .outerjoin(User, CeremonyReport.reporter_user_id == User.id)
        .order_by(CeremonyReport.created_at.desc())
    )
    if ceremony_id is not None:
        stmt = stmt.where(CeremonyReport.ceremony_id == ceremony_id)
    return (await db.execute(stmt)).mappings().all()


async def crud_count_open_reports(db: AsyncSession, ceremony_id: int | None = None) -> int:
    stmt = (
        select(func.count())
        .select_from(CeremonyReport)
        .where(CeremonyReport.status.in_(OPEN_STATUSES))
    )
    if ceremony_id is not None:
        stmt = stmt.where(CeremonyReport.ceremony_id == ceremony_id)
    return (await db.execute(stmt)).scalar_one()


async def crud_get_report(db: AsyncSession, report_id: int):
    stmt = select(
        CeremonyReport.id,
        CeremonyReport.ceremony_id,
        CeremonyReport.status,
    ).where(CeremonyReport.id == report_id)
    return (await db.execute(stmt)).mappings().first()


async def crud_review_report(
    db: AsyncSession,
    *,
    report_id: int,
    status: str,
    reviewed_by_user_id: int,
    note: str | None,
    now: datetime,
) -> None:
    await db.execute(
        update(CeremonyReport)
        .where(CeremonyReport.id == report_id)
        .values(
            status=status,
            reviewed_by_user_id=reviewed_by_user_id,
            reviewed_at=now,
            admin_note=note,
        )
    )


async def crud_mark_ceremony_reports_resolved(
    db: AsyncSession, *, ceremony_id: int, reviewed_by_user_id: int, note: str, now: datetime
) -> int:
    """Close every still-open report on one ceremony.

    Called when an admin suspends off the back of those reports: the suspension
    IS the answer to them, and leaving them `new` would keep the alarm lit on a
    ceremony that has already been actioned.
    """
    result = await db.execute(
        update(CeremonyReport)
        .where(CeremonyReport.ceremony_id == ceremony_id)
        .where(CeremonyReport.status.in_(OPEN_STATUSES))
        .values(
            status="resolved",
            reviewed_by_user_id=reviewed_by_user_id,
            reviewed_at=now,
            admin_note=note,
        )
    )
    return int(result.rowcount or 0)
