"""Gift-acceptance window — the deadline after which a ceremony stops taking money.

ADR 0028. One module owns every rule about the window so the request-time guard,
the paid-transition stamp, the gateway-callback grace check and the scheduler
sweep can never drift apart.

The model in one paragraph
--------------------------
A ceremony accepts gifts indefinitely until the **first gateway-verified gift**
lands. That moment stamps ``first_gift_paid_at`` and freezes
``gifts_close_at = first_gift_paid_at + SYSTEM_SETTING.ceremony.gift_window_hours``.
From then on, every money-in path refuses the ceremony once ``now() >=
gifts_close_at`` — regardless of what ``status`` still says — and a scheduler job
flips ``published → closed`` so the label catches up.

Why the guard and the scheduler are both needed
-----------------------------------------------
They do different jobs, and confusing them is how this class of feature usually
leaks money:

* The **guard** (:func:`assert_ceremony_accepts_gifts`) is what actually stops a
  payment, and it is exact to the second because it compares against the clock
  at request time. It does not care whether the scheduler has run.
* The **scheduler** only makes the *displayed status* honest. If it were the
  enforcement mechanism, a ceremony on a 60s tick would keep taking money for up
  to 59 seconds past its deadline — and on the 1h tick the other jobs use, for
  up to an hour.

So: the scheduler may lag; the guard may not.

Why the deadline is a stored column and not a computed expression
-----------------------------------------------------------------
``gifts_close_at`` could be derived on demand from ``MIN(gifts.paid_at)`` plus the
current setting. It deliberately is not:

1. A money deadline must be **quotable**. The host is shown a closing time; an
   operator editing ``gift_window_hours`` next week must not retroactively move a
   deadline that guests and hosts were already told about.
2. The scheduler sweep becomes a plain indexed range scan instead of a
   ``GROUP BY`` over the whole gifts table.
3. The guard costs zero extra queries — the column rides along on the ceremony
   row the caller already loaded.

Cash gifts do not open the window
---------------------------------
``svc_record_cash_gift`` writes rows that are ``paid`` on arrival, but they record
money that never moved through Aeino and a host may enter them days later. Letting
one start the clock would mean a host who logs a cash gift the morning after the
ceremony silently starts everyone else's countdown from that moment. Only
gateway-verified gifts stamp the window.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.ceremony.models import (
    CEREMONY_STATUS_ARCHIVED,
    CEREMONY_STATUS_CLOSED,
    CEREMONY_STATUS_PUBLISHED,
    Ceremony,
)

# ─── settings (Configuration Discipline tier 1 — admin-editable, no deploy) ───

SETTING_WINDOW_HOURS = "ceremony.gift_window_hours"
SETTING_GRACE_MINUTES = "ceremony.gift_window_grace_minutes"

# Fallbacks used only when the settings table has not been seeded yet (fresh
# test DB, migration mid-flight). The seeded values in
# `operations/admin/system_setting/service.py` are the real defaults and must
# stay in sync with these.
DEFAULT_WINDOW_HOURS = 48
DEFAULT_GRACE_MINUTES = 30

# `gift_window_hours = 0` switches the whole feature off: no window is stamped,
# nothing auto-closes, and ceremonies behave exactly as they did before ADR 0028.
WINDOW_DISABLED = 0


async def _read_int_setting(db: AsyncSession, key: str, default: int) -> int:
    """Integer system_setting with a safe fallback.

    Mirrors `operations.gift.service._read_int_setting`. Kept local rather than
    imported so the ceremony module does not take a runtime dependency on the
    gift module (they sit on opposite sides of the extraction boundary).
    """
    try:
        from operations.admin.system_setting.crud import crud_get_setting

        row = await crud_get_setting(db, key)
        if row is None:
            return default
        val = row["value"]
        return int(val) if isinstance(val, int) else int(str(val))
    except Exception:  # admin module absent in some test paths
        return default


async def read_window_hours(db: AsyncSession) -> int:
    """Configured window length in hours. ``0`` means the feature is off."""
    hours = await _read_int_setting(db, SETTING_WINDOW_HOURS, DEFAULT_WINDOW_HOURS)
    # A negative value would produce a deadline in the past and close every
    # ceremony the instant its first gift lands. Treat it as "off" rather than
    # letting a typo in the admin panel become an outage.
    return hours if hours > 0 else WINDOW_DISABLED


async def read_grace_minutes(db: AsyncSession) -> int:
    """Grace for in-flight gateway round-trips, in minutes. Never negative."""
    minutes = await _read_int_setting(db, SETTING_GRACE_MINUTES, DEFAULT_GRACE_MINUTES)
    return max(0, minutes)


# ─────────────────────────── the request-time guard ───────────────────────────


def _as_aware(value: Any) -> datetime | None:
    """Coerce a DB timestamp to an aware UTC datetime, or None.

    Postgres returns `timestamptz` as aware, but a SQLite-backed unit test or a
    row built by hand can hand us a naive value. Comparing naive to aware raises
    `TypeError` — in a money guard that would surface as a 500 and, worse, as a
    payment that neither succeeded nor was cleanly refused. Assume UTC for naive
    input, which is what every writer in this codebase stores.
    """
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def window_has_expired(ceremony: Mapping[str, Any], *, now: datetime | None = None) -> bool:
    """True when this ceremony's gift window has closed.

    False when no window was ever stamped (no gift paid yet, or the feature is
    off) — absence of a deadline is not an expired deadline.
    """
    close_at = _as_aware(ceremony.get("gifts_close_at"))
    if close_at is None:
        return False
    return (now or datetime.now(UTC)) >= close_at


def assert_ceremony_accepts_gifts(
    ceremony: Mapping[str, Any], *, now: datetime | None = None
) -> None:
    """Raise unless this ceremony may accept new money right now.

    THE money gate. Every path that creates a gift row — gateway or cash — must
    call this, and it must be called on a row read in the same transaction as
    the insert (see `crud_get_ceremony_for_gift_initiate`, which takes a row
    lock) so a concurrent close cannot slip in between the check and the write.

    Ordering is deliberate: the window check runs BEFORE the status check, so a
    ceremony whose deadline has passed but whose label the scheduler has not
    flipped yet reports the accurate «مهلت تمام شد» rather than a confusing
    «هنوز منتشر نشده».
    """
    if window_has_expired(ceremony, now=now):
        raise app_error(400, ErrorCode.GIFT_CEREMONY_WINDOW_EXPIRED)

    status = str(ceremony.get("status") or "")
    if status == CEREMONY_STATUS_CLOSED:
        # A ceremony closed because its window expired reports the window error,
        # so the guest is told *why* rather than just «بسته است».
        if str(ceremony.get("closed_reason") or "") == "gift_window_expired":
            raise app_error(400, ErrorCode.GIFT_CEREMONY_WINDOW_EXPIRED)
        raise app_error(400, ErrorCode.GIFT_CEREMONY_CLOSED)
    if status != CEREMONY_STATUS_PUBLISHED:
        raise app_error(400, ErrorCode.GIFT_CEREMONY_NOT_PUBLISHED)


def assert_export_allowed(ceremony: Mapping[str, Any], *, now: datetime | None = None) -> None:
    """Raise unless this ceremony's gift list may be exported (PDF download).

    The host's gift-list export states a closing total — generating it while
    more gifts could still arrive would hand out a number that is provisional,
    not final. A ceremony the host closed early, or one whose deadline has
    passed, is always exportable regardless of which of the two happened
    first; only "still actively collecting" blocks it. Mirrors the ordering
    convention in `assert_ceremony_accepts_gifts`, but inverted — status closed
    (any reason) short-circuits before the deadline math even runs.
    """
    status = str(ceremony.get("status") or "")
    if status in (CEREMONY_STATUS_CLOSED, CEREMONY_STATUS_ARCHIVED):
        return
    if window_has_expired(ceremony, now=now):
        return
    raise app_error(400, ErrorCode.GIFT_LIST_EXPORT_WINDOW_OPEN)


def callback_is_within_grace(
    ceremony: Mapping[str, Any],
    *,
    grace_minutes: int,
    now: datetime | None = None,
) -> bool:
    """May a gateway callback still be credited to this ceremony?

    A guest who tapped «پرداخت» two minutes before the deadline is on the
    gateway's servers when it passes, and returns after. Their money has already
    left their account; refusing it would strand it in a refund queue for days
    for something they did nothing wrong to cause. So a payment that was
    *initiated* in time may *complete* late, but only within a bounded grace —
    the gateway session's own TTL (~15 min) means anything past that is not a
    slow round-trip, it is a stale or replayed callback.

    Ceremonies with no stamped window are always within grace.
    """
    close_at = _as_aware(ceremony.get("gifts_close_at"))
    if close_at is None:
        return True
    return (now or datetime.now(UTC)) <= close_at + timedelta(minutes=grace_minutes)


# ──────────────────────────── opening the window ──────────────────────────────


async def stamp_window_if_first_gift(
    db: AsyncSession, ceremony_id: int, *, paid_at: datetime | None = None
) -> datetime | None:
    """Open the window on the first gateway-verified gift. Returns the deadline.

    Idempotent and race-safe by construction: the ``WHERE first_gift_paid_at IS
    NULL`` predicate means two concurrent callbacks for two different guests
    cannot both stamp — the second UPDATE matches zero rows and returns None.
    That is also why the deadline is computed from the passed-in ``paid_at``
    rather than re-read afterwards.

    Returns None when the window was already open, when the feature is off
    (``gift_window_hours = 0``), or when the ceremony no longer exists.
    """
    hours = await read_window_hours(db)
    if hours == WINDOW_DISABLED:
        return None

    first_paid = _as_aware(paid_at) or datetime.now(UTC)
    close_at = first_paid + timedelta(hours=hours)

    result = await db.execute(
        update(Ceremony)
        .where(Ceremony.id == ceremony_id)
        .where(Ceremony.first_gift_paid_at.is_(None))
        .values(first_gift_paid_at=first_paid, gifts_close_at=close_at)
        .returning(Ceremony.id)
    )
    return close_at if result.first() is not None else None


__all__ = [
    "DEFAULT_GRACE_MINUTES",
    "DEFAULT_WINDOW_HOURS",
    "SETTING_GRACE_MINUTES",
    "SETTING_WINDOW_HOURS",
    "WINDOW_DISABLED",
    "assert_ceremony_accepts_gifts",
    "assert_export_allowed",
    "callback_is_within_grace",
    "read_grace_minutes",
    "read_window_hours",
    "stamp_window_if_first_gift",
    "window_has_expired",
]
