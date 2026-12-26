"""Pydantic schemas for message templates."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class MessageTemplateOut(BaseModel):
    id: int
    ceremony_type_id: int | None = None
    trigger_code: str
    body_fa: str
    is_active: bool
    notes: str | None = None
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class MessageTemplateListOut(BaseModel):
    items: list[MessageTemplateOut]
    total: int
    page: int
    page_size: int

    model_config = ConfigDict(from_attributes=True)


class MessageTemplateCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ceremony_type_id: int | None = None
    trigger_code: str = Field(..., min_length=2, max_length=60)
    body_fa: str = Field(..., min_length=1, max_length=2000)
    notes: str | None = None


class MessageTemplateUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    body_fa: str | None = Field(None, min_length=1, max_length=2000)
    is_active: bool | None = None
    notes: str | None = None


class MessageTemplatePreviewIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    body_fa: str = Field(..., min_length=1, max_length=2000)
    #: Which ceremony type's sample cast to render against. A ترحیم body rendered
    #: against wedding sample data shows «عروسی» inside a mourning message, so
    #: the panel always sends the template's own type — and for a template that
    #: has none, whichever type the admin is previewing it as.
    ceremony_type_id: int | None = None
    variables: dict[str, str] | None = None


class MessageTemplatePreviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rendered: str
    variables_used: dict[str, str]
    #: The type the cast was taken from — echoed back so the panel labels the
    #: rendered card with what it is actually showing.
    ceremony_type_code: str | None = None


class PlaceholderOut(BaseModel):
    """One ``{token}`` an admin may write into a template body."""

    model_config = ConfigDict(from_attributes=True)

    name: str
    triggers: list[str]
    #: Persian description of what the value is an alias for (DB column or derivation).
    source: str
    sample: str


class TriggerDocOut(BaseModel):
    """What one trigger is for, in the admin's own language.

    Answers the question an author actually has in front of an empty body box:
    when does this go out, to whom, and is it even an SMS. ``channel`` is a
    stable key (``sms`` / ``in_app`` / ``sms_in_app`` / ``sms_push``); the panel
    owns its Persian label, ``when`` and ``recipient`` are prose.
    """

    model_config = ConfigDict(from_attributes=True)

    code: str
    channel: str
    recipient: str
    when: str


class PlaceholderCatalogueOut(BaseModel):
    """Placeholder reference + the trigger codes the create form may offer."""

    model_config = ConfigDict(from_attributes=True)

    placeholders: list[PlaceholderOut]
    triggers: list[str]
    #: One entry per code in ``triggers``, same order — the editor's hints.
    trigger_docs: list[TriggerDocOut] = []
