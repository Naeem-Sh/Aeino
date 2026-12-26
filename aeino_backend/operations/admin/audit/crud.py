"""CRUD layer for audit log read endpoints."""

from datetime import datetime

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from operations.admin.auth.models import AdminUser
from operations.auth.models import User

from .models import AuditLog, LoginEvent


def _audit_filters(
    *,
    actor_user_id: int | None,
    request_path: str | None,
    request_method: str | None,
    status_code: int | None,
    ip_address: str | None,
    action: str | None,
    from_date: datetime | None,
    to_date: datetime | None,
) -> list:
    filters = []
    if actor_user_id is not None:
        filters.append(AuditLog.actor_user_id == actor_user_id)
    if request_path:
        filters.append(AuditLog.request_path.ilike(f"%{request_path}%"))
    if request_method:
        filters.append(AuditLog.request_method == request_method.upper())
    if status_code is not None:
        filters.append(AuditLog.status_code == status_code)
    if ip_address:
        filters.append(AuditLog.ip_address == ip_address)
    if action:
        filters.append(AuditLog.action == action)
    if from_date is not None:
        filters.append(AuditLog.created_at >= from_date)
    if to_date is not None:
        filters.append(AuditLog.created_at <= to_date)
    return filters


async def crud_list_audit_logs(
    db: AsyncSession,
    *,
    actor_user_id: int | None = None,
    request_path: str | None = None,
    request_method: str | None = None,
    status_code: int | None = None,
    ip_address: str | None = None,
    action: str | None = None,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[dict[str, object]], int]:
    filters = _audit_filters(
        actor_user_id=actor_user_id,
        request_path=request_path,
        request_method=request_method,
        status_code=status_code,
        ip_address=ip_address,
        action=action,
        from_date=from_date,
        to_date=to_date,
    )
    base = select(AuditLog)
    count_base = select(func.count()).select_from(AuditLog)
    if filters:
        base = base.where(*filters)
        count_base = count_base.where(*filters)

    total = int((await db.execute(count_base)).scalar_one())

    offset = max(0, (page - 1) * page_size)
    stmt = base.order_by(AuditLog.created_at.desc()).offset(offset).limit(page_size)
    rows = (await db.execute(stmt)).scalars().all()
    return [_row_to_dict(r) for r in rows], total


async def crud_export_audit_logs(
    db: AsyncSession,
    *,
    actor_user_id: int | None = None,
    request_path: str | None = None,
    request_method: str | None = None,
    status_code: int | None = None,
    ip_address: str | None = None,
    action: str | None = None,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    limit: int,
) -> list[dict[str, object]]:
    """Fetch up to ``limit`` filtered rows (newest first) for CSV export.

    No pagination: the export covers the full filtered set, capped at ``limit``
    to bound the query. The caller compares ``len(result)`` against ``limit`` to
    detect (and surface) truncation — there is no silent cap.
    """
    filters = _audit_filters(
        actor_user_id=actor_user_id,
        request_path=request_path,
        request_method=request_method,
        status_code=status_code,
        ip_address=ip_address,
        action=action,
        from_date=from_date,
        to_date=to_date,
    )
    stmt = select(AuditLog)
    if filters:
        stmt = stmt.where(*filters)
    stmt = stmt.order_by(AuditLog.created_at.desc()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [_row_to_dict(r) for r in rows]


def _row_to_dict(r: AuditLog) -> dict[str, object]:
    return {
        "id": r.id,
        "actor_user_id": r.actor_user_id,
        "actor_role": r.actor_role,
        "actor_email": r.actor_email,
        "actor_phone": r.actor_phone,
        "action": r.action,
        "resource_type": r.resource_type,
        "resource_id": r.resource_id,
        "request_method": r.request_method,
        "request_path": r.request_path,
        "query_string": r.query_string,
        "ip_address": r.ip_address,
        "user_agent": r.user_agent,
        "request_id": r.request_id,
        "status_code": r.status_code,
        "duration_ms": r.duration_ms,
        "request_body": r.request_body,
        "response_summary": r.response_summary,
        "error_code": r.error_code,
        "created_at": r.created_at,
    }


async def crud_list_login_events(
    db: AsyncSession,
    user_id: int | None = None,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[dict[str, object]], int]:
    # Collected once and applied to both statements. The count and the page must
    # agree — a total computed over a wider set than the rows makes the pager
    # offer pages that come back empty.
    filters = []
    if user_id is not None:
        filters.append(LoginEvent.user_id == user_id)
    if from_date is not None:
        filters.append(LoginEvent.created_at >= from_date)
    if to_date is not None:
        filters.append(LoginEvent.created_at <= to_date)

    # user_id points into `users` for host events and `admin_users` for admin
    # events (ADR 0039) — join both by actor_type and coalesce the display fields.
    # email exists only on the admin side; phone only on the host side.
    base = (
        select(
            LoginEvent.id,
            LoginEvent.user_id,
            LoginEvent.event_type,
            LoginEvent.success,
            LoginEvent.ip_address,
            LoginEvent.user_agent,
            LoginEvent.created_at,
            User.phone.label("phone"),
            AdminUser.email.label("email"),
        )
        .outerjoin(User, and_(User.id == LoginEvent.user_id, LoginEvent.actor_type == "host"))
        .outerjoin(
            AdminUser, and_(AdminUser.id == LoginEvent.user_id, LoginEvent.actor_type == "admin")
        )
    )
    count_base = select(func.count()).select_from(LoginEvent)
    if filters:
        base = base.where(*filters)
        count_base = count_base.where(*filters)
    total = int((await db.execute(count_base)).scalar_one())
    offset = (page - 1) * page_size
    stmt = base.order_by(LoginEvent.created_at.desc()).limit(page_size).offset(offset)
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows], total


async def crud_audit_stats(db: AsyncSession) -> dict[str, object]:
    total = int((await db.execute(select(func.count()).select_from(AuditLog))).scalar_one())
    err = int(
        (
            await db.execute(
                select(func.count()).select_from(AuditLog).where(AuditLog.status_code >= 400)
            )
        ).scalar_one()
    )
    unique_actors = int(
        (
            await db.execute(
                select(func.count(func.distinct(AuditLog.actor_user_id))).where(
                    AuditLog.actor_user_id.is_not(None)
                )
            )
        ).scalar_one()
    )
    last = (
        await db.execute(select(AuditLog.created_at).order_by(AuditLog.created_at.desc()).limit(1))
    ).scalar_one_or_none()
    return {
        "total_events": total,
        "error_events": err,
        "unique_actors": unique_actors,
        "last_event_at": last,
    }
