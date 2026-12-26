"""Service layer for the legal / agreement-document module (ADR 0026).

Holds the pure transforms the foundation needs — HTML sanitization, content
hashing, markdown rendering (for the v1 seed) — plus the host-facing read of
the active agreement version. The docx→HTML upload pipeline (mammoth) lands in
the admin agreement module (AG-2); this layer only sanitizes whatever HTML it
is handed, so both the upload path and the seed funnel through one allow-list.
"""

import hashlib
import io
from typing import TYPE_CHECKING

import mammoth
import markdown as _markdown
import nh3
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error

from . import crud
from .models import AGREEMENT_KEY_HOSTING, AGREEMENT_KEY_PRIVACY_POLICY

if TYPE_CHECKING:
    from .schema import PrivacyPolicyOut

# Strict allow-list for stored agreement HTML — semantic text + tables only.
# No script/style/iframe/handlers (nh3 drops everything not listed) → neutralises
# stored XSS regardless of whether the HTML came from mammoth or markdown.
_ALLOWED_TAGS = {
    "p",
    "br",
    "hr",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "ul",
    "ol",
    "li",
    "strong",
    "em",
    "b",
    "i",
    "u",
    "s",
    "blockquote",
    "a",
    "table",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "th",
    "td",
    "pre",
    "code",
    "span",
    "div",
}
_ALLOWED_ATTRS = {
    "a": {"href", "title"},
    "th": {"colspan", "rowspan", "align"},
    "td": {"colspan", "rowspan", "align"},
}


def sanitize_agreement_html(raw_html: str) -> str:
    """Run untrusted HTML through the strict agreement allow-list (anti stored-XSS)."""
    return nh3.clean(
        raw_html,
        tags=_ALLOWED_TAGS,
        attributes=_ALLOWED_ATTRS,
        link_rel="noopener noreferrer",
    )


def compute_content_hash(content_html: str) -> str:
    """sha256 hex of the canonical (already-sanitized) HTML — the integrity anchor."""
    return hashlib.sha256(content_html.encode("utf-8")).hexdigest()


def markdown_to_html(markdown_text: str) -> str:
    """Render a markdown agreement body to sanitized HTML (used by the v1 seed)."""
    rendered = _markdown.markdown(markdown_text, extensions=["extra", "sane_lists"])
    return sanitize_agreement_html(rendered)


def docx_to_html(file_bytes: bytes) -> str:
    """Convert an uploaded .docx to sanitized semantic HTML (ADR 0026, AG-2).

    mammoth maps Word styles to semantic tags; the output then funnels through
    the same strict allow-list as the markdown seed path, so stored XSS is
    neutralised regardless of source. Conversion notes (``result.messages``)
    are intentionally dropped — the original .docx is kept as a BLOB for an
    exact record, and contractual fidelity is acceptable for plain legal text.
    """
    result = mammoth.convert_to_html(io.BytesIO(file_bytes))
    return sanitize_agreement_html(result.value)


async def svc_get_active_agreement(db: AsyncSession, document_key: str = AGREEMENT_KEY_HOSTING):
    """Return the active published agreement for a key (metadata + content_html).

    Raises 404 ``AGREEMENT_NOT_FOUND`` when no version is published yet — the
    host-facing serving path (AG-4) and admin reads rely on this single read.
    """
    row = await crud.crud_get_active_agreement(db, document_key)
    if row is None:
        raise app_error(404, ErrorCode.AGREEMENT_NOT_FOUND, document_key=document_key)
    return row


async def svc_get_active_privacy_policy(db: AsyncSession) -> "PrivacyPolicyOut":
    """Serve the currently-active privacy policy for the public page.

    Same AgreementDocument system as the hosting agreement (document_key=
    ``privacy_policy``) — an admin edit is only reflected once AG-3 (agreement
    management admin frontend) ships; until then the content stays whatever the
    v1 seed published.
    """
    from .schema import PrivacyPolicyOut

    row = await svc_get_active_agreement(db, AGREEMENT_KEY_PRIVACY_POLICY)
    return PrivacyPolicyOut(
        document_id=int(row["id"]),
        version=f"v{int(row['version_number'])}",
        title=row["title"],
        content_html=str(row["content_html"]),
        content_hash=str(row["content_hash"]),
    )
