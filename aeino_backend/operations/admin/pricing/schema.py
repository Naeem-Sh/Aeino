"""Pydantic schemas for the admin pricing module."""

from pydantic import BaseModel, Field, model_validator

from operations.gift.commission import COMMISSION_MODE_FORMULA, COMMISSION_MODE_SIMPLE

# Upper bound for the percentage field. Not a business decision about the right
# fee — a guard against a typo ("20" meant as 2.0) charging a guest a fifth of
# their gift. An operator who genuinely wants more must use formula mode, which
# is an explicit choice rather than a slip.
MAX_COMMISSION_PERCENT = 20.0


class PricingOut(BaseModel):
    """Every number a gift's price depends on, as one object."""

    commission_mode: str
    commission_fixed_rial: int
    commission_percent: float
    commission_min_rial: int
    commission_max_rial: int
    gift_min_amount_rial: int
    gift_max_amount_rial: int
    refund_auto_approval_threshold_rial: int
    # True when formula mode is selected AND a published expression exists. The
    # card warns when it does not: formula mode with no active version silently
    # prices every gift by the simple rule instead.
    formula_active: bool
    formula_expression: str | None


class PricingUpdate(BaseModel):
    """Replace the whole rule. Partial updates are not offered on purpose — a
    min above a max, or a mode switch without the numbers behind it, is only
    catchable when the fields arrive together.
    """

    commission_mode: str = Field(pattern=f"^({COMMISSION_MODE_SIMPLE}|{COMMISSION_MODE_FORMULA})$")
    commission_fixed_rial: int = Field(ge=0)
    commission_percent: float = Field(ge=0, le=MAX_COMMISSION_PERCENT)
    commission_min_rial: int = Field(ge=0)
    commission_max_rial: int = Field(ge=0)  # 0 = no ceiling
    gift_min_amount_rial: int = Field(gt=0)
    gift_max_amount_rial: int = Field(gt=0)
    refund_auto_approval_threshold_rial: int = Field(ge=0)

    @model_validator(mode="after")
    def _check_ranges(self) -> "PricingUpdate":
        if self.commission_max_rial and self.commission_max_rial < self.commission_min_rial:
            raise ValueError("commission_max_rial must be ≥ commission_min_rial (or 0 for no cap)")
        if self.gift_max_amount_rial < self.gift_min_amount_rial:
            raise ValueError("gift_max_amount_rial must be ≥ gift_min_amount_rial")
        return self


class PricingPreviewIn(BaseModel):
    """Ask what a gift of this size would cost under the *saved* rule."""

    amount_rial: int = Field(gt=0)
    ceremony_type: str = Field(default="wedding", max_length=40)
    is_proxy_gift: bool = False


class PricingPreviewOut(BaseModel):
    amount_rial: int
    commission_rial: int
    total_rial: int
    # Which branch produced the number — so the card can say "the formula
    # errored, this is the simple rule" instead of showing an unexplained figure.
    source: str
