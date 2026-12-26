"""FastAPI router for the gift module.

Endpoint surface:

  POST /api/gifts/initiate   — auth required (guest must have OTP session)
  GET  /api/gifts/return     — PUBLIC, signed query — gateway redirects here
  GET  /api/gifts            — auth required, host's gifts (filter by ceremony_id)
  GET  /api/gifts/detail     — auth required, host owner check
  GET  /api/gifts/payment-summary — auth required, payer-only post-payment recap
"""

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from net_utils import resolve_return_origin
from operations.auth.dependencies import get_current_user, require_csrf
from operations.auth.schema import MeOut
from settings import settings

from .schema import (
    CashGiftIn,
    GiftConfigOut,
    GiftDetailOut,
    GiftInitiateIn,
    GiftInitiateOut,
    GiftListOut,
    GiftPaymentSummaryOut,
    GiftQuoteIn,
    GiftQuoteOut,
    GiftReceiptOut,
    MyGiftPageOut,
)
from .service import (
    svc_get_gift_for_host,
    svc_get_gift_payment_summary,
    svc_get_gift_receipt,
    svc_get_guest_config,
    svc_handle_gateway_return,
    svc_initiate_gift,
    svc_list_gifts_for_host,
    svc_list_my_gifts,
    svc_quote_gift,
    svc_record_cash_gift,
)

router = APIRouter(prefix="/api/gifts", tags=["gifts"])


def _api_base(request: Request) -> str:
    if settings.api_base:
        return settings.api_base
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    return f"{proto}://{request.url.netloc}"


# ─────────────── Public config (no auth — CeremonyPage pre-flight) ───────────────


@router.get(
    "/config",
    response_model=GiftConfigOut,
)
async def guest_config(
    db: AsyncSession = Depends(get_db_session),
) -> GiftConfigOut:
    """Return public gift configuration values (min amount, commission, OTP TTL).

    No authentication or CSRF required — guests hit this before they log in.
    Values are safe to expose: they're already shown in the ceremony UI.
    """
    return await svc_get_guest_config(db)


@router.post(
    "/quote",
    response_model=GiftQuoteOut,
)
async def quote_gift(
    body: GiftQuoteIn,
    db: AsyncSession = Depends(get_db_session),
) -> GiftQuoteOut:
    """Price a prospective gift exactly as ``/initiate`` will charge it.

    No authentication — the guest sees the ceremony page and its fee before
    logging in, and this exposes nothing the page does not already show.

    CSRF-exempt by the documented read-only-POST exception: it writes nothing and
    only echoes a calculation. It is a POST rather than a GET because the request
    carries a list of amounts, which does not belong in a URL that ends up in
    logs and browser history.
    """
    return await svc_quote_gift(db, body)


# ─────────────── Public initiate (auth required — guest has session) ───────────────


@router.post(
    "/initiate",
    response_model=GiftInitiateOut,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def initiate_gift(
    body: GiftInitiateIn,
    request: Request,
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> GiftInitiateOut:
    return await svc_initiate_gift(
        db,
        payer_user_id=current_user.id,
        body=body,
        api_base=_api_base(request),
        return_origin=resolve_return_origin(request),
    )


# ─────────────── Public gateway return (no auth — signed query) ───────────────


@router.get("/return")  # RedirectResponse — no response_model needed
async def gateway_return(
    request: Request,
    Authority: str = Query(..., min_length=4, max_length=255),
    Status: str = Query(..., pattern=r"^(OK|NOK)$"),
    Signature: str = Query(..., min_length=8, max_length=256),
    db: AsyncSession = Depends(get_db_session),
) -> RedirectResponse:
    """Browser-facing endpoint the gateway redirects the user back to.

    Signature is verified inside the payment service; we only translate the
    result into a frontend redirect plus the gift state transition.
    """
    redirect_url, _summary = await svc_handle_gateway_return(
        db,
        authority=Authority,
        callback_status=Status,
        signature=Signature,
        api_base=_api_base(request),
    )
    return RedirectResponse(url=redirect_url, status_code=303)


# ─────────────── Host: record cash gift ───────────────


@router.post(
    "/cash",
    status_code=204,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def record_cash_gift(
    body: CashGiftIn,
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    """Record a physical cash gift the host received at the ceremony.

    No payment gateway involvement — the gift is stored as paid immediately.
    Only the ceremony's own host can call this.
    """
    await svc_record_cash_gift(db, host_user_id=current_user.id, body=body)


# ─────────────── Host list & detail ───────────────


@router.get(
    "",
    response_model=GiftListOut,
    dependencies=[Depends(get_current_user)],
)
async def list_gifts(
    ceremony_id: int | None = Query(None, gt=0),
    status: str | None = Query(None, pattern=r"^(paid|pending|failed|refunded)$"),
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    # Set by the dashboard right before building the gift-list PDF, so the
    # export path gets a real server-side check (ADR 0028's gift window) on
    # top of the frontend's own button gating — the plain listing call the
    # on-screen table uses omits this and is never gated by it.
    purpose: str | None = Query(None, pattern=r"^(export)$"),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> GiftListOut:
    return await svc_list_gifts_for_host(
        db,
        host_user_id=current_user.id,
        ceremony_id=ceremony_id,
        status=status,
        limit=limit,
        offset=offset,
        purpose=purpose,
    )


@router.get(
    "/detail",
    response_model=GiftDetailOut,
    dependencies=[Depends(get_current_user)],
)
async def get_gift_detail(
    id: int = Query(..., gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> GiftDetailOut:
    return await svc_get_gift_for_host(db, host_user_id=current_user.id, gift_id=id)


# ─────────────── Sender (my gifts) — ADR 0021 redaction ───────────────


@router.get(
    "/my",
    response_model=MyGiftPageOut,
    dependencies=[Depends(get_current_user)],
)
async def list_my_gifts(
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> MyGiftPageOut:
    """Gifts the current user has sent. Pre-registration rows are redacted
    until the user opts to show or reveal them (ADR 0021 § P4)."""
    return await svc_list_my_gifts(db, user_id=current_user.id, page=page, page_size=page_size)


# ─────────────── Receipt (payer-facing) ───────────────


@router.get(
    "/receipt",
    response_model=GiftReceiptOut,
    dependencies=[Depends(get_current_user)],
)
async def get_gift_receipt(
    id: int = Query(..., gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> GiftReceiptOut:
    """Return receipt data for a paid gift the current user sent.

    Only the original payer can access their own receipt. Returns 404 when the
    gift is not found or not yet paid; 403 when the requesting user is not the
    payer.
    """
    return await svc_get_gift_receipt(db, gift_id=id, payer_user_id=current_user.id)


@router.get(
    "/payment-summary",
    response_model=GiftPaymentSummaryOut,
    dependencies=[Depends(get_current_user)],
)
async def get_gift_payment_summary(
    gift_id: int = Query(..., gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> GiftPaymentSummaryOut:
    """Return the whole payment group a gift belonged to, for the post-payment screen.

    ``gift_id`` is the primary gift the gateway-return redirect carries; the
    response covers every sibling honoree paid for in the same transaction, so
    the totals shown match the amount that left the payer's card. Payer-only,
    paid-only — same access rule as ``/receipt``.
    """
    return await svc_get_gift_payment_summary(db, gift_id=gift_id, payer_user_id=current_user.id)
