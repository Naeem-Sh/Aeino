"""Public ceremony-report router — /api/support/ceremony-reports/*

Auth policy: **public and CSRF-exempt**, alongside the support, OTP and
payment-callback routers. A guest filing a report has no session cookie and
therefore no CSRF cookie to double-submit, so the guard cannot apply. What
stands in for it is the OTP: neither endpoint has an effect a cross-site form
post could exploit — `request-otp` sends the caller's own phone a code (behind
the per-phone hourly rate limit), and `submit` refuses to write anything
without that code.

Filed under the `/api/support` prefix because the reporter reaches it from the
site's support widget; it is a separate module because a report is not a
conversation, and it ends up on the ceremony surface of the admin panel.
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.auth.dependencies import optional_current_user
from operations.auth.schema import MeOut
from redis_cache import get_session_redis

from .schema import CreateReportIn, CreateReportOut, ReportOtpRequestIn, ReportOtpRequestOut
from .service import svc_create_report, svc_request_report_otp

router = APIRouter(prefix="/api/support/ceremony-reports", tags=["support.ceremony_report"])


@router.post("/request-otp", response_model=ReportOtpRequestOut)
async def request_report_otp(
    body: ReportOtpRequestIn,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_session_redis)],
    current_user: Annotated[MeOut | None, Depends(optional_current_user)],
) -> ReportOtpRequestOut:
    """Send the one-time code that authorises one report submission."""
    return await svc_request_report_otp(db, redis, body, current_user)


@router.post("", response_model=CreateReportOut)
async def submit_report(
    body: CreateReportIn,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    current_user: Annotated[MeOut | None, Depends(optional_current_user)],
) -> CreateReportOut:
    """File a problem report against a ceremony, identified by its short code."""
    return await svc_create_report(db, body, current_user)
