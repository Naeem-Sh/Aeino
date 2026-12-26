"""Business logic for the gift module.

Two flows:
  1. ``svc_initiate_gift`` — creates a Gift row (status=pending) + a
     PaymentTransaction via the PaymentClient facade. Returns the redirect URL
     so the frontend can hand the user off to the gateway.
  2. ``svc_handle_gateway_return`` — the gateway redirects the user's browser
     back to ``/api/gifts/return?Authority=&Status=&Signature=``. This is
     where the gift state transition happens and the 3 SMS receipts are fired.

The gift module never imports payment.crud / payment.service directly — only
PaymentClient. See ADR 0008.
"""

import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from net_utils import frontend_base
from operations.admin.audit.writer import record_admin_action
from operations.auth.consent import GiftHistoryConsent
from operations.auth.utils import normalize_phone
from operations.ceremony.crud import crud_get_ceremony
from operations.ceremony.gift_window import (
    assert_ceremony_accepts_gifts,
    assert_export_allowed,
    callback_is_within_grace,
    read_grace_minutes,
    stamp_window_if_first_gift,
)
from operations.payment.client import PaymentClient
from settings import settings

from .commission import svc_compute_commission, svc_get_commission_rule
from .crud import (
    crud_count_paid_direct_self_gifts,
    crud_create_gift,
    crud_get_ceremony_code_and_type,
    crud_get_ceremony_for_cash_gift,
    crud_get_ceremony_for_gift_initiate,
    crud_get_ceremony_gift_window,
    crud_get_gift_by_id,
    crud_get_gift_group_header,
    crud_get_gift_receipt,
    crud_get_user_for_gift_list,
    crud_get_user_full_name,
    crud_get_user_phone,
    crud_link_gift_to_user_by_phone,
    crud_list_gift_group_items,
    crud_list_gifts_by_payment_transaction,
    crud_list_gifts_for_host,
    crud_list_my_gifts,
    crud_mark_gifts_failed_by_payment_transaction,
    crud_mark_gifts_paid_by_payment_transaction,
    crud_set_payment_transaction,
)
from .schema import (
    CashGiftIn,
    CommissionRuleOut,
    GiftConfigOut,
    GiftDetailOut,
    GiftInitiateIn,
    GiftInitiateOut,
    GiftListItem,
    GiftListOut,
    GiftPaymentSummaryItem,
    GiftPaymentSummaryOut,
    GiftQuoteIn,
    GiftQuoteLine,
    GiftQuoteOut,
    GiftReceiptOut,
    MyGiftItem,
    MyGiftItemFull,
    MyGiftItemRedacted,
    MyGiftPageOut,
)

logger = logging.getLogger(__name__)


# ─────────────── system_setting fallbacks ───────────────


_DEFAULT_MIN_AMOUNT = 100_000  # 10,000 toman
_DEFAULT_MAX_AMOUNT = 1_000_000_000  # 100,000,000 toman
_DEFAULT_CONFIRMATION_MESSAGE = (
    "لطفاً پیش از پرداخت، از صحیح بودن مراسم انتخابی اطمینان حاصل کنید. "
    "این هدیه پس از پرداخت قابل بازگشت نیست."
)
# Guest confirmation screen copy. These mirror the _DEFAULTS seeds in
# admin/system_setting/service.py — keep both sides in sync when editing, they
# are the fallback for a DB that has not been seeded yet.
_DEFAULT_CONFIRMATION_INTRO = "پرداخت همیاری شما برای مراسم با اطلاعات زیر می‌باشد"
_DEFAULT_ACKNOWLEDGEMENT_TEXT = (
    "اطلاعات مراسم را خواندم و با آگاهی کامل از مقررات {disclaimer} آیینو صحت آن را تایید می‌کنم"
)
_DEFAULT_DISCLAIMER_TEXT = (
    "آیینو صرفاً بستری برای انتقال وجه همیاری میان مهمان و میزبان است و در "
    "برگزاری مراسم، صحت اطلاعات درج‌شده و تعهدات میزبان هیچ نقش و مسئولیتی ندارد. "
    "مسئولیت درستی عنوان مراسم، نام میزبان، زمان و مکان بر عهده‌ی ثبت‌کننده‌ی مراسم است. "
    "پیش از پرداخت، از انتخاب مراسم درست اطمینان حاصل کنید؛ وجه پرداخت‌شده پس از "
    "تایید درگاه، جز در موارد پیش‌بینی‌شده در قوانین بازگشت وجه، قابل استرداد نیست."
)
# Post-payment result screen copy. Mirrors the "gift.result_*" seeds in
# admin/system_setting/service.py — keep both sides in sync when editing.
_DEFAULT_RESULT_FESTIVE_TITLE = "هدیه شما با عشق ثبت شد"
_DEFAULT_RESULT_FESTIVE_BODY = (
    "امیدواریم لحظات شادی را در کنار هم تجربه کنید. با آرزوی بهترین‌ها برای شما."
)
_DEFAULT_RESULT_SOMBER_TITLE = "یادبود شما با احترام ثبت شد"
_DEFAULT_RESULT_SOMBER_BODY = "تسلیت ما را پذیرا باشید. روحشان شاد و یادشان گرامی باد."
_DEFAULT_RESULT_FAILURE_TITLE = "پرداخت ناموفق بود"
_DEFAULT_RESULT_FAILURE_HINT = "مشکلی در پرداخت رخ داد — لطفاً دوباره تلاش کنید"


# ─────────────── honoree de-duplication ───────────────


# Sentinel identity for "this row resolves to the paying user themselves".
_SELF_IDENTITY: tuple[str, ...] = ("self",)

# Arabic yeh/kaf → Persian yeh/kaf, plus ZWNJ. An Iranian keyboard produces
# both forms for the same letter, so "علي رضايي" and "علی رضایی" must compare
# equal when checking whether the same person was entered twice.
_NAME_CHAR_FOLD = str.maketrans({"ي": "ی", "ك": "ک", "‌": " "})


def _name_identity_key(name: str) -> str:
    """Fold a Persian name to a stable key for duplicate comparison."""
    return " ".join(name.translate(_NAME_CHAR_FOLD).split()).casefold()


def _honoree_identity_key(
    *,
    honoree_name: str,
    honoree_phone: str | None,
    payer_phone_norm: str,
    payer_name_norm: str,
) -> tuple[str, ...]:
    """Collapse one resolved honoree row to the key that identifies the person.

    **A phone does not identify a person — a name plus a phone does.** One
    mobile per household is ordinary here: a couple, or a family attending
    together, contribute from the same number, and the payer's own number is
    routinely the only one anybody can supply for the relatives standing next
    to them. Treating the phone as the identity key rejected all of those as
    duplicates, which is why it no longer does.

    Two rows are the same contributor only when the folded name *and* the
    normalized phone both match. A row carrying the payer's own name and number
    still collapses to ``_SELF_IDENTITY``, so an explicit "خودم" entry plus a
    hand-typed repeat of the payer's details is still caught — the anti-tamper
    property that check existed for survives; only the household-phone false
    positive is gone.
    """
    name_key = _name_identity_key(honoree_name)
    phone_key = normalize_phone(honoree_phone) if honoree_phone else ""
    if phone_key and phone_key == payer_phone_norm and name_key == payer_name_norm:
        return _SELF_IDENTITY
    if not phone_key and payer_name_norm and name_key == payer_name_norm:
        return _SELF_IDENTITY
    return ("person", name_key, phone_key)


async def _read_int_setting(db: AsyncSession, key: str, default: int) -> int:
    """Look up an integer system_setting with safe fallback.

    The system_setting module returns the raw stored value; we treat absence
    or a non-int payload as "use the default".
    """
    try:
        from operations.admin.system_setting.crud import crud_get_setting

        row = await crud_get_setting(db, key)
        if row is None:
            return default
        val = row["value"]
        return int(val) if isinstance(val, int) else int(str(val))
    except Exception as err:  # admin module not yet wired in some test paths
        logger.debug("Could not read system_setting '%s' (using default): %s", key, err)
        return default


async def _read_float_setting(db: AsyncSession, key: str, default: float) -> float:
    """Look up a float system_setting with safe fallback.

    Accepts an int payload too — a percent typed as ``2`` in the admin panel is
    stored as an int by the JSON column and must not read back as the default.
    """
    try:
        from operations.admin.system_setting.crud import crud_get_setting

        row = await crud_get_setting(db, key)
        if row is None:
            return default
        val = row["value"]
        if isinstance(val, bool) or val is None:
            return default
        return float(val) if isinstance(val, int | float) else float(str(val))
    except Exception as err:  # admin module not yet wired in some test paths
        logger.debug("Could not read system_setting '%s' (using default): %s", key, err)
        return default


async def _read_str_setting(db: AsyncSession, key: str, default: str) -> str:
    """Look up a string system_setting with safe fallback."""
    try:
        from operations.admin.system_setting.crud import crud_get_setting

        row = await crud_get_setting(db, key)
        if row is None:
            return default
        val = row["value"]
        return str(val) if val is not None else default
    except Exception as err:  # admin module not yet wired in some test paths
        logger.debug("Could not read system_setting '%s' (using default): %s", key, err)
        return default


# ─────────────── guest config (public) ───────────────


async def svc_get_guest_config(db: AsyncSession) -> GiftConfigOut:
    """Return the public config values needed by CeremonyPage.

    Reads live values from SYSTEM_SETTING for monetary thresholds and for every
    piece of guest-facing confirmation copy, so an admin-panel change is
    reflected without a deploy. OTP expiry comes from the env-var-backed
    settings object (not stored in SYSTEM_SETTING).

    Reads are sequential on purpose — they share one AsyncSession, which cannot
    serve concurrent queries (see the async-session concurrency standard).
    """
    gift_min_rial = await _read_int_setting(db, "gift.min_amount_rial", _DEFAULT_MIN_AMOUNT)
    gift_max_rial = await _read_int_setting(db, "gift.max_amount_rial", _DEFAULT_MAX_AMOUNT)
    # One resolver for display and for the charge. `commission_rial` is priced at
    # the minimum amount so the pre-typing UI has a real number; the figure shown
    # against an entered amount comes from svc_quote_gift.
    rule = await svc_get_commission_rule(db)
    commission_rial = await svc_compute_commission(
        db,
        rule=rule,
        amount=gift_min_rial,
        ceremony_type="",
        is_proxy_gift=False,
    )
    # Guest-facing copy is sourced from the Content Studio store (site_content)
    # so an admin edit in that panel is reflected here; the seed defaults are the
    # ultimate fallback. Monetary bounds above stay in SYSTEM_SETTING.
    from operations.site_content.service import svc_content_value

    confirmation_message = await svc_content_value(
        db, "gift.ceremony_confirmation_message", _DEFAULT_CONFIRMATION_MESSAGE
    )
    confirmation_intro = await svc_content_value(
        db, "gift.confirmation_intro", _DEFAULT_CONFIRMATION_INTRO
    )
    acknowledgement_text = await svc_content_value(
        db, "gift.acknowledgement_text", _DEFAULT_ACKNOWLEDGEMENT_TEXT
    )
    disclaimer_text = await svc_content_value(db, "gift.disclaimer_text", _DEFAULT_DISCLAIMER_TEXT)
    result_festive_title = await svc_content_value(
        db, "gift.result_festive_title", _DEFAULT_RESULT_FESTIVE_TITLE
    )
    result_festive_body = await svc_content_value(
        db, "gift.result_festive_body", _DEFAULT_RESULT_FESTIVE_BODY
    )
    result_somber_title = await svc_content_value(
        db, "gift.result_somber_title", _DEFAULT_RESULT_SOMBER_TITLE
    )
    result_somber_body = await svc_content_value(
        db, "gift.result_somber_body", _DEFAULT_RESULT_SOMBER_BODY
    )
    result_failure_title = await svc_content_value(
        db, "gift.result_failure_title", _DEFAULT_RESULT_FAILURE_TITLE
    )
    result_failure_hint = await svc_content_value(
        db, "gift.result_failure_hint", _DEFAULT_RESULT_FAILURE_HINT
    )
    return GiftConfigOut(
        gift_min_rial=gift_min_rial,
        gift_max_rial=gift_max_rial,
        commission_rial=commission_rial,
        commission=CommissionRuleOut(
            mode=rule.mode,
            fixed_rial=rule.fixed_rial,
            percent=rule.percent,
            min_rial=rule.min_rial,
            max_rial=rule.max_rial,
        ),
        otp_expiry_seconds=settings.otp_expiry_seconds,
        ceremony_confirmation_message=confirmation_message,
        confirmation_intro=confirmation_intro,
        acknowledgement_text=acknowledgement_text,
        disclaimer_text=disclaimer_text,
        result_festive_title=result_festive_title,
        result_festive_body=result_festive_body,
        result_somber_title=result_somber_title,
        result_somber_body=result_somber_body,
        result_failure_title=result_failure_title,
        result_failure_hint=result_failure_hint,
    )


# ─────────────── quote (public) ───────────────


async def svc_quote_gift(db: AsyncSession, body: GiftQuoteIn) -> GiftQuoteOut:
    """Price a set of amounts exactly as ``svc_initiate_gift`` will charge them.

    The guest's summary must be the truth, not an approximation: it runs the same
    resolver, on the same ceremony type, with the same per-amount rule. Any
    divergence between this and the initiate path is a bug, and
    ``test_quote_matches_charge`` exists to keep it that way.

    Amount bounds are deliberately NOT enforced here — a quote is a calculator,
    and refusing to price an out-of-range amount would leave the guest staring at
    a blank total instead of a number plus the validation message the form
    already shows. Initiate remains the gate that rejects it.
    """
    ceremony = await crud_get_ceremony_for_gift_initiate(db, body.ceremony_code, for_update=False)
    if ceremony is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    # A quote writes nothing, but pricing a gift the guest can no longer pay is
    # a worse experience than refusing early: they would fill the form, tap pay,
    # and only then hit the wall. Same gate, no lock.
    assert_ceremony_accepts_gifts(ceremony)

    rule = await svc_get_commission_rule(db)
    ceremony_type_code = str(ceremony["ceremony_type_code"])

    lines: list[GiftQuoteLine] = []
    for line in body.lines:
        commission = await svc_compute_commission(
            db,
            rule=rule,
            amount=line.amount_rial,
            ceremony_type=ceremony_type_code,
            is_proxy_gift=line.is_proxy_gift,
        )
        lines.append(
            GiftQuoteLine(
                amount_rial=line.amount_rial,
                commission_rial=commission,
                total_rial=line.amount_rial + commission,
            )
        )

    total_amount = sum(line.amount_rial for line in lines)
    total_commission = sum(line.commission_rial for line in lines)
    return GiftQuoteOut(
        lines=lines,
        total_amount_rial=total_amount,
        total_commission_rial=total_commission,
        grand_total_rial=total_amount + total_commission,
    )


# ─────────────── initiate ───────────────


async def svc_initiate_gift(
    db: AsyncSession,
    *,
    payer_user_id: int,
    body: GiftInitiateIn,
    api_base: str,
    return_origin: str | None = None,
) -> GiftInitiateOut:
    """Create N pending Gift rows + one PaymentTransaction; return the gateway URL.

    Multi-honoree semantics (per product decision 2026-05-24, refined):
      * Each entry in ``body.honorees`` carries its OWN ``amount`` and
        becomes its own Gift row with that amount. Honorees can contribute
        different amounts in the same payment.
      * An empty ``honorees`` list collapses to a single self-gift in the
        payer's own name using the top-level ``body.amount``.
      * A honoree whose ``name`` equals the payer's ``full_name`` (after
        whitespace strip) lands as ``is_proxy_gift=False`` — that row IS the
        payer's own contribution; the "از طرف" column stays blank for it.
        Every other honoree's gift gets ``is_proxy_gift=True`` and renders
        with payer.full_name as the "از طرف" annotator at display time.
      * All N gifts share one PaymentTransaction. The gateway is charged
        ``sum((honoree.amount + commission) for honoree in honorees)`` once.
    """
    # 1. Find the target ceremony.
    ceremony = await crud_get_ceremony_for_gift_initiate(db, body.ceremony_short_code)
    if ceremony is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    # Window + status in one gate (ADR 0028). The ceremony row is locked by the
    # lookup above, so nothing can close it between here and the gift insert.
    # This also catches a deadline that has passed while `status` is still
    # `published` — the scheduler is allowed to lag; the money guard is not.
    assert_ceremony_accepts_gifts(ceremony)
    if ceremony["host_suspended_at"] is not None:
        # The host is suspended (likely under fraud/KYC review). Block all
        # inbound contributions so funds cannot keep accumulating in an
        # account that may never settle — protects guests from paying into
        # a frozen ceremony.
        raise app_error(400, ErrorCode.GIFT_HOST_SUSPENDED)

    # 2. Payer identity is always derived from the authenticated session —
    # never accepted from the request body (prevents data manipulation).
    payer_name_db = await crud_get_user_full_name(db, payer_user_id)
    payer_phone = await crud_get_user_phone(db, payer_user_id)
    if not payer_phone:
        # A logged-in user always has a phone; this is defensive.
        raise app_error(400, ErrorCode.USER_NOT_FOUND)

    # 3. Build the list of gift records to create — each row carries its
    # own per-honoree amount.
    is_wedding = str(ceremony["ceremony_type_code"]) == "wedding"
    gift_records: list[dict[str, Any]] = []

    if not body.honorees:
        # Legacy self-gift path: one row in the payer's own name using the
        # top-level amount.
        if not payer_name_db:
            raise app_error(400, ErrorCode.USER_NOT_FOUND)
        if body.amount is None:
            raise app_error(400, ErrorCode.GIFT_AMOUNT_BELOW_MIN, min_amount=1)
        gift_records.append(
            {
                "honoree_name": payer_name_db,
                "honoree_phone": None,
                "is_proxy_gift": False,
                "amount": int(body.amount),
            }
        )
    else:
        # Multi-honoree path. Each honoree becomes its own Gift row carrying its
        # own amount.
        normalized_payer_name = (payer_name_db or "").strip()
        normalized_payer_phone = normalize_phone(payer_phone)
        for h in body.honorees:
            if h.is_self:
                # Explicit "خودم" claim → server-authoritative identity. The
                # client-supplied name/phone are IGNORED and overwritten with the
                # session user's real values, so a tampered payload cannot record
                # a self-gift under a forged name or number.
                if not normalized_payer_name:
                    raise app_error(400, ErrorCode.USER_NOT_FOUND)
                gift_records.append(
                    {
                        "honoree_name": normalized_payer_name,
                        "honoree_phone": payer_phone,
                        "is_proxy_gift": False,
                        "amount": int(h.amount),
                    }
                )
                continue
            # No explicit self-claim. Still recognise the payer's own
            # contribution — but by NAME, not by phone. The payer's number is
            # routinely the only one on hand for the relatives standing next to
            # them, so "this row carries my number" no longer means "this row is
            # me"; it would mark a mother's gift as the payer's own while the
            # row still carries her name, which is the one combination
            # `honoree_name` is documented never to hold on a non-proxy gift.
            # A phone still corroborates: name match alone is enough, and the
            # matching number alongside it changes nothing.
            name = h.name.strip()
            phone = h.phone
            is_self_detected = bool(normalized_payer_name) and name == normalized_payer_name
            gift_records.append(
                {
                    "honoree_name": name,
                    "honoree_phone": phone,
                    "is_proxy_gift": not is_self_detected,
                    "amount": int(h.amount),
                }
            )

        # One entered phone stands in for every row that has none. A group
        # paying together usually has a single number between them — the person
        # holding the phone — and asking each contributor for their own turned
        # an ordinary case into a dead end.
        #
        # The number is only ever inherited from another *honoree*, never from
        # the payer's session. Stamping the payer's phone onto a row would send
        # them the honoree SMS addressed to that person — «{honoree_name} عزیز،
        # ... از طرف شما» — which on a funeral means a message addressed to the
        # deceased arriving on the mourner's phone.
        #
        # Backfill runs AFTER `is_proxy_gift` is decided above, so inheriting a
        # number can never reclassify somebody's gift as the payer's own.
        shared_phone = next((r["honoree_phone"] for r in gift_records if r["honoree_phone"]), None)
        if shared_phone is not None:
            for record in gift_records:
                if not record["honoree_phone"]:
                    record["honoree_phone"] = shared_phone
        elif is_wedding:
            # Nothing to inherit. The per-type rule is unchanged: a wedding
            # still needs one reachable number for the host's gift list, a
            # funeral still accepts none at all.
            raise app_error(400, ErrorCode.GIFT_HONOREE_PHONE_REQUIRED)

        # Reject duplicate contributors. Runs on the RESOLVED rows, so a crafted
        # payload cannot slip a second self-gift through by dropping is_self and
        # re-sending the payer's own name AND phone — both collapse to the same
        # identity key. Sharing a number is not duplication (see
        # `_honoree_identity_key`); repeating a person is.
        seen_identities: set[tuple[str, ...]] = set()
        for record in gift_records:
            identity = _honoree_identity_key(
                honoree_name=str(record["honoree_name"]),
                honoree_phone=record["honoree_phone"],
                payer_phone_norm=normalized_payer_phone,
                payer_name_norm=_name_identity_key(normalized_payer_name),
            )
            if identity in seen_identities:
                raise app_error(
                    400,
                    ErrorCode.GIFT_HONOREE_SELF_DUPLICATE
                    if identity == _SELF_IDENTITY
                    else ErrorCode.GIFT_HONOREE_DUPLICATE,
                )
            seen_identities.add(identity)

    # 4. Validate each per-honoree amount against system_setting bounds.
    min_amount = await _read_int_setting(db, "gift.min_amount_rial", _DEFAULT_MIN_AMOUNT)
    max_amount = await _read_int_setting(db, "gift.max_amount_rial", _DEFAULT_MAX_AMOUNT)
    for record in gift_records:
        amount = record["amount"]
        if amount < min_amount:
            raise app_error(400, ErrorCode.GIFT_AMOUNT_BELOW_MIN, min_amount=min_amount)
        if amount > max_amount:
            raise app_error(400, ErrorCode.GIFT_AMOUNT_ABOVE_MAX, max_amount=max_amount)

    # 4b. Second direct self-gift to a ceremony already paid once — confirm.
    # A payer who already has a PAID gift in their own name on this ceremony is
    # far more often double-tapping or forgetting an earlier payment than
    # deliberately giving twice, so surface it once as a 409 the guest must
    # acknowledge. `confirm_duplicate` (set on the re-submit after they agree)
    # lets it through. Only direct-self rows consult the guard; a proxy payment
    # for several people is exactly what the platform is for.
    if not body.confirm_duplicate and any(not r["is_proxy_gift"] for r in gift_records):
        existing_self_paid = await crud_count_paid_direct_self_gifts(
            db, payer_user_id=payer_user_id, ceremony_id=int(ceremony["id"])
        )
        if existing_self_paid > 0:
            raise app_error(
                409,
                ErrorCode.GIFT_DUPLICATE_SELF_NEEDS_CONFIRM,
                existing_count=existing_self_paid,
            )

    # 5. Resolve the pricing rule once — it is the same for every honoree in this
    # submission. The commission itself is computed per-honoree inside the loop
    # below because it may depend on each gift's own amount / proxy flag. This is
    # the same resolver the guest-facing quote uses, so what was shown before
    # payment is what gets charged.
    rule = await svc_get_commission_rule(db)
    ceremony_type_code = str(ceremony["ceremony_type_code"])

    # 6. Insert all gifts in pending state.
    # Serialize co-contributors once — same snapshot stored on every sibling row.
    co_phones_json: str | None = (
        json.dumps(body.co_contributors, ensure_ascii=False) if body.co_contributors else None
    )

    gift_ids: list[int] = []
    total_amount = 0
    commission_per_honoree = 0
    for idx, record in enumerate(gift_records):
        commission_amount = await svc_compute_commission(
            db,
            rule=rule,
            amount=record["amount"],
            ceremony_type=ceremony_type_code,
            is_proxy_gift=record["is_proxy_gift"],
        )
        if idx == 0:
            commission_per_honoree = commission_amount
        gift_total = record["amount"] + commission_amount
        total_amount += gift_total
        gift_id = await crud_create_gift(
            db,
            {
                "ceremony_id": int(ceremony["id"]),
                "payer_user_id": payer_user_id,
                "payer_phone": payer_phone,
                "honoree_name": record["honoree_name"],
                "honoree_phone": record["honoree_phone"],
                "is_proxy_gift": record["is_proxy_gift"],
                "amount": record["amount"],
                "commission_amount": commission_amount,
                "total_paid": gift_total,
                "co_contributor_phones": co_phones_json,
                "status": "pending",
            },
        )
        gift_ids.append(gift_id)
        # Late-binding linkage hook (ADR 0021 § P1) — dormant under today's
        # flow because payer_user_id is already set above.
        await _link_to_user_if_orphan(db, gift_id=gift_id, phone=payer_phone)

    # 7. Initiate ONE payment for the combined total. The first gift_id
    # serves as the primary back-reference; the rest are siblings.
    idempotency_key = uuid.uuid4().hex
    payment_callback_url = f"{api_base.rstrip('/')}/api/gifts/return"
    client = PaymentClient(api_base=api_base)
    init_result = await client.initiate(
        db,
        gift_id=gift_ids[0],
        amount=total_amount,
        description=str(ceremony["display_name"])[:200],
        callback_url=payment_callback_url,
        idempotency_key=idempotency_key,
        metadata={
            "ceremony_id": int(ceremony["id"]),
            "ceremony_short_code": body.ceremony_short_code,
            "gift_count": len(gift_ids),
        },
        # Where to send the browser after the gateway returns — the origin the
        # guest actually started from, not a fixed configured host.
        return_origin=return_origin,
        # Binds the transaction to the payer so /api/payment/status can reject a
        # different user polling it by authority.
        owner_user_id=payer_user_id,
    )

    # 8. Link every gift to the same PaymentTransaction. The return handler
    # resolves all siblings via this id.
    for gift_id in gift_ids:
        await crud_set_payment_transaction(db, gift_id, init_result.payment_transaction_id)

    return GiftInitiateOut(
        gift_ids=gift_ids,
        gift_count=len(gift_ids),
        commission_per_honoree=commission_per_honoree,
        total_amount=total_amount,
        payment_authority=init_result.authority,
        redirect_url=init_result.payment_url,
    )


# ─────────────── gateway return ───────────────


async def svc_handle_gateway_return(
    db: AsyncSession,
    *,
    authority: str,
    callback_status: str,
    signature: str,
    api_base: str,
) -> tuple[str, dict[str, Any]]:
    """Process a gateway redirect that landed at /api/gifts/return.

    Returns ``(redirect_target_url, summary_dict)`` — the caller is the router
    which turns the target URL into a RedirectResponse. The summary dict feeds
    the audit log / analytics later.

    Multi-gift semantics: a single PaymentTransaction may have N sibling Gift
    rows (one per honoree from the multi-honoree initiate). On success, every
    sibling transitions to paid in one bulk update; on failure, every sibling
    transitions to failed. The redirect URL and notification dispatch use the
    PRIMARY (lowest id) gift as the back-reference.

    Side effects:
      1. Calls PaymentClient.process_callback (signature verify, state machine).
      2. Bulk transitions all sibling Gift rows to paid / failed.
      3. On paid, fires SMS dispatch for each sibling.
    """
    client = PaymentClient(api_base=api_base)
    callback_result = await client.process_callback(
        db,
        authority=authority,
        callback_status=callback_status,
        signature=signature,
    )

    # The origin the guest was browsing when they started paying, recorded on
    # the transaction at /initiate. The gateway's return request carries no
    # Origin of its own, so this is the only way to send them back to the host
    # their session cookie is scoped to (see net_utils.resolve_return_origin).
    return_origin = await client.get_return_origin(db, callback_result.payment_transaction_id)

    # Resolve every Gift sharing this PaymentTransaction.
    sibling_rows = await crud_list_gifts_by_payment_transaction(
        db, callback_result.payment_transaction_id
    )
    if not sibling_rows:
        # The payment row exists but no Gift points at it — data corruption.
        # Don't 500 the user — log and bounce them to a generic failure page.
        logger.error(
            "Gateway return for tx %s has no linked Gift", callback_result.payment_transaction_id
        )
        return _build_failure_redirect(
            callback_result.payment_transaction_id, return_origin=return_origin
        ), {
            "status": "no_gift",
            "payment_transaction_id": callback_result.payment_transaction_id,
        }

    primary = sibling_rows[0]
    primary_gift_id = int(primary["id"])
    ceremony_id = int(primary["ceremony_id"])

    # Fetch ceremony type and short_code so the frontend can theme the result page.
    ceremony_meta = await crud_get_ceremony_code_and_type(db, ceremony_id)
    ceremony_code = ceremony_meta[0] if ceremony_meta else None
    ceremony_type = ceremony_meta[1] if ceremony_meta else None

    if callback_result.status == "verified":
        # ─── gift-window grace check (ADR 0028) ───
        # The guest tapped «پرداخت» before the deadline and was on the gateway's
        # servers when it passed. Their money has already been captured by the
        # time we get here, so refusing is the expensive option — hence the
        # grace. Past it, we refuse rather than credit a ceremony that is
        # provably shut, and shout: the reversal is a manual admin refund today
        # (RefundRequest requires an admin actor), so a silent log would leave a
        # guest out of pocket with nobody looking.
        #
        # In practice this branch should never fire: the default grace (30 min)
        # is longer than a gateway session's own TTL (~15 min), so a callback
        # this late would fail verification upstream. It exists so that if the
        # grace is ever configured below that TTL, the money still cannot land
        # in a closed ceremony unnoticed.
        window_row = await crud_get_ceremony_gift_window(db, ceremony_id)
        grace_minutes = await read_grace_minutes(db)
        if window_row is not None and not callback_is_within_grace(
            window_row, grace_minutes=grace_minutes
        ):
            failed_ids = await crud_mark_gifts_failed_by_payment_transaction(
                db, callback_result.payment_transaction_id, "ceremony_gift_window_expired"
            )
            logger.error(
                "gift_window_expired_after_capture tx=%s ceremony_id=%s gift_ids=%s "
                "gifts_close_at=%s grace_minutes=%s — payment captured at the gateway "
                "but refused; needs a manual refund",
                callback_result.payment_transaction_id,
                ceremony_id,
                failed_ids,
                window_row["gifts_close_at"],
                grace_minutes,
            )
            await record_admin_action(
                actor_user_id=None,
                actor_role="system.gift_window",
                action="gift.refused_window_expired",
                resource_type="ceremony",
                resource_id=ceremony_id,
                request_method="CALLBACK",
                request_path="gifts/return",
                ip_address="0.0.0.0",
                metadata={
                    "payment_transaction_id": callback_result.payment_transaction_id,
                    "gift_ids": failed_ids,
                    "grace_minutes": grace_minutes,
                    "gifts_close_at": window_row["gifts_close_at"].isoformat()
                    if window_row["gifts_close_at"] is not None
                    else None,
                    "needs_manual_refund": True,
                },
            )
            return _build_failure_redirect(
                primary_gift_id,
                ceremony_code=ceremony_code,
                ceremony_type=ceremony_type,
                return_origin=return_origin,
                code=ErrorCode.GIFT_CEREMONY_WINDOW_EXPIRED.value,
            ), {
                "status": "window_expired",
                "payment_transaction_id": callback_result.payment_transaction_id,
                "gift_ids": failed_ids,
            }

        # Idempotent bulk transition — only pending rows move; already-paid
        # ones (e.g. a duplicate callback) are silently skipped.
        paid_at = datetime.now(UTC)
        transitioned = await crud_mark_gifts_paid_by_payment_transaction(
            db, callback_result.payment_transaction_id, paid_at
        )
        # Open the gift window on the FIRST gateway-verified gift. No-ops on
        # every later gift (the UPDATE's `first_gift_paid_at IS NULL` predicate),
        # so two guests paying at the same instant cannot both stamp it.
        if transitioned:
            await stamp_window_if_first_gift(db, ceremony_id, paid_at=paid_at)
        # Dispatch notifications + SSE for each row that actually transitioned
        # this turn. Re-reading per row keeps each notification scoped to a
        # single honoree's gift (avoids dedup logic at notification layer).
        for transitioned_gift_id in transitioned:
            updated = await crud_get_gift_by_id(db, transitioned_gift_id)
            if updated is None:
                continue
            from operations.notification.service import svc_dispatch_gift_paid_bg

            # Fire-and-forget: redirect reaches the browser immediately.
            # The background coroutine opens its own session so any SMS failure
            # is isolated from the gift-payment transaction.
            asyncio.ensure_future(svc_dispatch_gift_paid_bg(dict(updated)))  # noqa: RUF006

            try:
                from operations.realtime.publisher import publish_gift_event

                # Host-facing stream: honoree name only, no proxy flag.
                await publish_gift_event(
                    int(updated["ceremony_id"]),
                    "gift_paid",
                    {
                        "gift_id": transitioned_gift_id,
                        "payer_name": str(updated["honoree_name"]),
                        "amount": int(updated["amount"]),
                    },
                )
            except Exception as err:  # pragma: no cover - defensive
                logger.warning("SSE publish crashed for gift %s: %s", transitioned_gift_id, err)

            # Auto-post the double-entry accounting document for this gift:
            # gateway debit (money in) / host-payable + commission-revenue credit.
            # See ACCOUNTING_GUIDE example 1. Best-effort — never breaks the
            # already-committed payment if accounting is misconfigured.
            from operations.admin.accounting.service import svc_try_post_auto_entry

            await svc_try_post_auto_entry(
                db,
                journal_type="gift",
                source_entity_type="gift",
                source_entity_id=transitioned_gift_id,
                description=f"هدیه #{transitioned_gift_id} — مراسم #{ceremony_id}",
                lines=[
                    {"account": "gateway", "debit": int(updated["total_paid"])},
                    {"account": "host_payable", "credit": int(updated["amount"])},
                    {"account": "commission_revenue", "credit": int(updated["commission_amount"])},
                ],
                entity_snapshot={
                    "gift_id": transitioned_gift_id,
                    "amount": int(updated["amount"]),
                    "commission_amount": int(updated["commission_amount"]),
                    "total_paid": int(updated["total_paid"]),
                },
            )

        # Risk pass: a profile that settles several SEPARATE payments into the
        # same ceremony gets reported, and auto-suspended past the configured
        # threshold. Runs once per callback (not per sibling gift) because the
        # rule counts payments, not honorees. Best-effort — a risk-engine fault
        # must never turn an already-captured payment into an error page.
        payer_user_id = primary["payer_user_id"]
        if transitioned and payer_user_id is not None:
            try:
                from operations.admin.suspicious_profile.service import (
                    svc_evaluate_profile_after_payment,
                )

                await svc_evaluate_profile_after_payment(
                    db,
                    user_id=int(payer_user_id),
                    ceremony_id=ceremony_id,
                    phone=str(primary["payer_phone"]),
                )
            except Exception as err:  # pragma: no cover - defensive
                logger.warning(
                    "Suspicious-profile evaluation crashed for user %s on ceremony %s: %s",
                    payer_user_id,
                    ceremony_id,
                    err,
                )

        # Invalidate wallet balance cache for the ceremony's host so the next
        # /api/wallet/balance request reflects the newly paid gifts immediately.
        try:
            from operations.wallet.service import invalidate_wallet_balance_for_ceremony

            await invalidate_wallet_balance_for_ceremony(db, ceremony_id)
        except Exception as err:  # pragma: no cover - defensive
            logger.warning(
                "Wallet cache invalidation crashed for ceremony %s: %s", ceremony_id, err
            )

        # Invalidate ceremony stats cache so the host sees fresh totals immediately.
        try:
            from redis_cache import cache_delete

            await cache_delete(f"ceremony:stats:{ceremony_id}")
        except Exception as err:  # pragma: no cover - defensive
            logger.debug("Stats cache delete failed (non-fatal): %s", err)

        return _build_success_redirect(
            primary_gift_id, ceremony_code, ceremony_type, return_origin
        ), {
            "status": "paid",
            "gift_id": primary_gift_id,
            "transitioned_count": len(transitioned),
        }

    # callback_result.status == "failed" — bulk transition all siblings.
    failed = await crud_mark_gifts_failed_by_payment_transaction(
        db, callback_result.payment_transaction_id, callback_result.code
    )

    # Notify the payer once (not per-honoree) — a single payment failed, so a
    # single "payment failed" SMS is enough. Only fire if at least one sibling
    # actually transitioned this turn (skip duplicate callbacks).
    if failed:
        from operations.notification.service import svc_dispatch_gift_failed_bg

        # Fire-and-forget so the browser redirect is not blocked. The bg
        # coroutine opens its own session, isolating SMS errors from this tx.
        asyncio.ensure_future(svc_dispatch_gift_failed_bg(dict(primary)))  # noqa: RUF006

        # SSE for the host dashboard — not for the public ceremony wall (guests
        # must not see failed attempts). The host's gift list refreshes to show
        # the new 'failed' status.
        try:
            from operations.realtime.publisher import publish_gift_event

            await publish_gift_event(
                ceremony_id,
                "gift_failed",
                {"gift_id": primary_gift_id, "error_code": callback_result.code},
            )
        except Exception as err:  # pragma: no cover - defensive
            logger.warning("SSE gift_failed publish failed for gift %s: %s", primary_gift_id, err)

    return (
        _build_failure_redirect(
            primary_gift_id, callback_result.code, ceremony_code, ceremony_type, return_origin
        ),
        {
            "status": "failed",
            "gift_id": primary_gift_id,
            "error_code": callback_result.code,
            "transitioned_count": len(failed),
        },
    )


def _build_success_redirect(
    gift_id: int,
    ceremony_code: str | None = None,
    ceremony_type: str | None = None,
    return_origin: str | None = None,
) -> str:
    fe = frontend_base(return_origin)
    theme = "festive" if ceremony_type == "wedding" else "somber"
    qcode = f"&code={ceremony_code}" if ceremony_code else ""
    return f"{fe}/gift/result?gift_id={gift_id}&status=paid&type={theme}{qcode}"


def _build_failure_redirect(
    gift_id: int,
    code: str | None = None,
    ceremony_code: str | None = None,
    ceremony_type: str | None = None,
    return_origin: str | None = None,
) -> str:
    fe = frontend_base(return_origin)
    theme = "festive" if ceremony_type == "wedding" else "somber"
    qerr = f"&code={code}" if code else ""
    qcode = f"&ceremony_code={ceremony_code}" if ceremony_code else ""
    return f"{fe}/gift/result?gift_id={gift_id}&status=failed&type={theme}{qerr}{qcode}"


# ─────────────── host list / detail ───────────────


async def svc_list_gifts_for_host(
    db: AsyncSession,
    *,
    host_user_id: int,
    ceremony_id: int | None,
    status: str | None = None,
    limit: int = 200,
    offset: int = 0,
    purpose: str | None = None,
) -> GiftListOut:
    # The on-screen list must keep updating live while gifts are still coming
    # in — only the export path (a stated, closing total) is gated on the
    # window having ended. `ceremony_id` is required for the check to mean
    # anything; a host-wide export with no ceremony_id has no single window
    # to check against, so it falls through unfenced (no export flow calls it
    # that way today).
    if purpose == "export" and ceremony_id is not None:
        ceremony_row = await crud_get_ceremony(db, ceremony_id, host_user_id)
        if ceremony_row is not None:
            assert_export_allowed(ceremony_row)

    rows, total_count, total_paid_amount = await crud_list_gifts_for_host(
        db,
        host_user_id=host_user_id,
        ceremony_id=ceremony_id,
        status=status,
        limit=limit,
        offset=offset,
    )
    return GiftListOut(
        items=[_build_list_item(row) for row in rows],
        total_count=total_count,
        total_paid_amount=total_paid_amount,
    )


def _strip_payer_identity(data: dict[str, Any]) -> dict[str, Any]:
    """Drop every field that would let the host tell a proxy gift apart.

    The CRUD row still carries the payer columns because other callers (admin,
    notifications) need them; the host-facing schemas must never see them, so
    they are popped explicitly rather than left to Pydantic's extra='ignore'.
    """
    for key in ("payer_name", "is_proxy_gift", "on_behalf_of_name", "payer_user_id", "payer_phone"):
        data.pop(key, None)
    return data


def _build_list_item(row: Any) -> GiftListItem:
    """Convert a CRUD row to the host-facing GiftListItem."""
    return GiftListItem(**_strip_payer_identity(dict(row)))


async def _link_to_user_if_orphan(db: AsyncSession, *, gift_id: int, phone: str) -> None:
    """Late-binding linkage (ADR 0021 § P1, late half). Idempotent."""
    from operations.auth.crud import get_user_by_phone

    user = await get_user_by_phone(db, phone)
    if user is None:
        return
    await crud_link_gift_to_user_by_phone(db, gift_id=gift_id, user_id=int(user["id"]))


async def svc_list_my_gifts(
    db: AsyncSession,
    *,
    user_id: int,
    page: int,
    page_size: int,
) -> MyGiftPageOut:
    """Return gifts the current user has sent, with redaction on rows that
    pre-date the user's account (ADR 0021 § P4).

    Two response shapes via a discriminated union:
      * MyGiftItemFull     — full payload for gifts the user is allowed to see.
      * MyGiftItemRedacted — only ``id`` + ``is_redacted=True``. Server never
        leaks any other field for redacted rows.
    """
    # Single round-trip: existence check + created_at + consent state.
    user_meta = await crud_get_user_for_gift_list(db, user_id)
    if user_meta is None:
        raise app_error(404, ErrorCode.USER_NOT_FOUND)
    cutoff, consent_val = user_meta
    consent_raw = consent_val.value if hasattr(consent_val, "value") else str(consent_val)
    show_pre_reg = consent_raw in {
        GiftHistoryConsent.SHOW_ALL.value,
        GiftHistoryConsent.REVEALED.value,
    }

    rows, total = await crud_list_my_gifts(db, user_id=user_id, page=page, page_size=page_size)
    items: list[MyGiftItem] = []
    for row in rows:
        is_pre_reg = cutoff is not None and row["created_at"] < cutoff
        if is_pre_reg and not show_pre_reg:
            items.append(MyGiftItemRedacted(id=int(row["id"])))
        else:
            items.append(
                MyGiftItemFull(
                    id=int(row["id"]),
                    ceremony_id=int(row["ceremony_id"]),
                    ceremony_title=str(row["ceremony_title"]),
                    ceremony_host_name=str(row["ceremony_host_name"] or ""),
                    amount=int(row["amount"]),
                    commission_amount=int(row["commission_amount"]),
                    total_paid=int(row["total_paid"]),
                    honoree_name=str(row["honoree_name"]),
                    is_proxy_gift=bool(row["is_proxy_gift"]),
                    status=str(row["status"]),
                    paid_at=row["paid_at"],
                    refunded_at=row["refunded_at"],
                    created_at=row["created_at"],
                )
            )
    return MyGiftPageOut(items=items, total=total, page=page, page_size=page_size)


async def svc_get_gift_for_host(
    db: AsyncSession, *, host_user_id: int, gift_id: int
) -> GiftDetailOut:
    row = await crud_get_gift_by_id(db, gift_id)
    if row is None:
        raise app_error(404, ErrorCode.GIFT_NOT_FOUND)

    # Owner check: load the ceremony and confirm host owns it.
    from operations.notification.crud import crud_ceremony_owned_by

    if not await crud_ceremony_owned_by(db, int(row["ceremony_id"]), host_user_id):
        raise app_error(403, ErrorCode.GIFT_FORBIDDEN)

    data = _strip_payer_identity(dict(row))
    raw_phones = data.pop("co_contributor_phones", None)
    try:
        data["co_contributor_phones"] = json.loads(raw_phones) if raw_phones else []
    except (ValueError, TypeError):
        data["co_contributor_phones"] = []
    return GiftDetailOut(**data)


async def svc_record_cash_gift(
    db: AsyncSession,
    *,
    host_user_id: int,
    body: CashGiftIn,
) -> None:
    """Record a physical cash gift the host received at the ceremony.

    Creates a Gift row with ``status=paid`` immediately — no payment gateway.
    ``commission_amount`` is 0 (cash gifts bypass the platform fee).
    The host is the ``payer_user_id`` (they're the one entering the record);
    ``honoree_name`` is the name the host enters for the cash giver.

    The row is a record only. It carries no ``payment_transaction_id``, so
    every money query (wallet balance, withdrawal, settlement, refund, finance)
    excludes it via ``gift_is_gateway_paid()`` — the host typed the amount and
    the money never reached Aeino. It still shows in the host's gift list and
    ceremony stats.
    """
    ceremony = await crud_get_ceremony_for_cash_gift(db, body.ceremony_id, host_user_id)
    if ceremony is None:
        raise app_error(404, ErrorCode.CEREMONY_NOT_FOUND)
    # Same gate as the gateway path: only a published ceremony inside its gift
    # window may take money, and a cash gift is still money on the books (it
    # feeds settlement totals). A host cannot back-date contributions into a
    # ceremony whose window has closed.
    assert_ceremony_accepts_gifts(ceremony)

    payer_phone = await crud_get_user_phone(db, host_user_id)
    if not payer_phone:
        raise app_error(400, ErrorCode.USER_NOT_FOUND)

    # Same bounds as a gateway gift, so a typo or a made-up figure cannot
    # inflate the host's ledger beyond what a guest could actually send.
    amount_rial = body.amount_toman * 10
    min_amount = await _read_int_setting(db, "gift.min_amount_rial", _DEFAULT_MIN_AMOUNT)
    max_amount = await _read_int_setting(db, "gift.max_amount_rial", _DEFAULT_MAX_AMOUNT)
    if amount_rial < min_amount:
        raise app_error(400, ErrorCode.GIFT_AMOUNT_BELOW_MIN, min_amount=min_amount)
    if amount_rial > max_amount:
        raise app_error(400, ErrorCode.GIFT_AMOUNT_ABOVE_MAX, max_amount=max_amount)

    await crud_create_gift(
        db,
        {
            "ceremony_id": body.ceremony_id,
            "payer_user_id": host_user_id,
            "payer_phone": payer_phone,
            "honoree_name": body.honoree_name,
            "honoree_phone": None,
            "is_proxy_gift": False,
            "amount": amount_rial,
            "commission_amount": 0,
            "total_paid": amount_rial,
            "status": "paid",
            "paid_at": datetime.now(UTC),
            "payment_transaction_id": None,
        },
    )
    await db.commit()


async def svc_get_gift_receipt(
    db: AsyncSession, *, gift_id: int, payer_user_id: int
) -> GiftReceiptOut:
    """Return receipt data for a paid gift that belongs to the requesting user.

    Only the original payer can retrieve their own receipt — no host, no admin
    shortcut here. The endpoint is intentionally narrow: it only covers paid
    gifts so a failed-then-never-retried gift_id doesn't leak ceremony data.
    """
    row = await crud_get_gift_receipt(db, gift_id=gift_id)
    if row is None:
        raise app_error(404, ErrorCode.GIFT_NOT_FOUND)

    # Ownership: the payer_user_id check is done via the original Gift row.
    # crud_get_gift_receipt joins everything but doesn't return payer_user_id
    # for data minimization, so we re-check against crud_get_gift_by_id.
    gift_row = await crud_get_gift_by_id(db, gift_id)
    if gift_row is None or int(gift_row["payer_user_id"]) != payer_user_id:
        raise app_error(403, ErrorCode.GIFT_FORBIDDEN)

    # A host-recorded cash gift is not a payment Aeino received, so it gets no
    # Aeino receipt — the host could otherwise mint one for any typed amount.
    if gift_row["status"] != "paid" or gift_row["payment_transaction_id"] is None:
        raise app_error(404, ErrorCode.GIFT_NOT_FOUND)

    return GiftReceiptOut(**dict(row))


async def svc_get_gift_payment_summary(
    db: AsyncSession, *, gift_id: int, payer_user_id: int
) -> GiftPaymentSummaryOut:
    """Summarise the whole payment a gift belonged to, for its payer.

    The guest pays once for N honorees, so the post-payment screen has to
    account for the whole group — showing only the primary gift would display a
    smaller number than the one that left their card. ``gift_id`` is the
    back-reference the gateway-return redirect carries; every sibling sharing
    its PaymentTransaction is folded in here.

    Same access rule as the receipt endpoint: payer only, paid only. A gift that
    failed or is still pending reads as 404 rather than leaking ceremony facts
    against a guessed id.
    """
    header = await crud_get_gift_group_header(db, gift_id=gift_id)
    if header is None:
        raise app_error(404, ErrorCode.GIFT_NOT_FOUND)
    payer = header["payer_user_id"]
    if payer is None or int(payer) != payer_user_id:
        raise app_error(403, ErrorCode.GIFT_FORBIDDEN)
    # Cash gifts are records, not payments: no payment summary for them.
    raw_tx_id = header["payment_transaction_id"]
    if header["status"] != "paid" or raw_tx_id is None:
        raise app_error(404, ErrorCode.GIFT_NOT_FOUND)

    tx_id = int(raw_tx_id)
    rows = await crud_list_gift_group_items(db, payment_transaction_id=tx_id)
    # Siblings transition in one bulk UPDATE, so in practice they are all paid.
    # Filtering anyway keeps the totals honest if a future flow ever splits a
    # group — the guest must never be shown a total they did not pay.
    paid_rows = [row for row in rows if row["status"] == "paid"]

    items = [
        GiftPaymentSummaryItem(
            gift_id=int(row["id"]),
            honoree_name=str(row["honoree_name"]),
            is_proxy_gift=bool(row["is_proxy_gift"]),
            amount=int(row["amount"]),
        )
        for row in paid_rows
    ]
    paid_at_values = [row["paid_at"] for row in paid_rows if row["paid_at"] is not None]

    return GiftPaymentSummaryOut(
        ceremony_title=str(header["ceremony_title"]),
        ceremony_short_code=(
            str(header["ceremony_short_code"]) if header["ceremony_short_code"] else None
        ),
        ceremony_type_code=str(header["ceremony_type_code"]),
        ceremony_type_name_fa=str(header["ceremony_type_name_fa"]),
        host_name=str(header["host_name"]) if header["host_name"] else None,
        items=items,
        gift_count=len(items),
        total_amount=sum(int(row["amount"]) for row in paid_rows),
        total_commission=sum(int(row["commission_amount"]) for row in paid_rows),
        total_paid=sum(int(row["total_paid"]) for row in paid_rows),
        tracking_code=await _resolve_tracking_code(db, tx_id),
        paid_at=max(paid_at_values) if paid_at_values else None,
    )


async def _resolve_tracking_code(db: AsyncSession, tx_id: int | None) -> str | None:
    """Return the support-facing «کد پیگیری» for a payment, or None for cash.

    Prefers the gateway's own reference — that is the number a guest quotes to
    their bank. Falls back to our transaction id whenever the gateway returned
    none (the mock gateway, or a row that failed mid-verify), so the screen
    always shows *something* traceable. Read through PaymentClient, never a
    cross-module join (ADR 0008).

    A missing transaction row (the 404 PaymentClient raises) is tolerated for
    the same reason: the gift is already known to be paid, so refusing to render
    its summary over an unresolvable reference would be the worse outcome.
    """
    if tx_id is None:
        return None
    try:
        status = await PaymentClient().get_status(db, transaction_id=tx_id)
    except HTTPException as err:
        logger.warning("No payment transaction %s behind a paid gift: %s", tx_id, err.detail)
        return str(tx_id)
    return status.gateway_ref_id or str(tx_id)
