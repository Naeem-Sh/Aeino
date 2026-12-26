"""Business logic for the wallet module.

Balance is cached in Redis (DB 1) per user with a 30-second TTL.
Cache is invalidated whenever a gift transitions to 'paid' or a settlement
transitions to 'paid' — see the hooks in gift/service.py and
admin/settlement_mgmt/service.py.
"""

import logging
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from redis_cache import cache_delete, cache_get, cache_set

from .crud import (
    crud_get_wallet_balance,
    crud_list_ceremony_collections,
    crud_list_settlement_withdrawals,
)
from .schema import (
    WalletBalanceOut,
    WalletTransactionItem,
    WalletTransactionsOut,
    WalletWithdrawOut,
)

logger = logging.getLogger(__name__)

_BALANCE_CACHE_KEY = "wallet:balance:{user_id}"
_BALANCE_TTL = 30  # seconds — intentionally short: balance must reflect recent gifts

_DEFAULT_PAGE_SIZE = 20
_MAX_PAGE_SIZE = 100


async def svc_get_wallet_balance(db: AsyncSession, *, user_id: int) -> WalletBalanceOut:
    """Return the cross-ceremony wallet balance, using a 30-second Redis cache."""
    key = _BALANCE_CACHE_KEY.format(user_id=user_id)
    cached = await cache_get(key)
    if cached is not None and isinstance(cached, dict):
        try:
            return WalletBalanceOut(**cached)
        except Exception:  # noqa: S110  # log1: ignore — stale/malformed cache; fall through to DB
            pass

    data = await crud_get_wallet_balance(db, user_id=user_id)
    out = WalletBalanceOut(**data)
    await cache_set(key, out.model_dump(), ttl=_BALANCE_TTL)
    return out


async def svc_list_wallet_transactions(
    db: AsyncSession,
    *,
    user_id: int,
    page: int = 1,
    page_size: int = _DEFAULT_PAGE_SIZE,
) -> WalletTransactionsOut:
    """Unified, paginated transaction ledger.

    Merges two streams:
      - ceremony collections — one row per ceremony with at least one paid gift,
        showing the aggregate net amount received.
      - settlement withdrawals — one row per withdrawal request (all statuses).

    Rows are sorted by date descending (ceremony.event_date and
    settlement.created_at::date are normalised to date for consistent sorting).
    Pagination happens in Python after merging — appropriate since host volumes
    are small (tens of ceremonies + dozens of settlements at most).
    """
    page_size = min(page_size, _MAX_PAGE_SIZE)

    collections_raw = await crud_list_ceremony_collections(db, user_id=user_id)
    withdrawals_raw = await crud_list_settlement_withdrawals(db, user_id=user_id)

    items: list[WalletTransactionItem] = []

    for row in collections_raw:
        row_date = row["date"]
        if not isinstance(row_date, date):
            # datetime-like: extract .date() if available, else None
            row_date = row_date.date() if hasattr(row_date, "date") else None
        items.append(
            WalletTransactionItem(
                type="collection",
                ceremony_id=int(row["ceremony_id"]),
                ceremony_title=str(row["ceremony_title"]),
                ceremony_slug=str(row["ceremony_slug"]) if row["ceremony_slug"] else None,
                amount_rial=int(row["amount_rial"]),
                transaction_date=row_date,
            )
        )

    for row in withdrawals_raw:
        row_date = row["date"]
        if isinstance(row_date, date) and not hasattr(row_date, "hour"):
            # already a pure date
            pass
        elif hasattr(row_date, "date"):
            row_date = row_date.date()
        else:
            row_date = None
        items.append(
            WalletTransactionItem(
                type="withdrawal",
                settlement_id=int(row["settlement_id"]),
                settlement_status=str(row["settlement_status"]),
                failure_reason=str(row["failure_reason"]) if row["failure_reason"] else None,
                amount_rial=int(row["amount_rial"]),
                transaction_date=row_date,
            )
        )

    # Sort by transaction_date descending; rows with no date go last.
    _date_min = date.min
    items.sort(
        key=lambda x: (x.transaction_date is not None, x.transaction_date or _date_min),
        reverse=True,
    )

    total = len(items)
    start = (page - 1) * page_size
    page_items = items[start : start + page_size]

    return WalletTransactionsOut(items=page_items, total=total, page=page, page_size=page_size)


# ──────────────────────────── withdrawal ─────────────────────────────────────

_DEFAULT_MIN_WITHDRAWAL = 100_000  # 10,000 toman fallback


async def svc_wallet_withdraw(
    db: AsyncSession,
    *,
    user_id: int,
    bank_card_id: int,
) -> WalletWithdrawOut:
    """Create a wallet-level withdrawal request.

    Gates (in order):
      1. BankCard belongs to user and is admin/central-bank approved
         (sheba_owner_verified_at IS NOT NULL). This single gate covers both
         account-ownership and identity: the admin runs a central-bank inquiry
         on the SHEBA and confirms the owner matches the host before stamping.
         There is intentionally NO separate KYC gate — nothing is verified
         before withdrawal; everything is verified at withdrawal via this card.
      2. No active wallet-level settlement already in flight
      3. Available balance across all ceremonies > 0 and >= min_withdrawal
      4. Collect all unsettled paid gifts cross-ceremony
    """
    from operations.bank_card.crud import crud_get_card
    from operations.bank_card.schema import _mask_sheba
    from operations.settlement.crud import (
        crud_create_settlement,
        crud_create_settlement_items,
        crud_get_all_unsettled_paid_gifts,
        crud_has_pending_wallet_settlement,
        crud_lock_host_for_settlement,
    )

    # 1. Card ownership gate — must be admin/central-bank approved.
    card = await crud_get_card(db, bank_card_id, user_id)
    if card is None:
        raise app_error(404, ErrorCode.BANK_CARD_NOT_FOUND)
    if card["sheba_owner_verified_at"] is None:
        raise app_error(422, ErrorCode.BANK_CARD_NOT_APPROVED)

    # 1.5 Serialise all settlement creation for this host (covers both the
    #     wallet-level and per-ceremony paths) so the check-then-insert below
    #     is race-free under READ COMMITTED. A concurrent withdrawal/settlement
    #     blocks here until we commit, then sees our gifts as already claimed.
    await crud_lock_host_for_settlement(db, host_user_id=user_id)

    # 2. No active wallet-level settlement in flight.
    if await crud_has_pending_wallet_settlement(db, host_user_id=user_id):
        raise app_error(409, ErrorCode.SETTLEMENT_PENDING_EXISTS)

    # 3. Available balance check.
    balance_data = await crud_get_wallet_balance(db, user_id=user_id)
    available = balance_data["balance_rial"]

    try:
        from operations.admin.system_setting.crud import crud_get_setting

        row = await crud_get_setting(db, "settlement.min_amount_rial")
        min_withdrawal = int(row["value"]) if row else _DEFAULT_MIN_WITHDRAWAL  # type: ignore[call-overload]
    except Exception:
        min_withdrawal = _DEFAULT_MIN_WITHDRAWAL

    if available <= 0:
        raise app_error(422, ErrorCode.SETTLEMENT_NO_PAID_GIFTS)
    if available < min_withdrawal:
        raise app_error(422, ErrorCode.SETTLEMENT_BALANCE_BELOW_MIN, min_amount=min_withdrawal)

    # 4. Collect all unsettled paid gifts across all ceremonies.
    gift_items = await crud_get_all_unsettled_paid_gifts(db, host_user_id=user_id)
    if not gift_items:
        raise app_error(422, ErrorCode.SETTLEMENT_NO_PAID_GIFTS)

    total = sum(int(g["amount"]) for g in gift_items)

    # Persist: Settlement (ceremony_id=NULL, bank_card_id=X) + items.
    # The snapshot must carry the real IBAN — this is the account the payout is
    # sent to — so decrypt the at-rest value (tolerates legacy plaintext rows).
    from security import decrypt_sheba

    sheba = decrypt_sheba(str(card["sheba_encrypted"]))
    settlement_id = await crud_create_settlement(
        db,
        {
            "host_user_id": user_id,
            "ceremony_id": None,
            "bank_card_id": bank_card_id,
            "status": "requested",
            "amount": total,
            "iban_snapshot": sheba,
            "bank_account_name_snapshot": str(card["holder_name"]),
        },
    )
    await crud_create_settlement_items(db, settlement_id, list(gift_items))

    await db.commit()
    await invalidate_wallet_balance_cache(user_id)

    logger.info(
        "Wallet withdrawal requested: id=%s user=%s amount=%s card=%s items=%s",
        settlement_id,
        user_id,
        total,
        bank_card_id,
        len(gift_items),
    )

    return WalletWithdrawOut(
        settlement_id=settlement_id,
        amount_rial=total,
        bank_card_last_4=str(card["card_last_4"]),
        sheba_masked=_mask_sheba(sheba),
        status="requested",
    )


# ─────────────────────────── cache invalidation ──────────────────────────────


async def invalidate_wallet_balance_cache(user_id: int) -> None:
    """Delete the cached wallet balance for a specific user.

    Called from gift/service.py (after gift.paid) and
    admin/settlement_mgmt/service.py (after settlement.paid).
    Redis failure is swallowed — the stale cache will expire naturally in 30s.
    """
    key = _BALANCE_CACHE_KEY.format(user_id=user_id)
    await cache_delete(key)


async def invalidate_wallet_balance_for_ceremony(db: AsyncSession, ceremony_id: int) -> None:
    """Look up a ceremony's host and invalidate their wallet cache.

    Used in the gift-paid hook where we have ceremony_id but not host_user_id.
    """
    try:
        from sqlalchemy import select

        from operations.ceremony.models import Ceremony

        result = await db.execute(select(Ceremony.host_user_id).where(Ceremony.id == ceremony_id))
        host_id = result.scalar_one_or_none()
        if host_id is not None:
            await invalidate_wallet_balance_cache(int(host_id))
    except Exception as err:
        logger.warning("Wallet cache invalidation failed for ceremony %s: %s", ceremony_id, err)
