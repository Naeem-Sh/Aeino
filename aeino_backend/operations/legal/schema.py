"""Pydantic schemas for the legal module's public reads."""

from pydantic import BaseModel, ConfigDict


class PrivacyPolicyOut(BaseModel):
    """The currently-active privacy policy document (ADR 0026, document_key=privacy_policy).

    Same shape as ceremony.schema.LegalTermsOut — served from the immutable
    published row in ``agreement_documents`` so the admin-editable content and
    the host-accepted-terms content share one versioning system.
    """

    model_config = ConfigDict(from_attributes=True)

    document_id: int
    version: str
    title: str | None
    content_html: str
    content_hash: str
