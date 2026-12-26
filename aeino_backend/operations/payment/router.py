"""FastAPI router for the payment module.

Endpoint surface:

  GET  /api/payment/callback      — public, gateway redirects browser here
  GET  /api/payment/status        — auth-required, frontend polls after callback
  GET  /api/_mock/payment/page    — dev/staging only, mock UI for the guest
  GET  /api/_mock/payment/decide  — dev/staging only, link-based decision (no form-action CSP)
  POST /api/_mock/payment/process — dev/staging only, legacy form action (kept for tests)

The callback endpoint is public by necessity — the user's browser arrives
here from the gateway with no session of ours, so we cannot require auth.
Signature verification protects against forged callbacks. CSRF is also
exempt for the same reason (no double-submit possible from a redirect).
"""

import base64
import functools
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from errors import ErrorCode, app_error
from operations.auth.dependencies import get_current_user
from operations.auth.schema import MeOut
from settings import settings

from .adapters.mock import build_callback_url
from .crud import crud_get_by_authority
from .schema import (
    CallbackQuery,
    CallbackResultOut,
    PaymentStatusOut,
)
from .service import (
    svc_get_status_by_authority,
    svc_handle_callback,
)

logger = logging.getLogger(__name__)


def _api_base(request: Request) -> str:
    """Resolve the public-facing API base URL for building self-referential links."""
    configured = getattr(settings, "api_base", "")
    if configured:
        return configured
    # Prefer X-Forwarded-Proto set by the nginx reverse proxy (hardcoded to
    # "https" in proxy-ssl.conf) so callback URLs use the correct scheme.
    # Falls back to request.url.scheme for dev (no proxy, direct http://localhost).
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    return f"{proto}://{request.url.netloc}"


router = APIRouter(tags=["payment"])


# ───────────────────────────── Public callback ────────────────────────────────


@router.get(
    "/api/payment/callback",
    response_model=CallbackResultOut,
)
async def payment_callback(
    request: Request,
    q: CallbackQuery = Depends(),
    db: AsyncSession = Depends(get_db_session),
) -> CallbackResultOut:
    """Public endpoint — gateway redirects the user's browser here."""
    return await svc_handle_callback(
        db,
        authority=q.Authority,
        callback_status=q.Status,
        signature=q.Signature,
        api_base=_api_base(request),
    )


# ───────────────────────────── Auth status poll ──────────────────────────────


@router.get(
    "/api/payment/status",
    response_model=PaymentStatusOut,
    dependencies=[Depends(get_current_user)],
)
async def get_payment_status(
    authority: str = Query(..., min_length=4, max_length=255),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> PaymentStatusOut:
    # Scope to the caller: a transaction's status is only readable by the user
    # who initiated the payment (owner stamped at initiate time).
    return await svc_get_status_by_authority(db, authority, requester_user_id=current_user.id)


# ───────────────────────────── Mock UI (dev only) ─────────────────────────────


_MOCK_FONT_PATH = Path(__file__).parent / "assets" / "Vazir-Regular-WOL.woff2"


@functools.lru_cache(maxsize=1)
def _mock_font_face_css() -> str:
    """Vazir as a self-contained ``@font-face``, for the mock gateway page.

    The page is rendered by this backend, not by either Vite bundle, so it has no
    way to name the frontend's font asset: those filenames are content-hashed at
    build time and this process never sees them. Left alone the page would render
    in Tahoma — the one screen in the product not in the brand face (CLAUDE.md
    § Font Policy), which is exactly the kind of stray a font audit is meant to
    catch.

    Inlining is the option that has no moving parts: no static mount, no shared
    volume between the api and frontend containers, no unhashed URL for a cache
    to pin. The "Without-Latin" cut keeps it to ~26KB, and the page's only Latin
    text is the authority code, which is a numeral run rather than letters.

    Read lazily and cached: the mock gateway is flag-gated and off in production,
    so a deploy that never serves this page never pays for the file.

    Braces below are single, not doubled: this string is passed *into*
    ``str.format`` as a value, and ``format`` does not re-scan what it
    substitutes. Doubling them would emit a literal ``{{`` and break the rule.
    """
    b64 = base64.b64encode(_MOCK_FONT_PATH.read_bytes()).decode("ascii")
    return (
        "@font-face { font-family: 'Vazir'; "
        f"src: url(data:font/woff2;base64,{b64}) format('woff2'); "
        "font-weight: 400; font-style: normal; }"
    )


_MOCK_PAGE_HTML = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
  <meta charset="utf-8">
  <title>درگاه آزمایشی آیینو</title>
  <style>
    {font_face}
    body {{ font-family: Vazir, Vazirmatn, IRANSans, Tahoma, sans-serif;
            max-width: 480px; margin: 60px auto; padding: 24px;
            background: #fafafa; border: 1px solid #ddd; border-radius: 8px; }}
    h1 {{ font-size: 18px; color: #333; }}
    .meta {{ background: #fff; padding: 12px; border-radius: 6px; margin: 16px 0;
              border: 1px solid #eee; font-size: 13px; color: #555; }}
    .meta div {{ margin: 4px 0; }}
    .btn-row {{ display: flex; gap: 12px; margin-top: 24px; }}
    a.btn {{ flex: 1; padding: 12px; border-radius: 6px; font-size: 14px;
             font-family: inherit; text-align: center; text-decoration: none;
             display: block; }}
    .ok {{ background: #2e7d32; color: white; }}
    .ko {{ background: #c62828; color: white; }}
    .badge {{ display: inline-block; padding: 2px 8px; background: #ffe082;
               border-radius: 4px; font-size: 11px; color: #6d4c41; margin-bottom: 12px; }}
  </style>
</head>
<body>
  <div class="badge">حالت توسعه — درگاه واقعی نیست</div>
  <h1>تأیید پرداخت آزمایشی</h1>
  <div class="meta">
    <div>کد مرجع: <code>{authority}</code></div>
    <div>این صفحه فقط در محیط توسعه نمایش داده می‌شود.</div>
  </div>
  <div class="btn-row">
    <a class="btn ok"
       href="/api/_mock/payment/decide?authority={authority}&decision=succeed">پرداخت موفق</a>
    <a class="btn ko"
       href="/api/_mock/payment/decide?authority={authority}&decision=fail">پرداخت ناموفق</a>
  </div>
</body>
</html>
"""


def _require_mock_enabled() -> None:
    if not settings.mock_gateway_enabled or settings.payment_gateway != "mock":
        raise app_error(404, ErrorCode.NOT_FOUND)


@router.get("/api/_mock/payment/page", response_class=HTMLResponse)
async def mock_payment_page(
    authority: str = Query(..., min_length=4, max_length=255),
) -> HTMLResponse:
    _require_mock_enabled()
    # authority is interpolated into HTML — quote-safe because the regex
    # restricts it to URL-safe chars in practice, but escape defensively.
    safe = authority.replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    return HTMLResponse(_MOCK_PAGE_HTML.format(authority=safe, font_face=_mock_font_face_css()))


@router.get("/api/_mock/payment/decide", response_class=RedirectResponse)  # 303 to callback URL
async def mock_payment_decide(
    request: Request,
    authority: str = Query(..., min_length=4, max_length=255),
    decision: str = Query(...),
    db: AsyncSession = Depends(get_db_session),
) -> RedirectResponse:
    """Link-based mock decision — avoids form-action CSP entirely.

    The mock page uses <a href="/api/_mock/payment/decide?..."> instead of a
    form so no form-action directive is involved. Same signing + redirect logic
    as mock_payment_process.
    """
    _require_mock_enabled()
    if decision not in ("succeed", "fail"):
        raise app_error(400, ErrorCode.INVALID_INPUT)
    tx = await crud_get_by_authority(db, authority)
    if tx is None:
        raise app_error(404, ErrorCode.PAYMENT_INVALID_AUTHORITY)
    from sqlalchemy import select

    from .models import PaymentTransaction

    stmt = select(PaymentTransaction.request_payload).where(PaymentTransaction.id == int(tx["id"]))
    payload_row = (await db.execute(stmt)).scalar_one_or_none()
    callback_url = str((payload_row or {}).get("callback_url") or "")
    if not callback_url:
        callback_url = f"{_api_base(request).rstrip('/')}/api/payment/callback"
    target = build_callback_url(callback_url, authority, decision)
    return RedirectResponse(url=target, status_code=303)


@router.post("/api/_mock/payment/process", response_class=RedirectResponse)  # 303 to callback URL
async def mock_payment_process(
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> RedirectResponse:
    """Mock UI form action — signs the chosen outcome and redirects to callback.

    Honors the original callback_url stored in the transaction's request_payload
    so the gift module (and any other caller) can route the return through its
    own endpoint instead of the generic /api/payment/callback.
    """
    _require_mock_enabled()
    form = await request.form()
    authority = str(form.get("authority") or "")
    decision = str(form.get("decision") or "")
    if not authority or decision not in ("succeed", "fail"):
        raise app_error(400, ErrorCode.INVALID_INPUT)
    tx = await crud_get_by_authority(db, authority)
    if tx is None:
        raise app_error(404, ErrorCode.PAYMENT_INVALID_AUTHORITY)
    # request_payload not in _BASE_COLUMNS — query directly via ORM attribute
    from sqlalchemy import select

    from .models import PaymentTransaction

    stmt = select(PaymentTransaction.request_payload).where(PaymentTransaction.id == int(tx["id"]))
    payload_row = (await db.execute(stmt)).scalar_one_or_none()
    callback_url = str((payload_row or {}).get("callback_url") or "")
    if not callback_url:
        callback_url = f"{_api_base(request).rstrip('/')}/api/payment/callback"
    target = build_callback_url(callback_url, authority, decision)
    # 303 = "see other" — turns the POST into a GET on the callback URL,
    # which is exactly what real gateways do.
    return RedirectResponse(url=target, status_code=303)
