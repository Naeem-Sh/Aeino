"""Notification service — template rendering + SMS dispatch + log persistence.

Public entry points used by other modules:

  - svc_dispatch_gift_paid(db, gift_id)
        Called inline from gift router's /return endpoint after a successful
        payment verify. Sends 3 SMS (payer, host, honoree-if-proxy) and writes
        3 Notification log rows. Failures are logged but do NOT raise.

  - svc_dispatch_gift_failed_bg(gift_row)
        Fire-and-forget wrapper for the payment-failed event. Sends ONE SMS
        to the payer (not host/honoree — one payment = one failure notice).

  - svc_dispatch_gift_refunded_bg(gift_row)
        Fire-and-forget wrapper for the admin-refund event. Sends ONE SMS
        to the payer.

  - svc_dispatch_settlement_paid_bg(settlement_row) /
    svc_dispatch_settlement_failed_bg(settlement_row)
        Fire-and-forget wrappers for the admin settlement mark-paid / mark-failed
        events. Send ONE SMS to the host plus an Expo push supplement.

  - svc_deliver_invitation_in_app(db, ceremony_id, phone, body)
        Called from the invitation dispatch job beside the SMS send. Writes an
        `in_app` Notification for the guest when that phone owns an account, so
        the invitation also lands in their inbox (ADR 0038). Returns the user id
        or None.

  - svc_list_inbox / svc_inbox_unread_count / svc_mark_inbox_read /
    svc_mark_all_inbox_read
        The reader's side of the same table — «دعوت‌نامه‌ها و پیام‌ها».

Message bodies are admin-owned: only MessageTemplate rows (managed from the
admin panel) and the hard-coded FALLBACK_TEMPLATES feed the renderer. Hosts
and guests cannot supply message text anywhere in the system.
"""

import logging
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from settings import settings

from .client import NotificationClient
from .crud import (
    crud_ceremony_owned_by,
    crud_count_inbox,
    crud_count_unread,
    crud_create_notification,
    crud_get_ceremony_render_context,
    crud_get_inbox_message,
    crud_get_template,
    crud_list_inbox,
    crud_mark_all_read,
    crud_mark_notification_failed,
    crud_mark_notification_sent,
    crud_mark_read,
    crud_unread_in_app_messages,
)
from .schema import InboxListOut, InboxMarkReadOut, InboxMessageOut, InboxUnreadOut
from .templates import (
    ALL_LIFECYCLE_TRIGGERS,
    FALLBACK_TEMPLATES,
    TRIGGER_CEREMONY_PUBLISHED_HOST,
    TRIGGER_GIFT_FAILED_PAYER,
    TRIGGER_GIFT_REFUNDED_PAYER,
    TRIGGER_HONOREE,
    TRIGGER_HOST,
    TRIGGER_INVITATION_GUEST,
    TRIGGER_PAYER,
    TRIGGER_SETTLEMENT_FAILED_HOST,
    TRIGGER_SETTLEMENT_PAID_HOST,
    TYPE_SPECIFIC_TEMPLATES,
)

logger = logging.getLogger(__name__)


# ─────────────── Template resolution (cascade) ───────────────


async def _resolve_template_body(
    db: AsyncSession,
    *,
    ceremony_type_id: int | None,
    trigger_code: str,
) -> str:
    """Walk the cascade to find the best-matching body for this trigger.

    Order:
      1. MessageTemplate(ceremony_type_id, trigger_code)
      2. MessageTemplate(NULL ceremony_type_id, trigger_code)
      3. FALLBACK_TEMPLATES[trigger_code] from templates.py

    Every layer is admin-owned — there is no per-ceremony host override.
    """
    # 1. ceremony-type-specific template
    if ceremony_type_id is not None:
        row = await crud_get_template(
            db, ceremony_type_id=ceremony_type_id, trigger_code=trigger_code
        )
        if row is not None:
            return str(row["body"])

    # 2. generic template
    row = await crud_get_template(db, ceremony_type_id=None, trigger_code=trigger_code)
    if row is not None:
        return str(row["body"])

    # 3. last-resort fallback
    return FALLBACK_TEMPLATES.get(trigger_code, "")


def _render_body(template: str, ctx: dict[str, Any]) -> str:
    """Substitute placeholders. Unknown keys render as ``{?key?}`` + warning log.

    Never raises — failures degrade to ugly-but-readable text rather than 500.
    """
    try:
        return template.format_map(_SafeDict(ctx))
    except Exception as err:
        logger.warning("Failed to render SMS template (%s): %s", err, template[:80])
        return template


class _SafeDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        logger.warning("SMS template references unknown placeholder: %s", key)
        return "{?" + key + "?}"


# ─────────────── Expo push notification ───────────────


async def _send_expo_push(
    token: str,
    title: str,
    body: str,
    data: dict[str, Any] | None = None,
) -> None:
    """Fire-and-forget push to Expo's push gateway.

    Never raises — a failed push must not block the gift flow.
    Validates the ExponentPushToken prefix before hitting the network.
    """
    if not token or not token.startswith("ExponentPushToken"):
        return
    payload: dict[str, Any] = {"to": token, "title": title, "body": body}
    if data:
        payload["data"] = data
    try:
        async with httpx.AsyncClient(timeout=settings.expo_push_timeout_seconds) as client:
            await client.post(
                "https://exp.host/--/api/v2/push/send",
                json=payload,
                headers={"Accept": "application/json", "Content-Type": "application/json"},
            )
    except Exception as err:
        logger.warning("Expo push failed (token=%.20s...): %s", token, err)


# ─────────────── Amount formatting ───────────────

# Persian digits plus the Persian thousands separator (U+066C ٬), matching what
# formatToman() renders in the app — an SMS and the dashboard must show the same
# number in the same script. Persian bodies are UCS-2 encoded either way, so
# Persian digits cost no extra SMS segment.
_LATIN_TO_PERSIAN_DIGITS = str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")


def _fa_amount(amount_toman: int) -> str:
    """Group by thousands, then render in Persian digits."""
    return f"{amount_toman:,}".translate(_LATIN_TO_PERSIAN_DIGITS)


# ─────────────── Build render context for a single gift ───────────────


async def _build_render_context(
    db: AsyncSession, *, gift_row: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (ceremony_context, render_context) — re-used across all 3 dispatches."""
    ceremony = await crud_get_ceremony_render_context(db, int(gift_row["ceremony_id"]))
    if ceremony is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)

    # Convert Rials → Tomans (1/10) for the user-facing display. SMS bodies
    # always show Tomans because that's what Iranians understand at a glance.
    amount_toman = int(gift_row["amount"]) // 10

    render_ctx: dict[str, Any] = {
        "host_name": ceremony["host_full_name"] or "",
        "ceremony_title": ceremony["ceremony_title"] or "",
        "short_code": ceremony["short_code"] or "",
        "amount_toman": _fa_amount(amount_toman),
        "payer_name": gift_row.get("payer_name") or "",
        "honoree_name": gift_row.get("honoree_name") or "",
        "aeino_url": settings.frontend_base_url.rstrip("/"),
    }

    ceremony_ctx: dict[str, Any] = dict(ceremony)
    return ceremony_ctx, render_ctx


# ─────────────── Dispatch all 3 SMS for one paid gift ───────────────


async def svc_dispatch_gift_paid_bg(gift_row: dict[str, Any]) -> None:
    """Fire-and-forget wrapper that opens its own DB session.

    Call with ``asyncio.ensure_future`` so the gateway-return redirect is sent
    to the browser immediately, without waiting for SMS sends to complete or
    fail.  Using a fresh session isolates any SMS-layer exception from the
    gift-payment transaction.
    """
    from database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        try:
            await svc_dispatch_gift_paid(session, gift_row)
            await session.commit()
        except Exception as err:
            await session.rollback()
            logger.exception(
                "Background gift-paid dispatch failed for gift %s: %s",
                gift_row.get("id"),
                err,
            )


async def svc_dispatch_gift_failed_bg(gift_row: dict[str, Any]) -> None:
    """Fire-and-forget: send one SMS to the payer after a payment failure.

    Use ``asyncio.ensure_future`` so the gateway redirect is not blocked.
    Opens its own DB session — any SMS error cannot roll back the gift row.
    """
    from database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        try:
            await _svc_dispatch_payer_sms(
                session, gift_row=gift_row, trigger_code=TRIGGER_GIFT_FAILED_PAYER
            )
            await session.commit()
        except Exception as err:
            await session.rollback()
            logger.exception(
                "Background gift-failed dispatch failed for gift %s: %s",
                gift_row.get("id"),
                err,
            )


async def svc_dispatch_gift_refunded_bg(gift_row: dict[str, Any]) -> None:
    """Fire-and-forget: send one SMS to the payer after an admin refund.

    Use ``asyncio.ensure_future`` — the admin API response must not wait for
    the SMS provider. Opens its own DB session for isolation.
    """
    from database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        try:
            await _svc_dispatch_payer_sms(
                session, gift_row=gift_row, trigger_code=TRIGGER_GIFT_REFUNDED_PAYER
            )
            await session.commit()
        except Exception as err:
            await session.rollback()
            logger.exception(
                "Background gift-refunded dispatch failed for gift %s: %s",
                gift_row.get("id"),
                err,
            )


async def _svc_dispatch_payer_sms(
    db: AsyncSession,
    *,
    gift_row: dict[str, Any],
    trigger_code: str,
) -> None:
    """Send one SMS to the payer and write a Notification log row.

    Shared by the failed and refunded dispatch paths. Any error is logged
    in the Notification row but never re-raised (degraded experience over 500).
    """
    try:
        ceremony, ctx = await _build_render_context(db, gift_row=gift_row)
    except Exception as err:
        logger.exception(
            "Could not build render context for gift %s (trigger=%s): %s",
            gift_row.get("id"),
            trigger_code,
            err,
        )
        return

    payer_phone = str(gift_row.get("payer_phone") or "")
    if not payer_phone:
        logger.info(
            "Skipping %s SMS for gift %s — payer has no phone", trigger_code, gift_row.get("id")
        )
        return

    ceremony_id = int(gift_row["ceremony_id"])
    gift_id = int(gift_row["id"])
    ceremony_type_id = ceremony.get("ceremony_type_id")
    recipient_user_id = gift_row.get("payer_user_id")
    client = NotificationClient()

    try:
        await _dispatch_single(
            db,
            client=client,
            ceremony_id=ceremony_id,
            ceremony_type_id=ceremony_type_id,
            gift_id=gift_id,
            trigger_code=trigger_code,
            phone=payer_phone,
            recipient_user_id=int(recipient_user_id) if recipient_user_id is not None else None,
            ctx=ctx,
        )
    except Exception as err:
        logger.exception(
            "Unhandled error in _dispatch_single (trigger=%s gift=%s): %s",
            trigger_code,
            gift_id,
            err,
        )


async def svc_dispatch_gift_paid(db: AsyncSession, gift_row: dict[str, Any]) -> None:
    """Dispatch the SMS receipts triggered by gift.paid.

    ``gift_row`` must contain: id, ceremony_id, payer_user_id, amount,
    payer_name (joined from User), honoree_name, honoree_phone, is_proxy_gift,
    payer_phone (joined from User).

    Each SMS gets its own Notification row. Provider failures are logged in
    the row (status='failed') but never raise — a missed SMS must not roll
    back the gift transition.
    """
    try:
        ceremony, ctx = await _build_render_context(db, gift_row=gift_row)
    except Exception as err:
        logger.exception("Could not build render context for gift %s: %s", gift_row.get("id"), err)
        return

    client = NotificationClient()
    ceremony_id = int(gift_row["ceremony_id"])
    gift_id = int(gift_row["id"])
    ceremony_type_id = ceremony.get("ceremony_type_id")

    # The host must never be able to tell a proxy gift from a direct one, so
    # their SMS renders {payer_name} as the honoree — the person the gift is
    # credited to. Payer and honoree SMS keep the real payer name.
    host_ctx: dict[str, Any] = {**ctx, "payer_name": ctx.get("honoree_name") or ""}

    targets: list[tuple[str, str, int | None]] = []
    payer_phone = str(gift_row.get("payer_phone") or "")
    host_phone = str(ceremony.get("host_phone") or "")
    honoree_phone = str(gift_row.get("honoree_phone") or "")

    if payer_phone:
        targets.append((TRIGGER_PAYER, payer_phone, int(gift_row["payer_user_id"])))
    if host_phone:
        targets.append((TRIGGER_HOST, host_phone, int(ceremony["host_user_id"])))
    if bool(gift_row.get("is_proxy_gift")) and honoree_phone:
        targets.append((TRIGGER_HONOREE, honoree_phone, None))

    for trigger_code, phone, recipient_user_id in targets:
        try:
            await _dispatch_single(
                db,
                client=client,
                ceremony_id=ceremony_id,
                ceremony_type_id=ceremony_type_id,
                gift_id=gift_id,
                trigger_code=trigger_code,
                phone=phone,
                recipient_user_id=recipient_user_id,
                ctx=host_ctx if trigger_code == TRIGGER_HOST else ctx,
            )
        except Exception as err:
            logger.exception(
                "Unhandled error in _dispatch_single (trigger=%s gift=%s): %s",
                trigger_code,
                gift_id,
                err,
            )

    # Push notification to host — supplement (not replace) SMS
    host_user_id = int(ceremony.get("host_user_id") or 0)
    if host_user_id:
        from operations.auth.models import User

        push_row = (
            await db.execute(select(User.expo_push_token).where(User.id == host_user_id))
        ).first()
        host_token = str(push_row[0]) if push_row and push_row[0] else ""
        if host_token:
            giver = host_ctx.get("payer_name") or "مهمان"
            amount = ctx.get("amount_toman") or ""
            await _send_expo_push(
                host_token,
                title="هدیه دریافت شد",
                body=f"{giver} — {amount} تومان",
                data={"ceremony_id": ceremony_id},
            )


async def _dispatch_single(
    db: AsyncSession,
    *,
    client: "NotificationClient",
    ceremony_id: int,
    ceremony_type_id: int | None,
    gift_id: int,
    trigger_code: str,
    phone: str,
    recipient_user_id: int | None,
    ctx: dict[str, Any],
) -> None:
    template = await _resolve_template_body(
        db,
        ceremony_type_id=ceremony_type_id,
        trigger_code=trigger_code,
    )
    body = _render_body(template, ctx)

    notification_id = await crud_create_notification(
        db,
        {
            "recipient_user_id": recipient_user_id,
            "recipient_phone": phone,
            "gift_id": gift_id,
            "ceremony_id": ceremony_id,
            "trigger_code": trigger_code,
            "channel": "sms",
            "body": body,
            "status": "pending",
        },
    )

    try:
        provider_ref = await client.send_text(phone=phone, body=body)
        await crud_mark_notification_sent(db, notification_id, provider_ref)
    except Exception as err:
        logger.warning(
            "SMS dispatch failed (notification=%s trigger=%s phone=%s): %s",
            notification_id,
            trigger_code,
            phone[:6] + "***",
            err,
        )
        # current_attempts=0 on first dispatch — backoff + max loaded from defaults.
        await crud_mark_notification_failed(db, notification_id, str(err), current_attempts=0)


# ─────────────── Settlement status dispatch (SMS + push to host) ───────────────


async def svc_dispatch_settlement_paid_bg(settlement_row: dict[str, Any]) -> None:
    """Fire-and-forget: notify the host that their withdrawal was paid.

    Call with ``asyncio.ensure_future`` so the admin mark-paid response is not
    blocked by the SMS provider. Opens its own DB session for isolation.
    """
    await _svc_dispatch_settlement_status_bg(settlement_row, TRIGGER_SETTLEMENT_PAID_HOST)


async def svc_dispatch_settlement_failed_bg(settlement_row: dict[str, Any]) -> None:
    """Fire-and-forget: notify the host that their withdrawal request failed."""
    await _svc_dispatch_settlement_status_bg(settlement_row, TRIGGER_SETTLEMENT_FAILED_HOST)


async def _svc_dispatch_settlement_status_bg(
    settlement_row: dict[str, Any], trigger_code: str
) -> None:
    """Shared own-session wrapper for the two settlement dispatch entry points."""
    from database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        try:
            await _svc_dispatch_settlement_host_sms(
                session, settlement_row=settlement_row, trigger_code=trigger_code
            )
            await session.commit()
        except Exception as err:
            await session.rollback()
            logger.exception(
                "Background settlement dispatch failed for settlement %s (trigger=%s): %s",
                settlement_row.get("id"),
                trigger_code,
                err,
            )


async def _svc_dispatch_settlement_host_sms(
    db: AsyncSession,
    *,
    settlement_row: dict[str, Any],
    trigger_code: str,
) -> None:
    """Render + send one SMS to the host (plus a best-effort push), logging a
    Notification row.

    ``settlement_row`` must contain: id, host_user_id, ceremony_id (may be None
    for wallet-level withdrawals), amount (Rials) and — for the failed trigger —
    failure_reason. ``amount`` and ``failure_reason`` are read from the passed
    snapshot rather than re-queried, because they belong to the caller's
    still-uncommitted transaction and a fresh session would not see them yet.

    Never raises — a missed host notification must not roll back the payout.
    """
    host_user_id = int(settlement_row["host_user_id"])
    ceremony_id = settlement_row.get("ceremony_id")
    amount_toman = int(settlement_row["amount"]) // 10

    # Resolve host contact + ceremony context. A ceremony-scoped settlement (the
    # only shape the current host flow produces) yields host name/phone + title +
    # type in one query. Wallet-level settlements (ceremony_id is None — legacy /
    # unreachable in the current flow) fall back to the host's User row.
    host_phone = ""
    host_name = ""
    ceremony_title = ""
    ceremony_type_id: int | None = None
    if ceremony_id is not None:
        ceremony = await crud_get_ceremony_render_context(db, int(ceremony_id))
        if ceremony is not None:
            host_phone = str(ceremony.get("host_phone") or "")
            host_name = str(ceremony.get("host_full_name") or "")
            ceremony_title = str(ceremony.get("ceremony_title") or "")
            ceremony_type_id = ceremony.get("ceremony_type_id")
    if not host_phone:
        from operations.auth.models import User

        row = (
            (await db.execute(select(User.full_name, User.phone).where(User.id == host_user_id)))
            .mappings()
            .first()
        )
        if row is not None:
            host_phone = str(row["phone"] or "")
            host_name = host_name or str(row["full_name"] or "")

    if not host_phone:
        logger.info(
            "Skipping %s SMS for settlement %s — host has no phone",
            trigger_code,
            settlement_row.get("id"),
        )
        return

    ctx: dict[str, Any] = {
        "host_name": host_name,
        "ceremony_title": ceremony_title,
        "amount_toman": _fa_amount(amount_toman),
        "failure_reason": str(settlement_row.get("failure_reason") or ""),
        "aeino_url": settings.frontend_base_url.rstrip("/"),
    }

    # Settlement messages use the ceremony-lifecycle cascade (type-specific
    # template > generic template > python fallback). Hosts cannot override them
    # per-ceremony — they are admin/product copy, not host-editable.
    body = await _render_lifecycle_body(
        db, trigger_code=trigger_code, ceremony_type_id=ceremony_type_id, ctx=ctx
    )

    notification_id = await crud_create_notification(
        db,
        {
            "recipient_user_id": host_user_id,
            "recipient_phone": host_phone,
            "gift_id": None,
            "ceremony_id": ceremony_id,
            "trigger_code": trigger_code,
            "channel": "sms",
            "body": body,
            "status": "pending",
        },
    )

    client = NotificationClient()
    try:
        provider_ref = await client.send_text(phone=host_phone, body=body)
        await crud_mark_notification_sent(db, notification_id, provider_ref)
    except Exception as err:
        logger.warning(
            "SMS dispatch failed (notification=%s trigger=%s): %s",
            notification_id,
            trigger_code,
            err,
        )
        await crud_mark_notification_failed(db, notification_id, str(err), current_attempts=0)

    # Push supplement to the host's app — same pattern as the gift-paid path.
    await _push_settlement_status_to_host(
        db,
        host_user_id=host_user_id,
        trigger_code=trigger_code,
        amount_toman=ctx["amount_toman"],
        ceremony_id=ceremony_id,
    )


async def _push_settlement_status_to_host(
    db: AsyncSession,
    *,
    host_user_id: int,
    trigger_code: str,
    amount_toman: str,
    ceremony_id: int | None,
) -> None:
    """Send an Expo push to the host supplementing the settlement SMS.

    Never raises — ``_send_expo_push`` already swallows provider errors, and a
    missing token short-circuits before the network.
    """
    from operations.auth.models import User

    push_row = (
        await db.execute(select(User.expo_push_token).where(User.id == host_user_id))
    ).first()
    token = str(push_row[0]) if push_row and push_row[0] else ""
    if not token:
        return

    if trigger_code == TRIGGER_SETTLEMENT_PAID_HOST:
        title = "تسویه انجام شد"
        body = f"{amount_toman} تومان به حساب شما واریز شد"
    else:
        title = "تسویه ناموفق"
        body = "درخواست تسویه شما ناموفق بود — جزئیات را در اپلیکیشن ببینید"

    data: dict[str, Any] = {"type": trigger_code}
    if ceremony_id is not None:
        data["ceremony_id"] = int(ceremony_id)
    await _send_expo_push(token, title, body, data=data)


# ─────────────── Lifecycle messages ───────────────


def _split_family_name(full_name: str | None) -> str:
    """Best-effort extraction of family name from a Persian full name.

    Persian names are typically ``<given> <family>``; we take the last
    whitespace-separated token. Falls back to the whole string if there's
    only one word, and to empty string if the input is empty.
    """
    s = (full_name or "").strip()
    if not s:
        return ""
    parts = s.split()
    return parts[-1] if parts else s


def _host_honorific(_user_row: dict[str, Any] | None) -> str:
    """Honorific prefix used in the registration_start template.

    The schema does not track gender today, so we render the bilingual
    fallback the spec defines: «جناب آقای/سرکار خانم». The template body
    interpolates this as a single token via the ``{host_honorific}``
    placeholder so admins editing the message in the panel see a sensible
    default they can shorten if/when a gender field lands.
    """
    return "جناب آقای/سرکار خانم"


def _build_ceremony_url(short_code: str | None) -> str:
    """Build the public guest link for a ceremony.

    ``/ceremony/<short_code>`` is the only address that actually opens a
    ceremony: it is the single public ceremony route the SPA declares, and the
    lookup behind it (:func:`crud_get_ceremony_by_short_code`) matches on
    ``short_code`` — a slug resolves nowhere, in the router or in the CRUD.

    This used to build ``/c/<slug>``, a route that has never existed, so the
    link in the publish SMS and in the post-publish card dropped every guest on
    the SPA's catch-all redirect to the landing page. The ``/join?code=``
    fallback was no better: ``/join`` renders an empty code form and ignores
    the query string entirely. Both shapes are gone — there is one link shape
    now, the same one the dashboard's QR modal encodes.
    """
    base = settings.frontend_base_url.rstrip("/")
    if not short_code:
        return base
    return f"{base}/ceremony/{short_code}"


async def _render_lifecycle_body(
    db: AsyncSession,
    *,
    trigger_code: str,
    ceremony_type_id: int | None,
    ctx: dict[str, Any],
) -> str:
    """Resolve + render a lifecycle (non-gift) message body.

    Cascade is the same as the gift-paid path, minus the per-ceremony
    custom-message layer (hosts cannot override these — they're product
    copy, admin-only).
    """
    if ceremony_type_id is not None:
        row = await crud_get_template(
            db, ceremony_type_id=ceremony_type_id, trigger_code=trigger_code
        )
        if row is not None:
            return _render_body(str(row["body"]), ctx)
    row = await crud_get_template(db, ceremony_type_id=None, trigger_code=trigger_code)
    if row is not None:
        return _render_body(str(row["body"]), ctx)
    return _render_body(FALLBACK_TEMPLATES.get(trigger_code, ""), ctx)


async def svc_render_lifecycle_message(
    db: AsyncSession,
    *,
    trigger_code: str,
    user_id: int,
    ceremony_id: int | None = None,
) -> dict[str, Any]:
    """Render a lifecycle message for the host UI.

    Used by ``GET /api/notifications/rendered-message`` to fetch the
    admin-editable banner / modal / prompt text the wizard and the post-
    publication screen display. The caller MUST own the ceremony (when
    one is supplied); the registration_start trigger is per-user and does
    not require a ceremony id.
    """
    if trigger_code not in ALL_LIFECYCLE_TRIGGERS:
        raise app_error(400, ErrorCode.NOTIFICATION_INVALID_TRIGGER, trigger=trigger_code)

    # Resolve user context.
    from operations.auth.models import User

    user_row = (
        (await db.execute(select(User.id, User.full_name).where(User.id == user_id)))
        .mappings()
        .first()
    )
    host_name = str(user_row["full_name"]) if user_row and user_row["full_name"] else ""

    ceremony_type_id: int | None = None
    ctx: dict[str, Any] = {
        "host_name": host_name,
        "host_honorific": _host_honorific(dict(user_row) if user_row else None),
        "ceremony_title": "",
        "short_code": "",
        "ceremony_url": settings.frontend_base_url.rstrip("/"),
        "deceased_family_name": "",
        "couple_names": "",
    }

    if ceremony_id is not None:
        if not await crud_ceremony_owned_by(db, ceremony_id, user_id):
            raise app_error(403, ErrorCode.GIFT_FORBIDDEN)
        ceremony = await crud_get_ceremony_render_context(db, ceremony_id)
        if ceremony is None:
            raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
        ceremony_type_id = ceremony.get("ceremony_type_id")
        ctx["ceremony_title"] = ceremony.get("ceremony_title") or ""
        ctx["short_code"] = ceremony.get("short_code") or ""
        # The link needs nothing but the short_code, so it is built here rather
        # than inside the beneficiary lookup below — a ceremony whose row that
        # query misses still gets a working link instead of a bare base URL.
        ctx["ceremony_url"] = _build_ceremony_url(ctx["short_code"])
        # Re-read beneficiary fields (not on the cached render row).
        from operations.ceremony.models import Ceremony

        cer_row = (
            (
                await db.execute(
                    select(
                        Ceremony.beneficiary_primary_name,
                        Ceremony.beneficiary_secondary_name,
                    ).where(Ceremony.id == ceremony_id)
                )
            )
            .mappings()
            .first()
        )
        if cer_row is not None:
            ctx["deceased_family_name"] = _split_family_name(cer_row["beneficiary_primary_name"])
            primary = (cer_row["beneficiary_primary_name"] or "").strip()
            secondary = (cer_row["beneficiary_secondary_name"] or "").strip()
            ctx["couple_names"] = f"{primary} و {secondary}" if secondary else primary

    body = await _render_lifecycle_body(
        db,
        trigger_code=trigger_code,
        ceremony_type_id=ceremony_type_id,
        ctx=ctx,
    )
    return {
        "trigger_code": trigger_code,
        "ceremony_id": ceremony_id,
        "body": body,
    }


async def svc_dispatch_ceremony_published(db: AsyncSession, *, ceremony_id: int) -> None:
    """Send the SMS portion of ``ceremony.published.host`` to the host.

    Fire-and-log — failures are recorded on the Notification row but never
    raise, so a downed SMS gateway can't roll back the publish transition.
    The in-app rendering is fetched separately by the FE via
    ``GET /api/notifications/rendered-message``.
    """
    ceremony = await crud_get_ceremony_render_context(db, ceremony_id)
    if ceremony is None:
        logger.warning("Cannot dispatch published SMS for missing ceremony %s", ceremony_id)
        return

    host_phone = str(ceremony.get("host_phone") or "")
    if not host_phone:
        logger.info("Skipping published SMS for ceremony %s — host has no phone", ceremony_id)
        return

    # Reuse the lifecycle renderer so the SMS body and the in-app text
    # come from the same template + the same admin override.
    rendered = await svc_render_lifecycle_message(
        db,
        trigger_code=TRIGGER_CEREMONY_PUBLISHED_HOST,
        user_id=int(ceremony["host_user_id"]),
        ceremony_id=ceremony_id,
    )
    body = rendered["body"]

    notification_id = await crud_create_notification(
        db,
        {
            "recipient_user_id": int(ceremony["host_user_id"]),
            "recipient_phone": host_phone,
            "gift_id": None,
            "ceremony_id": ceremony_id,
            "trigger_code": TRIGGER_CEREMONY_PUBLISHED_HOST,
            "channel": "sms",
            "body": body,
            "status": "pending",
        },
    )

    client = NotificationClient()
    try:
        provider_ref = await client.send_text(phone=host_phone, body=body)
        await crud_mark_notification_sent(db, notification_id, provider_ref)
    except Exception as err:
        logger.warning(
            "SMS dispatch failed (notification=%s trigger=%s): %s",
            notification_id,
            TRIGGER_CEREMONY_PUBLISHED_HOST,
            err,
        )
        await crud_mark_notification_failed(db, notification_id, str(err))


# ─────────────── Seed: default MessageTemplate rows ───────────────


async def svc_seed_default_templates(db: AsyncSession) -> int:
    """Insert the fallback + type-specific templates if they don't exist yet.

    Called from migrate.py after ceremony_types are seeded.
    Returns the number of rows actually inserted.
    """
    from sqlalchemy import select

    from operations.ceremony.models import CeremonyType

    from .crud import crud_insert_template

    # Build a code → id map for ceremony types.
    rows = (await db.execute(select(CeremonyType.id, CeremonyType.code))).all()
    code_to_id: dict[str, int] = {str(c): int(i) for i, c in rows}

    inserted = 0
    # Generic templates (NULL ceremony_type_id)
    for trigger_code, body in FALLBACK_TEMPLATES.items():
        existing = await crud_get_template(db, ceremony_type_id=None, trigger_code=trigger_code)
        if existing is None:
            await crud_insert_template(
                db,
                {
                    "ceremony_type_id": None,
                    "trigger_code": trigger_code,
                    "body_fa": body,
                    "is_active": True,
                },
            )
            inserted += 1

    # Type-specific templates
    for (type_code, trigger_code), body in TYPE_SPECIFIC_TEMPLATES.items():
        ceremony_type_id = code_to_id.get(type_code)
        if ceremony_type_id is None:
            continue  # Ceremony type not seeded — skip; will be seeded on next deploy.
        existing = await crud_get_template(
            db, ceremony_type_id=ceremony_type_id, trigger_code=trigger_code
        )
        if existing is None:
            await crud_insert_template(
                db,
                {
                    "ceremony_type_id": ceremony_type_id,
                    "trigger_code": trigger_code,
                    "body_fa": body,
                    "is_active": True,
                },
            )
            inserted += 1

    return inserted


# ─────────────── Guest invitation (ADR 0035) ───────────────


async def svc_render_invitation_body(
    db: AsyncSession,
    *,
    ceremony_id: int,
    guest_name: str,
) -> tuple[str, int | None]:
    """Render the guest-invitation body for one ceremony.

    Returns ``(body, template_ceremony_type_id)`` — the second value says which
    cascade layer answered (``None`` = the generic template or the fallback),
    which is what support needs when a host asks why their ترحیم got the wedding
    wording.

    Called twice per order and deliberately so: once when the host reviews and
    approves the text, and never again at dispatch — the approved body is
    snapshotted on the order and only ``{guest_name}`` is substituted per
    recipient after that (ADR 0035 §3).
    """
    ceremony = await crud_get_ceremony_render_context(db, ceremony_id)
    if ceremony is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)

    short_code = ceremony.get("short_code") or ""
    ctx: dict[str, Any] = {
        "guest_name": guest_name,
        "ceremony_title": ceremony.get("ceremony_title") or "",
        "host_name": ceremony.get("host_full_name") or "",
        "short_code": short_code,
        "ceremony_url": _build_ceremony_url(short_code),
    }

    ceremony_type_id = ceremony.get("ceremony_type_id")
    if ceremony_type_id is not None:
        row = await crud_get_template(
            db, ceremony_type_id=int(ceremony_type_id), trigger_code=TRIGGER_INVITATION_GUEST
        )
        if row is not None:
            return _render_body(str(row["body"]), ctx), int(ceremony_type_id)

    row = await crud_get_template(db, ceremony_type_id=None, trigger_code=TRIGGER_INVITATION_GUEST)
    if row is not None:
        return _render_body(str(row["body"]), ctx), None

    # No admin row at all — fall back to the type-specific shipped body before
    # the generic one, so a fresh install still sends the right tone.
    type_code = str(ceremony.get("ceremony_type_code") or "")
    shipped = TYPE_SPECIFIC_TEMPLATES.get((type_code, TRIGGER_INVITATION_GUEST))
    if shipped is None:
        shipped = FALLBACK_TEMPLATES.get(TRIGGER_INVITATION_GUEST, "")
    return _render_body(shipped, ctx), None


# ─────────────── Inbox — «دعوت‌نامه‌ها و پیام‌ها» (ADR 0038) ───────────────


async def svc_list_inbox(
    db: AsyncSession, *, user_id: int, page: int, page_size: int
) -> InboxListOut:
    """One page of everything ever addressed to this account.

    Both channels are listed together on purpose. From the reader's side an SMS
    they received and an invitation delivered inside the app are one thing —
    «پیام‌هایی که آیینو برایم فرستاده» — and splitting them into two tabs would
    ask the user to know which transport carried what, which they cannot.
    """
    rows = await crud_list_inbox(db, user_id, limit=page_size, offset=(page - 1) * page_size)
    return InboxListOut(
        items=[
            InboxMessageOut(
                id=int(r["id"]),
                trigger_code=str(r["trigger_code"]),
                channel=str(r["channel"]),
                body=str(r["body"]),
                read_at=r["read_at"],
                created_at=r["created_at"],
                ceremony_id=r["ceremony_id"],
                ceremony_title=r["ceremony_title"],
                ceremony_short_code=r["ceremony_short_code"],
                gift_id=r["gift_id"],
            )
            for r in rows
        ],
        total=await crud_count_inbox(db, user_id),
        unread=await crud_count_unread(db, user_id),
        page=page,
        page_size=page_size,
    )


async def svc_inbox_unread_count(db: AsyncSession, *, user_id: int) -> InboxUnreadOut:
    return InboxUnreadOut(unread=await crud_count_unread(db, user_id))


async def svc_mark_inbox_read(
    db: AsyncSession, *, user_id: int, notification_id: int
) -> InboxMarkReadOut:
    """Open one message.

    A message that is not this user's is a 404 rather than a 403 — the same
    answer as one that does not exist, so the endpoint cannot be walked to learn
    which notification ids are real.
    """
    row = await crud_get_inbox_message(db, notification_id, user_id)
    if row is None:
        raise app_error(404, ErrorCode.NOTIFICATION_MESSAGE_NOT_FOUND)

    marked = await crud_mark_read(db, notification_id, user_id, datetime.now(UTC))
    if marked:
        await _propagate_read_receipt(db, row)
    await db.commit()
    return InboxMarkReadOut(marked=marked, unread=await crud_count_unread(db, user_id))


async def svc_mark_all_inbox_read(db: AsyncSession, *, user_id: int) -> InboxMarkReadOut:
    """Open everything unread, with the same per-message side effects."""
    pending = await crud_unread_in_app_messages(db, user_id)
    marked = await crud_mark_all_read(db, user_id, datetime.now(UTC))
    for row in pending:
        await _propagate_read_receipt(db, row)
    await db.commit()
    return InboxMarkReadOut(marked=marked, unread=await crud_count_unread(db, user_id))


async def _propagate_read_receipt(db: AsyncSession, row: Any) -> None:
    """Tell the owning module that its message was opened.

    Only the guest invitation has a counterpart to update today: the host's list
    shows a per-guest read mark, and this is where it comes from. Everything
    else is one-way, so an unmapped trigger is a no-op rather than a branch to
    add later.

    Best-effort: the reader's own action must not fail because a host-side
    bookkeeping update did. The message is already stamped read by the time this
    runs, which is the part the reader can see.
    """
    if str(row["trigger_code"]) != TRIGGER_INVITATION_GUEST:
        return
    ceremony_id = row["ceremony_id"]
    if ceremony_id is None:
        return

    from operations.invitation.service import svc_mark_invitation_opened

    try:
        await svc_mark_invitation_opened(
            db, ceremony_id=int(ceremony_id), phone=str(row["recipient_phone"])
        )
    except Exception as err:  # pragma: no cover — defensive, see docstring
        logger.warning(
            "Could not propagate invitation read receipt (ceremony=%s): %s", ceremony_id, err
        )


async def svc_deliver_invitation_in_app(
    db: AsyncSession,
    *,
    ceremony_id: int,
    phone: str,
    body: str,
) -> int | None:
    """Put one guest invitation in the recipient's in-app inbox, if they have one.

    Returns the id of the account it was delivered to, or ``None`` when that
    phone belongs to no Aeino user — which is the common case and not a failure:
    the SMS is then the only copy, exactly as before ADR 0038.

    This *supplements* the SMS, it never replaces it. The host paid for a
    message per guest and the guest may never open the app, so suppressing the
    SMS for registered users would silently change what a credit buys.

    The row is written already ``sent``: nothing is dispatched anywhere: it is
    delivered the moment it exists, and the only state left to track is whether
    the recipient has opened it.
    """
    from operations.auth.models import User

    from .models import NOTIFICATION_CHANNEL_IN_APP, NOTIFICATION_STATUS_SENT

    row = (
        (await db.execute(select(User.id).where(User.phone == phone, User.is_active.is_(True))))
        .mappings()
        .first()
    )
    if row is None:
        return None

    user_id = int(row["id"])
    await crud_create_notification(
        db,
        {
            "recipient_user_id": user_id,
            "recipient_phone": phone,
            "ceremony_id": ceremony_id,
            "trigger_code": TRIGGER_INVITATION_GUEST,
            "channel": NOTIFICATION_CHANNEL_IN_APP,
            "body": body,
            "status": NOTIFICATION_STATUS_SENT,
            "sent_at": datetime.now(UTC),
        },
    )
    return user_id


async def svc_log_invitation_sms(
    db: AsyncSession,
    *,
    ceremony_id: int,
    phone: str,
    body: str,
    status: str,
    provider_ref: str | None = None,
    error: str | None = None,
) -> None:
    """Write the Notification log row for one invitation SMS.

    The invitation module owns the send and the retry (its retries burn the
    host's purchased credit, which no generic job should know about), but the
    log still lands in ``notifications`` so admin reporting and support see
    invitation traffic beside every other message.
    """
    notification_id = await crud_create_notification(
        db,
        {
            "recipient_phone": phone,
            "ceremony_id": ceremony_id,
            "trigger_code": TRIGGER_INVITATION_GUEST,
            "channel": "sms",
            "body": body,
        },
    )
    if status == "sent":
        await crud_mark_notification_sent(db, notification_id, provider_ref)
    else:
        # max_attempts=0 promotes the row straight to dead_letter: the generic
        # retry job must never pick an invitation up, because it would send
        # without consuming a credit.
        await crud_mark_notification_failed(
            db,
            notification_id,
            (error or "")[:500],
            current_attempts=0,
            max_attempts=0,
            backoff_base_seconds=0,
        )
