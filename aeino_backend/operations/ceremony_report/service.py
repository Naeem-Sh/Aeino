"""Business logic for guest-submitted ceremony reports.

Two calls, both public:

1. :func:`svc_request_report_otp` — sends a one-time code to the reporter's
   phone. Reuses the login OTP pipeline wholesale (per-phone hourly rate limit,
   HMAC-hashed code, SMS dispatch), so there is no second SMS path to keep in
   step.
2. :func:`svc_create_report` — burns that code and writes the row.

Why an OTP at all, for a form that files a complaint rather than moving money:
the outcome of a report is an admin looking at a real host's ceremony and
possibly suspending their national ID. An unauthenticated textarea pointed at
that outcome is a harassment tool. The SMS round-trip does not make a reporter
accountable in any legal sense, but it does make each report cost a phone number
the operator can see, cluster on, and rate-limit.

The same check runs for authenticated users. A logged-in host reporting a rival
ceremony is exactly the abuse case, so "already has a session" earns no bypass —
what it earns is that the server picks the phone number instead of the client.
"""

import logging
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.auth.schema import MeOut
from operations.auth.service import consume_phone_otp, request_otp
from operations.auth.utils import normalize_phone
from operations.ceremony.models import CEREMONY_STATUS_CLOSED, CEREMONY_STATUS_PUBLISHED

from .crud import (
    crud_count_open_reports,
    crud_count_open_reports_by_phone_for_ceremony,
    crud_count_reports_by_phone_since,
    crud_create_report,
    crud_find_ceremony_by_short_code,
    crud_get_report,
    crud_list_reports,
    crud_review_report,
)
from .schema import (
    CeremonyReportItem,
    CeremonyReportListOut,
    CreateReportIn,
    CreateReportOut,
    ReportOtpRequestIn,
    ReportOtpRequestOut,
    ReviewReportIn,
)

logger = logging.getLogger(__name__)

SETTING_MAX_PER_PHONE_PER_DAY = "support.ceremony_report_max_per_phone_per_day"
# Fallback for a database seeded before this key existed. The seeded row in
# system_setting/service.py is the real default.
_DEFAULT_MAX_PER_PHONE_PER_DAY = 3
_RATE_WINDOW = timedelta(days=1)

# A ceremony still in `pending_payment` has no short_code at all (ADR 0020), and
# `archived` / `expired` ones are gone from the public site — so the only codes a
# guest can be looking at are these. Reporting a closed ceremony is legitimate:
# the gifts stopped, the complaint about how they were collected has not.
_REPORTABLE_STATUSES = (CEREMONY_STATUS_PUBLISHED, CEREMONY_STATUS_CLOSED)


async def _max_reports_per_day(db: AsyncSession) -> int:
    from operations.admin.system_setting.crud import crud_get_setting

    try:
        row = await crud_get_setting(db, SETTING_MAX_PER_PHONE_PER_DAY)
    except Exception as err:
        logger.debug("ceremony_report rate setting read failed, using default: %s", err)
        return _DEFAULT_MAX_PER_PHONE_PER_DAY
    if row is None:
        return _DEFAULT_MAX_PER_PHONE_PER_DAY
    try:
        return int(str(row["value"]))
    except (TypeError, ValueError):
        return _DEFAULT_MAX_PER_PHONE_PER_DAY


def _resolve_reporter_phone(raw_phone: str, current_user: MeOut | None) -> str:
    """The number the code goes to — the session's own when there is a session.

    A logged-in caller does not get to nominate someone else's phone: that would
    turn the report form into a free OTP-spam relay against arbitrary numbers,
    with a valid session as cover.
    """
    if current_user is not None:
        return normalize_phone(current_user.phone)
    return normalize_phone(raw_phone)


async def svc_request_report_otp(
    db: AsyncSession,
    redis: Redis,
    body: ReportOtpRequestIn,
    current_user: MeOut | None,
) -> ReportOtpRequestOut:
    phone = _resolve_reporter_phone(body.phone, current_user)
    out = await request_otp(db, redis, phone)
    return ReportOtpRequestOut(expires_in=out.expires_in, phone=phone)


async def svc_create_report(
    db: AsyncSession,
    body: CreateReportIn,
    current_user: MeOut | None,
) -> CreateReportOut:
    phone = _resolve_reporter_phone(body.phone, current_user)

    # Resolve the ceremony BEFORE burning the code: a typo in the short code
    # would otherwise cost the reporter a fresh SMS to correct.
    ceremony = await crud_find_ceremony_by_short_code(db, body.ceremony_code)
    if ceremony is None or str(ceremony["status"]) not in _REPORTABLE_STATUSES:
        raise app_error(404, ErrorCode.CEREMONY_REPORT_CODE_NOT_FOUND)
    ceremony_id = int(ceremony["id"])

    # One open report per phone per ceremony. A reporter with something to add
    # can say it to support; a second row says nothing new and doubles the queue.
    if await crud_count_open_reports_by_phone_for_ceremony(db, phone, ceremony_id):
        raise app_error(409, ErrorCode.CEREMONY_REPORT_DUPLICATE)

    max_per_day = await _max_reports_per_day(db)
    since = datetime.now(tz=UTC) - _RATE_WINDOW
    if await crud_count_reports_by_phone_since(db, phone, since) >= max_per_day:
        raise app_error(429, ErrorCode.CEREMONY_REPORT_RATE_LIMITED, max_per_day=max_per_day)

    await consume_phone_otp(db, phone, body.otp_code)

    report = await crud_create_report(
        db,
        ceremony_id=ceremony_id,
        ceremony_short_code=str(ceremony["short_code"]),
        reporter_user_id=current_user.id if current_user else None,
        reporter_phone=phone,
        description=body.description.strip(),
    )
    await db.commit()

    logger.info(
        "ceremony_report_filed report=%s ceremony=%s authenticated=%s",
        report.id,
        ceremony_id,
        current_user is not None,
    )
    return CreateReportOut(report_id=int(report.id))


# ─── admin ────────────────────────────────────────────────────────────────────


async def svc_admin_list_reports(
    db: AsyncSession, ceremony_id: int | None
) -> CeremonyReportListOut:
    rows = await crud_list_reports(db, ceremony_id)
    return CeremonyReportListOut(
        items=[CeremonyReportItem(**dict(r)) for r in rows],
        total=len(rows),
        open_count=await crud_count_open_reports(db, ceremony_id),
    )


async def svc_admin_review_report(
    db: AsyncSession,
    *,
    report_id: int,
    payload: ReviewReportIn,
    admin_user_id: int,
) -> None:
    report = await crud_get_report(db, report_id)
    if report is None:
        raise app_error(404, ErrorCode.CEREMONY_REPORT_NOT_FOUND)
    # `reviewing` is a step on the way to a verdict, so re-entering it is fine;
    # re-opening a closed report is not — that decision has to be a new report.
    if str(report["status"]) in ("resolved", "rejected"):
        raise app_error(409, ErrorCode.CEREMONY_REPORT_ALREADY_REVIEWED)

    await crud_review_report(
        db,
        report_id=report_id,
        status=payload.status,
        reviewed_by_user_id=admin_user_id,
        note=payload.note,
        now=datetime.now(tz=UTC),
    )
    await db.commit()


async def svc_count_open_reports(db: AsyncSession) -> int:
    """Global open-report tally — drives the alarm badge in the admin sidebar."""
    return await crud_count_open_reports(db)
