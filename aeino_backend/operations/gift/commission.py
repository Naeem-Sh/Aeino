"""Commission pricing — the single source of truth for what a gift costs.

One resolver, two callers: the charge path (``svc_initiate_gift``) and every
display path (guest config + quote). Before this module they were different
computations — the charge ran the admin formula while the guest was shown a flat
number from ``commission.fallback_rial`` — so switching the formula to a
percentage silently made the displayed total wrong. Anything that needs to know
a commission MUST go through here.

Two modes, chosen by ``commission.mode``:

* ``simple`` (default) — ``fixed + percent% of amount``, clamped to
  ``[min_rial, max_rial]``. Fully described by four numbers, so the admin panel
  can show an exact preview and the operator never has to write an expression.
* ``formula`` — the safe expression engine (ADR 0015) evaluates the
  ``commission.gift`` template. For pricing that the four simple fields cannot
  express (per ceremony type, proxy-gift surcharge, tiering).

The simple calculation doubles as the formula mode's fallback: an expression
that errors, returns a non-number, or has no active version falls back to a
value that is always defined, instead of to a separate "fallback" knob that
could disagree with the panel's own numbers.
"""

import logging
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

COMMISSION_MODE_SIMPLE = "simple"
COMMISSION_MODE_FORMULA = "formula"
COMMISSION_MODES = (COMMISSION_MODE_SIMPLE, COMMISSION_MODE_FORMULA)

# The one formula template the commission path evaluates. It used to be a
# free-text ``commission.formula_code`` setting, where a typo silently degraded
# every gift to the fallback with nothing reporting it.
COMMISSION_FORMULA_CODE = "commission.gift"

# Fallbacks for a DB whose settings have not been seeded yet. They mirror the
# _DEFAULTS seeds in admin/system_setting/service.py — keep both sides in sync.
DEFAULT_FIXED_RIAL = 5_000  # 500 toman
DEFAULT_PERCENT = 0.0
DEFAULT_MIN_RIAL = 0
DEFAULT_MAX_RIAL = 0  # 0 = no ceiling (documented in the setting's label)


@dataclass(frozen=True)
class CommissionRule:
    """The resolved pricing rule — everything needed to price any gift amount."""

    mode: str
    fixed_rial: int
    percent: float
    min_rial: int
    max_rial: int  # 0 means "no ceiling"

    @property
    def is_formula(self) -> bool:
        return self.mode == COMMISSION_MODE_FORMULA


def compute_simple_commission(rule: CommissionRule, amount: int) -> int:
    """``fixed + percent% of amount``, clamped. Pure — no DB, always defined.

    Also the fallback for formula mode, which is why it must never raise: any
    amount, any rule, yields a non-negative integer number of rials.
    """
    raw = rule.fixed_rial + (amount * rule.percent / 100.0)
    value = round(raw)
    if value < rule.min_rial:
        value = rule.min_rial
    # A zero ceiling means unbounded — an operator who wants no cap should not
    # have to invent a huge number.
    if rule.max_rial > 0 and value > rule.max_rial:
        value = rule.max_rial
    return max(0, int(value))


async def svc_get_commission_rule(db: AsyncSession) -> CommissionRule:
    """Read the active pricing rule from SYSTEM_SETTING (one round of reads).

    Reads are sequential on purpose — they share one AsyncSession, which cannot
    serve concurrent queries (see the async-session concurrency standard).
    """
    from operations.gift.service import _read_float_setting, _read_int_setting, _read_str_setting

    mode = await _read_str_setting(db, "commission.mode", COMMISSION_MODE_SIMPLE)
    if mode not in COMMISSION_MODES:
        # An unknown mode must not silently price gifts at zero; simple is the
        # mode whose inputs are always present.
        logger.warning("Unknown commission.mode %r — falling back to simple", mode)
        mode = COMMISSION_MODE_SIMPLE
    return CommissionRule(
        mode=mode,
        fixed_rial=await _read_int_setting(db, "commission.fixed_rial", DEFAULT_FIXED_RIAL),
        percent=await _read_float_setting(db, "commission.percent", DEFAULT_PERCENT),
        min_rial=await _read_int_setting(db, "commission.min_rial", DEFAULT_MIN_RIAL),
        max_rial=await _read_int_setting(db, "commission.max_rial", DEFAULT_MAX_RIAL),
    )


async def svc_compute_commission(
    db: AsyncSession,
    *,
    rule: CommissionRule,
    amount: int,
    ceremony_type: str,
    is_proxy_gift: bool,
) -> int:
    """The commission for one gift under ``rule`` — what the payer is charged.

    Callers resolve the rule once (it is the same for every honoree in a
    submission) and call this per amount, because the price may depend on it.

    ``host_tier`` / ``gift_count_today`` are declared in the formula context but
    have no data source yet, so they are passed as safe stubs — a formula that
    references them still evaluates instead of falling back.
    """
    if not rule.is_formula:
        return compute_simple_commission(rule, amount)

    from operations.admin.formula.service import svc_eval_active

    raw = await svc_eval_active(
        db,
        COMMISSION_FORMULA_CODE,
        {
            "amount": amount,
            "ceremony_type": ceremony_type,
            "host_tier": "standard",
            "gift_count_today": 0,
            "is_proxy_gift": is_proxy_gift,
        },
        fallback=None,
    )
    if raw is None or isinstance(raw, bool) or not isinstance(raw, int | float):
        # No active version, an eval error, or a non-numeric result. The simple
        # rule is always well-defined, so pricing degrades to it rather than to
        # an unrelated number.
        logger.warning(
            "Commission formula %r yielded %r — using the simple rule instead",
            COMMISSION_FORMULA_CODE,
            raw,
        )
        return compute_simple_commission(rule, amount)
    # `svc_eval_active` is typed `Any` (a formula may yield anything, and the
    # caller picks the fallback type). The guard above has already ruled out
    # None/bool/non-numeric, so pin the value to a numeric local — otherwise the
    # `Any` leaks through `round()` into this int-returning function.
    numeric: int | float = raw
    return max(0, round(numeric))
