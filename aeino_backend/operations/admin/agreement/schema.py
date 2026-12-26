"""Pydantic schemas for the admin agreement-document router (ADR 0026, AG-2)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field

from operations.legal.models import AGREEMENT_KEY_HOSTING


class AgreementListItem(BaseModel):
    """One agreement version in the admin list — metadata only, no content_html.

    Built from a CRUD row mapping that also carries content_html/content_hash;
    Pydantic's default ``extra='ignore'`` drops them so the list stays light.
    """

    id: int
    document_key: str
    version_number: int
    title: str | None
    original_filename: str
    status: str
    published_at: datetime | None
    created_by_admin_id: int | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AgreementOut(AgreementListItem):
    """Single agreement version including the rendered HTML (preview/upload)."""

    content_html: str
    content_hash: str

    @computed_field  # type: ignore[prop-decorator]
    @property
    def placeholder_mistakes(self) -> list[str]:
        """Placeholder-shaped text this version's body will never substitute.

        Computed from ``content_html`` on every read rather than stored, so it
        can never drift from what the renderer actually does. An admin who
        typed ``{{تاریخ روز}}`` instead of the real ``{signed_at_date}`` gets
        this back non-empty on upload/compose *and* every later preview, not
        just at authoring time.
        """
        from operations.legal.rendering import find_placeholder_mistakes

        return find_placeholder_mistakes(self.content_html)


class AgreementComposeIn(BaseModel):
    """Author a new version by typing/pasting its body, instead of uploading .docx.

    The body is markdown (plain text is valid markdown), rendered through the
    same sanitizer as the .docx path. This is the flow an operator reaches for
    when fixing a sentence — the upload path requires round-tripping through
    Word for a one-word change.
    """

    document_key: str = Field(default=AGREEMENT_KEY_HOSTING, min_length=1, max_length=64)
    title: str | None = Field(default=None, max_length=200)
    body_markdown: str = Field(min_length=1)


class AgreementSourceOut(BaseModel):
    """The editable source of one version, when it has one.

    Versions authored as text (or seeded from a template) keep their markdown in
    ``original_file``; the admin page loads it to start the next version from the
    current wording. ``source_markdown`` is null for .docx-uploaded versions —
    those are edited by downloading the original and re-uploading.
    """

    id: int
    document_key: str
    version_number: int
    title: str | None
    original_mime: str
    source_markdown: str | None


class ContractPlaceholderOut(BaseModel):
    """One ``{token}`` an admin may write into a contract body.

    Backs the reference table beside the composer — the only way an author
    discovers that a contract can name the host's own ceremony date instead of
    an example. ``source`` answers "an alias of what?"; ``sample`` shows the
    shape the value renders in.
    """

    name: str
    group: str
    group_label: str
    label: str
    source: str
    sample: str
    required: bool
