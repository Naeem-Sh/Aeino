"""Protocol-level constants for the invitation module.

Anything a stakeholder might want to change without a deploy lives in
SYSTEM_SETTING instead (tier 1) — see the two setting keys below, whose values
are read at request time and whose literals here are only the fallback used
when the settings table has not been seeded (fresh test DB).
"""

from typing import Final

# `Final` with a bare string literal is what makes mypy infer the *literal*
# type rather than `str`, so these constants are assignable to the `Literal[…]`
# aliases in `schema.py` without a cast at every use site.

# ─── source: how the host entered this recipient ───
SOURCE_MANUAL: Final = "manual"
SOURCE_EXCEL: Final = "excel"
SOURCE_CONTACTS: Final = "contacts"
RECIPIENT_SOURCES: frozenset[str] = frozenset({SOURCE_MANUAL, SOURCE_EXCEL, SOURCE_CONTACTS})

# ─── status: where this recipient is in the dispatch lifecycle ───
STATUS_PENDING: Final = "pending"
STATUS_QUEUED: Final = "queued"
STATUS_SENT: Final = "sent"
STATUS_FAILED: Final = "failed"
# Credit ran out before this row's turn came. Deliberately not `failed`: no
# attempt was ever made, and support needs to tell "we tried and the operator
# rejected the number" apart from "the host under-bought" (ADR 0035 §7).
STATUS_SKIPPED: Final = "skipped"

# The rows nothing has been spent on yet: never attempted, no credit consumed.
#
# One tuple drives three rules that must never disagree — which rows a new order
# may pick up, which rows the host may still edit or delete, and which rows
# "clear the list" removes. A row outside it is a delivery record: the host paid
# for that attempt and its outcome is the answer to "did my guest get it", so
# editing the name, changing the number or deleting the row would rewrite
# history they bought.
#
# `skipped` belongs here and `failed` does not, which is the whole reason the
# two are separate statuses (ADR 0035 §7). A skipped row never got a turn —
# credit ran out first — so it is still simply waiting, and the next order must
# be able to take it. Leaving it out stranded exactly the guests the system
# itself chose to drop: the host under-bought, and the people that under-buy
# skipped could never be invited again except by deleting and re-adding them
# by hand.
RECIPIENT_UNATTEMPTED_STATUSES: tuple[str, ...] = (STATUS_PENDING, STATUS_SKIPPED)

# ─── order status ───
ORDER_PENDING_PAYMENT: Final = "pending_payment"
ORDER_PAID: Final = "paid"
ORDER_SENDING: Final = "sending"
ORDER_COMPLETED: Final = "completed"
ORDER_EXPIRED: Final = "expired"
# Statuses whose recipients the dispatch job still has work for.
ORDER_ACTIVE_STATUSES: tuple[str, ...] = (ORDER_PAID, ORDER_SENDING)
# Statuses whose capacity counts toward the ceremony's credit balance. A
# `completed` order is included because its unspent credit survives it — that
# is the whole of "leftover credit follows the ceremony" (ADR 0035 §4).
ORDER_CREDIT_STATUSES: tuple[str, ...] = (ORDER_PAID, ORDER_SENDING, ORDER_COMPLETED)
# Statuses that block a second order from being created.
ORDER_OPEN_STATUSES: tuple[str, ...] = (ORDER_PENDING_PAYMENT, ORDER_PAID, ORDER_SENDING)

# ─── rejection reasons returned per-row by the bulk endpoint ───
REJECT_INVALID_PHONE: Final = "invalid_phone"
REJECT_INVALID_NAME: Final = "invalid_name"
REJECT_DUPLICATE_IN_BATCH: Final = "duplicate_in_batch"
REJECT_ALREADY_ADDED: Final = "already_added"
REJECT_LIMIT_REACHED: Final = "limit_reached"

# ─── tier-1 settings (admin panel) + their pre-seed fallbacks ───
SETTING_MAX_RECIPIENTS = "invitation.max_recipients_per_ceremony"
DEFAULT_MAX_RECIPIENTS = 500

SETTING_IMPORT_MAX_ROWS = "invitation.import_max_rows"
DEFAULT_IMPORT_MAX_ROWS = 1000

# ─── dispatch tier-1 settings (ADR 0035; pricing reworked 1405/06/01) ───

# The whole price of a send is this fixed amount times the number of guests the
# host is sending to. One knob, set by the operator in the admin panel — there
# is no package catalogue and no per-order base fee any more (both were dropped
# when the model became "pay a flat amount per recipient").
SETTING_PER_RECIPIENT_FEE = "invitation.per_recipient_fee_rial"
DEFAULT_PER_RECIPIENT_FEE_RIAL = 50_000

# How many times the dispatcher retries a guest whose SMS did not go through.
# No longer a host-facing selector — it is an internal reliability cap the
# operator tunes, and it decides how many credits one recipient may consume.
SETTING_MAX_ATTEMPTS = "invitation.max_attempts"
DEFAULT_MAX_ATTEMPTS = 3

# Rendered-body ceiling. 70 is exactly one UCS-2 SMS segment — a Persian body
# past it costs the operator a second message per guest while every number in
# the UI stays the same (ADR 0035 §2).
SETTING_MAX_BODY_LENGTH = "invitation.max_body_length"
DEFAULT_MAX_BODY_LENGTH = 70

# An order that never reaches the gateway must not hold its recipients forever.
SETTING_ORDER_TTL_MINUTES = "invitation.order_payment_ttl_minutes"
DEFAULT_ORDER_TTL_MINUTES = 30

# How many recipients one dispatch pass handles, and how long a failed row
# waits before the next attempt.
SETTING_DISPATCH_BATCH = "invitation.dispatch_batch_size"
DEFAULT_DISPATCH_BATCH = 50

SETTING_RETRY_BACKOFF_SECONDS = "invitation.retry_backoff_seconds"
DEFAULT_RETRY_BACKOFF_SECONDS = 900

# Sample values the host's review screen and the admin's length check render
# with. Deliberately long: a template that fits these fits a real guest.
SAMPLE_GUEST_NAME = "محمدرضا حسینی‌نژاد"

# Column widths — these mirror `models.py` and exist so schema validation
# refuses a value the database would truncate. Tier 3 by nature: changing one
# is a migration, not a setting.
NAME_MAX_LEN = 100
PHONE_MAX_LEN = 20
