"""Shared SQL predicates that decide which gift rows count as money.

A gift reaches ``status = "paid"`` in two unrelated ways:

* the gateway callback verifies a PaymentTransaction and flips every gift
  linked to it (``crud_mark_gifts_paid_by_transaction``) — money Aeino holds;
* the host records a cash gift received by hand (``svc_record_cash_gift``) —
  a record only. No money reached Aeino, the amount is whatever the host typed,
  and the row carries no ``payment_transaction_id``.

Every query that turns gifts into money — wallet balance, settlement
collection, refunds, finance reports, balance snapshots — must use
``gift_is_gateway_paid()``. Summing bare ``status == "paid"`` lets a host type a
cash gift and withdraw it from the platform's bank account.

``payment_transaction_id`` is written only by the server at gateway initiation
(``crud_set_payment_transaction``), never from request data, so its presence is
a server-controlled anchor. The predicate fails closed: a paid row without a
transaction is never money, whatever path produced it.

Record views (the host's gift list, ceremony stats) keep counting every paid
row — cash gifts are part of the host's ledger of who gave what. The test
``tests/operations/gift/test_paid_predicate_usage.py`` pins which call sites
may still use the bare status check.
"""

from sqlalchemy import ColumnElement, and_

from .models import Gift

GIFT_STATUS_PAID = "paid"
GIFT_STATUS_REFUNDED = "refunded"


def gift_is_gateway_backed() -> ColumnElement[bool]:
    """True for a gift tied to a payment transaction (not a host-recorded cash gift)."""
    return Gift.payment_transaction_id.is_not(None)


def gift_is_gateway_paid() -> ColumnElement[bool]:
    """True for a paid gift whose money actually arrived through the gateway."""
    return and_(Gift.status == GIFT_STATUS_PAID, gift_is_gateway_backed())
