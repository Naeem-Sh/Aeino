"""Invitation endpoints — the host's guest list for one ceremony.

    GET    /api/invitations/recipients?ceremony_id=…   — read the list + limits
    POST   /api/invitations/recipients?ceremony_id=…   — bulk add (all 3 sources)
    PATCH  /api/invitations/recipients?id=…            — fix one row's name/phone
    DELETE /api/invitations/recipients?id=…            — remove one row
    DELETE /api/invitations/recipients/all?ceremony_id=… — clear the list

Dispatch (ADR 0035):

    GET    /api/invitations/order/preview?ceremony_id=… — text + per-guest price
    POST   /api/invitations/order?ceremony_id=…         — confirm + go to gateway
    GET    /api/invitations/orders?ceremony_id=…        — history + progress
    GET    /api/invitations/payment_return              — PUBLIC, gateway redirect

Every endpoint but the gateway return is host-authenticated and ceremony-scoped:
ownership is resolved in SQL (`crud_get_owned_ceremony` / the join in
`crud_get_recipient`), never from a client-supplied host id. All of them also
require the ceremony's setup fee to be a *verified* transaction — ADR 0035 §8,
enforced in `_require_owned_ceremony`, so no endpoint can forget it.
"""

import logging

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from net_utils import frontend_base, resolve_return_origin
from operations.auth.dependencies import get_current_user, require_csrf
from operations.auth.schema import MeOut
from settings import settings

from .schema import (
    OrderCreateIn,
    OrderCreateOut,
    OrderListOut,
    OrderPreviewOut,
    RecipientBulkIn,
    RecipientBulkOut,
    RecipientDeleteOut,
    RecipientListOut,
    RecipientOut,
    RecipientUpdateIn,
)
from .service import (
    svc_add_recipients,
    svc_clear_recipients,
    svc_create_order,
    svc_delete_recipient,
    svc_expire_order,
    svc_list_orders,
    svc_list_recipients,
    svc_mark_order_paid,
    svc_order_preview,
    svc_update_recipient,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/invitations",
    tags=["invitations"],
    dependencies=[Depends(get_current_user)],
)

# The gateway redirects a browser here with no cookies and no CSRF token, so it
# cannot live on the authenticated router above. It is safe to be public for the
# same reason /api/payment/callback is: the signature is verified before any
# write, and the only state it can reach is the order the transaction names.
public_router = APIRouter(prefix="/api/invitations", tags=["invitations"])


def _api_base(request: Request) -> str:
    if settings.api_base:
        return settings.api_base
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    return f"{proto}://{request.url.netloc}"


@router.get("/recipients", response_model=RecipientListOut)
async def list_recipients(
    ceremony_id: int = Query(..., ge=1),
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> RecipientListOut:
    return await svc_list_recipients(db, ceremony_id, current_user.id)


@router.post(
    "/recipients",
    response_model=RecipientBulkOut,
    status_code=201,
    dependencies=[Depends(require_csrf)],
)
async def add_recipients(
    payload: RecipientBulkIn,
    ceremony_id: int = Query(..., ge=1),
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> RecipientBulkOut:
    """Add a batch of guests. Partial success is the normal outcome — see the
    module docstring in `service.py`."""
    return await svc_add_recipients(db, ceremony_id, current_user.id, payload)


@router.patch(
    "/recipients",
    response_model=RecipientOut,
    dependencies=[Depends(require_csrf)],
)
async def update_recipient(
    payload: RecipientUpdateIn,
    id: int = Query(..., ge=1),
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> RecipientOut:
    return await svc_update_recipient(db, id, current_user.id, payload)


@router.delete(
    "/recipients",
    response_model=RecipientDeleteOut,
    dependencies=[Depends(require_csrf)],
)
async def delete_recipient(
    id: int = Query(..., ge=1),
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> RecipientDeleteOut:
    return await svc_delete_recipient(db, id, current_user.id)


@router.delete(
    "/recipients/all",
    response_model=RecipientDeleteOut,
    dependencies=[Depends(require_csrf)],
)
async def clear_recipients(
    ceremony_id: int = Query(..., ge=1),
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> RecipientDeleteOut:
    return await svc_clear_recipients(db, ceremony_id, current_user.id)


# ─────────────── Dispatch: order the send (ADR 0035) ───────────────


@router.get("/order/preview", response_model=OrderPreviewOut)
async def order_preview(
    ceremony_id: int = Query(..., ge=1),
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> OrderPreviewOut:
    """The message the host must approve, plus the catalogue and their credit.

    The preview renders with the longest name actually on this ceremony's list,
    so the length the host is shown is the worst one they will pay for. It also
    carries the exact total the order will charge — a flat per-recipient fee
    times the pending count — so there is nothing left for the host to quote.
    """
    return await svc_order_preview(db, ceremony_id, current_user.id)


@router.post(
    "/order",
    response_model=OrderCreateOut,
    status_code=201,
    dependencies=[Depends(require_csrf)],
)
async def create_order(
    request: Request,
    payload: OrderCreateIn,
    ceremony_id: int = Query(..., ge=1),
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> OrderCreateOut:
    """Snapshot the approved text, take the selection, and hand back a pay URL."""
    return await svc_create_order(
        db,
        ceremony_id,
        current_user.id,
        payload,
        api_base=_api_base(request),
        return_origin=resolve_return_origin(request),
    )


@router.get("/orders", response_model=OrderListOut)
async def list_orders(
    ceremony_id: int = Query(..., ge=1),
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> OrderListOut:
    """Past sends, remaining credit, and how far the current send has got."""
    return await svc_list_orders(db, ceremony_id, current_user.id)


@public_router.get("/payment_return", response_class=RedirectResponse)
async def invitation_payment_return(
    request: Request,
    Authority: str = Query(..., min_length=4, max_length=255),
    Status: str = Query(..., pattern=r"^(OK|NOK)$"),
    Signature: str = Query(..., min_length=8, max_length=256),
    db: AsyncSession = Depends(get_db_session),
) -> RedirectResponse:
    """Public — the gateway sends the host's browser back here after paying.

    Mirrors the ceremony module's ``/setup_payment_return``: verify through the
    payment facade first, then act. A failed or misrouted callback releases the
    order's recipients immediately rather than leaving them queued until the
    TTL sweep — the host is standing in front of the screen and will retry now.
    """
    from operations.payment.client import PaymentClient

    api_base = _api_base(request)
    client = PaymentClient(api_base=api_base)
    callback = await client.process_callback(
        db, authority=Authority, callback_status=Status, signature=Signature
    )
    return_origin = await client.get_return_origin(db, callback.payment_transaction_id)
    fe = frontend_base(return_origin)

    if callback.purpose != "invitation" or callback.ceremony_id is None:
        logger.error(
            "invitation payment_return received non-invitation callback: purpose=%s tx=%s",
            callback.purpose,
            callback.payment_transaction_id,
        )
        return RedirectResponse(url=f"{fe}/ceremonies?invite=failed", status_code=303)

    ceremony_id = int(callback.ceremony_id)

    # Back to the guest list, not to the purchase screen the host left: that
    # page carries the dispatch summary and a per-guest tick, so it is the one
    # that answers what the payment bought. The purchase screen answers nothing
    # once the purchase is made.
    if callback.status == "verified":
        await svc_mark_order_paid(db, int(callback.payment_transaction_id))
        return RedirectResponse(
            url=f"{fe}/ceremonies/{ceremony_id}/invite?invite=paid", status_code=303
        )

    await svc_expire_order(db, int(callback.payment_transaction_id))
    qcode = f"&code={callback.code}" if callback.code else ""
    return RedirectResponse(
        url=f"{fe}/ceremonies/{ceremony_id}/invite?invite=failed{qcode}", status_code=303
    )
