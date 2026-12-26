"""Gift-history-consent enum.

Defined in its own module so other operations (gift, profile) can import the
enum without pulling in the heavier SQLAlchemy User model. See ADR 0021.
"""

from enum import StrEnum


class GiftHistoryConsent(StrEnum):
    """State machine for the privacy contract on pre-registration gifts.

    Transitions allowed:
        NOT_ASKED    → SHOW_ALL | BLUR_PRE_REG
        BLUR_PRE_REG → REVEALED
        SHOW_ALL     → (terminal)
        REVEALED     → (terminal)

    See ADR 0021 § P3.
    """

    NOT_ASKED = "not_asked"
    SHOW_ALL = "show_all"
    BLUR_PRE_REG = "blur_pre_reg"
    REVEALED = "revealed"


ALLOWED_TRANSITIONS: dict[GiftHistoryConsent, set[GiftHistoryConsent]] = {
    GiftHistoryConsent.NOT_ASKED: {
        GiftHistoryConsent.SHOW_ALL,
        GiftHistoryConsent.BLUR_PRE_REG,
    },
    GiftHistoryConsent.BLUR_PRE_REG: {GiftHistoryConsent.REVEALED},
    GiftHistoryConsent.SHOW_ALL: set(),
    GiftHistoryConsent.REVEALED: set(),
}


REVEAL_CONFIRMATION_PHRASE = "هدایای قبلی را آشکار کن"
