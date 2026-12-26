"""Fee arithmetic for a send order (ADR 0035; reworked 1405/06/01).

The price of a send is a single number the operator sets — a flat amount per
recipient — times the number of guests the host is sending to. That multiplication
is the whole of it.

Kept out of ``service.py`` because none of it touches the request: given the
per-recipient fee and a guest count it is pure arithmetic, which is what lets
the host's send screen and any other caller run the same code instead of two
implementations of the same price.

The old ``invitation.fee`` formula override was removed here: its variables
(``base_fee``, ``packages_price``) no longer exist under flat pricing, so a
formula written against them — including the seeded ``base_fee + packages_price``
default — evaluated to zero and silently priced every send free.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from .constants import (
    DEFAULT_MAX_ATTEMPTS,
    DEFAULT_PER_RECIPIENT_FEE_RIAL,
    SETTING_MAX_ATTEMPTS,
    SETTING_PER_RECIPIENT_FEE,
)


async def read_pricing(db: AsyncSession) -> tuple[int, int]:
    """(per_recipient_fee_rial, max_attempts) from settings.

    A non-positive attempts cap means "never retry a failed guest", which is
    never what typing 0 into an admin field is meant to do — treat it as the
    shipped default. A zero fee is left as zero on purpose: an operator may
    genuinely want to run the feature free for a while, and the order path
    already handles a zero total by skipping the gateway.
    """
    from .service import _read_int_setting

    fee = await _read_int_setting(db, SETTING_PER_RECIPIENT_FEE, DEFAULT_PER_RECIPIENT_FEE_RIAL)
    max_attempts = await _read_int_setting(db, SETTING_MAX_ATTEMPTS, DEFAULT_MAX_ATTEMPTS)
    return (
        max(0, fee),
        max_attempts if max_attempts > 0 else DEFAULT_MAX_ATTEMPTS,
    )


def compute_total_fee(per_recipient_fee: int, recipient_count: int) -> int:
    """The whole charge for one send: flat fee per guest, clamped at zero."""
    return max(0, per_recipient_fee) * max(0, recipient_count)


__all__ = [
    "compute_total_fee",
    "read_pricing",
]
