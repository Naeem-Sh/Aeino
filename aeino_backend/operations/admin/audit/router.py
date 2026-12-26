"""Audit log read-only router — /api/admin/audit/*."""

import csv
import io
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import get_admin_user, require_admin_permission
from settings import settings

from .crud import (
    crud_audit_stats,
    crud_export_audit_logs,
    crud_list_audit_logs,
    crud_list_login_events,
)
from .schema import AuditLogListOut, AuditLogOut, AuditStatsOut, LoginEventListOut, LoginEventOut
from .visibility import visible_audit_rows

# Column order for the CSV export — covers every audit field a compliance
# reviewer needs. request_body is JSON-encoded into a single cell.
_EXPORT_COLUMNS = (
    "id",
    "created_at",
    "actor_user_id",
    "actor_role",
    "actor_email",
    "actor_phone",
    "action",
    "resource_type",
    "resource_id",
    "request_method",
    "request_path",
    "query_string",
    "ip_address",
    "user_agent",
    "request_id",
    "status_code",
    "duration_ms",
    "error_code",
    "response_summary",
    "request_body",
)


def _csv_cell(column: str, value: object) -> object:
    if value is None:
        return ""
    if column == "created_at" and isinstance(value, datetime):
        return value.isoformat()
    if column == "request_body":
        return json.dumps(value, ensure_ascii=False)
    return value


def _audit_csv_stream(rows: list[dict[str, object]]) -> Iterator[str]:
    """Yield the export CSV incrementally.

    Plain sync generator (not nested in an async def) so it is Cython-safe and
    works as a StreamingResponse body. Leads with a UTF-8 BOM so Excel renders
    Persian text correctly.
    """
    buf = io.StringIO()
    writer = csv.writer(buf)

    yield "\ufeff"  # UTF-8 BOM — makes Excel detect UTF-8 and render Persian
    writer.writerow(_EXPORT_COLUMNS)
    yield buf.getvalue()
    buf.seek(0)
    buf.truncate(0)

    for row in rows:
        writer.writerow([_csv_cell(col, row.get(col)) for col in _EXPORT_COLUMNS])
        yield buf.getvalue()
        buf.seek(0)
        buf.truncate(0)


router = APIRouter(
    prefix="/api/admin/audit",
    tags=["admin.audit"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_admin_permission("audit_log", "can_view")),
    ],
)


@router.get("/logs", response_model=AuditLogListOut)
async def list_audit_logs(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    actor_user_id: Annotated[int | None, Query()] = None,
    request_path: Annotated[str | None, Query()] = None,
    request_method: Annotated[str | None, Query()] = None,
    status_code: Annotated[int | None, Query()] = None,
    ip_address: Annotated[str | None, Query()] = None,
    action: Annotated[str | None, Query()] = None,
    from_date: Annotated[datetime | None, Query()] = None,
    to_date: Annotated[datetime | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AuditLogListOut:
    items, total = await crud_list_audit_logs(
        db,
        actor_user_id=actor_user_id,
        request_path=request_path,
        request_method=request_method,
        status_code=status_code,
        ip_address=ip_address,
        action=action,
        from_date=from_date,
        to_date=to_date,
        page=page,
        page_size=page_size,
    )
    visible = await visible_audit_rows(
        db, request.app, items, is_super_admin=str(admin.get("role")) == "super_admin"
    )
    return AuditLogListOut(
        items=[AuditLogOut(**i) for i in visible],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/export")  # StreamingResponse (text/csv) — no response_model needed
async def export_audit_logs(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    actor_user_id: Annotated[int | None, Query()] = None,
    request_path: Annotated[str | None, Query()] = None,
    request_method: Annotated[str | None, Query()] = None,
    status_code: Annotated[int | None, Query()] = None,
    ip_address: Annotated[str | None, Query()] = None,
    action: Annotated[str | None, Query()] = None,
    from_date: Annotated[datetime | None, Query()] = None,
    to_date: Annotated[datetime | None, Query()] = None,
) -> StreamingResponse:
    """Stream the filtered audit log as a CSV download (staff compliance export).

    Exports the full filtered set, newest first, capped at
    ``settings.audit_export_max_rows``. When the cap is reached the response
    carries ``X-Export-Truncated: 1`` so the staff member knows the file is
    partial. The export request itself is audit-logged by ActivityLogMiddleware.
    """
    limit = settings.audit_export_max_rows
    rows = await crud_export_audit_logs(
        db,
        actor_user_id=actor_user_id,
        request_path=request_path,
        request_method=request_method,
        status_code=status_code,
        ip_address=ip_address,
        action=action,
        from_date=from_date,
        to_date=to_date,
        limit=limit,
    )
    rows = await visible_audit_rows(
        db, request.app, rows, is_super_admin=str(admin.get("role")) == "super_admin"
    )
    filename = f"audit_log_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}.csv"
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Export-Truncated": "1" if len(rows) >= limit else "0",
        "X-Export-Count": str(len(rows)),
        "Access-Control-Expose-Headers": "Content-Disposition, X-Export-Truncated, X-Export-Count",
    }
    return StreamingResponse(
        _audit_csv_stream(rows),
        media_type="text/csv; charset=utf-8",
        headers=headers,
    )


@router.get("/login-events", response_model=LoginEventListOut)
async def list_login_events(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    user_id: Annotated[int | None, Query()] = None,
    from_date: Annotated[datetime | None, Query()] = None,
    to_date: Annotated[datetime | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> LoginEventListOut:
    rows, total = await crud_list_login_events(
        db,
        user_id=user_id,
        from_date=from_date,
        to_date=to_date,
        page=page,
        page_size=page_size,
    )
    return LoginEventListOut(
        items=[LoginEventOut(**r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/stats", response_model=AuditStatsOut)
async def audit_stats(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuditStatsOut:
    result = await crud_audit_stats(db)
    return AuditStatsOut(**result)
