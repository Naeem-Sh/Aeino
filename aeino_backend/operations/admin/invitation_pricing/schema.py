"""Pydantic schemas for the admin invitation-pricing module.

Reworked 1405/06/01: the price of a send is now a single flat amount per
recipient, so this editor manages one money field plus the internal retry cap —
there is no package catalogue and no per-order base fee any more.
"""

from pydantic import BaseModel, Field

# Guard, not a business decision: the retry cap bounds how many credits one
# guest may consume, so a typo of an extra zero would let one recipient drain a
# whole order. Ten attempts is already far past anything a real send needs.
MAX_ATTEMPTS_CEILING = 10


class InvitationPricingOut(BaseModel):
    """What a host pays to send guest invitations, as one object."""

    #: Flat charge per recipient (rials). The whole order total is this times
    #: the number of pending guests.
    per_recipient_fee_rial: int
    #: How many times a failed guest is retried — internal reliability cap, not
    #: a host-facing selector.
    max_attempts: int


class InvitationPricingUpdate(BaseModel):
    """Replace both settings at once. A zero fee is allowed on purpose — an
    operator may want to run the feature free for a while."""

    per_recipient_fee_rial: int = Field(ge=0)
    max_attempts: int = Field(ge=1, le=MAX_ATTEMPTS_CEILING)
