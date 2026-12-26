"""Service layer for message templates — CRUD + safe placeholder rendering.

Operates on the existing notification.models.MessageTemplate table.
"""

import re
from typing import TYPE_CHECKING, Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error
from operations.ceremony.models import CeremonyType
from operations.notification.placeholders import (
    ADMIN_EDITABLE_TRIGGERS,
    PLACEHOLDERS,
    preview_samples,
)
from operations.notification.templates import TRIGGER_DOCS, TRIGGER_INVITATION_GUEST

from .models import MessageTemplate
from .schema import (
    MessageTemplateListOut,
    PlaceholderCatalogueOut,
    PlaceholderOut,
    TriggerDocOut,
)

if TYPE_CHECKING:
    from .schema import MessageTemplateCreate, MessageTemplatePreviewIn, MessageTemplateUpdate


_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


async def svc_list_templates(
    db: AsyncSession,
    ceremony_type_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
) -> MessageTemplateListOut:
    count_base = select(func.count()).select_from(MessageTemplate)
    base = select(
        MessageTemplate.id,
        MessageTemplate.ceremony_type_id,
        MessageTemplate.trigger_code,
        MessageTemplate.body_fa,
        MessageTemplate.is_active,
        MessageTemplate.notes,
        MessageTemplate.updated_at,
    ).order_by(MessageTemplate.trigger_code, MessageTemplate.ceremony_type_id.nulls_first())
    if ceremony_type_id is not None:
        count_base = count_base.where(MessageTemplate.ceremony_type_id == ceremony_type_id)
        base = base.where(MessageTemplate.ceremony_type_id == ceremony_type_id)
    total = int((await db.execute(count_base)).scalar_one())
    stmt = base.limit(page_size).offset((page - 1) * page_size)
    rows = (await db.execute(stmt)).mappings().all()
    items = [
        {
            "id": r["id"],
            "ceremony_type_id": r["ceremony_type_id"],
            "trigger_code": r["trigger_code"],
            "body_fa": r["body_fa"],
            "is_active": r["is_active"],
            "notes": r["notes"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]
    from .schema import MessageTemplateOut

    return MessageTemplateListOut(
        items=[MessageTemplateOut(**i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )


async def _enforce_invitation_length(
    db: AsyncSession, *, trigger_code: str, body_fa: str, ceremony_type_id: int | None
) -> None:
    """Refuse an invitation body that renders longer than one SMS.

    Only ``invitation.guest`` is checked, and only ADR 0035 §2 explains why:
    it is the one template sent in bulk, so every character past the ceiling is
    multiplied by the guest count. The other triggers fire once per event and
    their length costs almost nothing.

    The check runs against the *rendered* body, not the raw one. A template of
    «{guest_name} عزیز، {ceremony_title}: {ceremony_url}» is 39 characters and
    renders to well past 70 — validating the raw string would be a ceiling that
    never fires. The sample cast is deliberately the long one, so a body that
    passes here fits a real guest rather than a convenient one.
    """
    if trigger_code != TRIGGER_INVITATION_GUEST:
        return

    from operations.invitation.constants import (
        DEFAULT_MAX_BODY_LENGTH,
        SETTING_MAX_BODY_LENGTH,
    )
    from operations.invitation.service import _read_int_setting

    max_length = await _read_int_setting(db, SETTING_MAX_BODY_LENGTH, DEFAULT_MAX_BODY_LENGTH)
    if max_length <= 0:
        max_length = DEFAULT_MAX_BODY_LENGTH

    ceremony_type_code: str | None = None
    if ceremony_type_id is not None:
        ceremony_type_code = (
            await db.execute(select(CeremonyType.code).where(CeremonyType.id == ceremony_type_id))
        ).scalar_one_or_none()

    samples = preview_samples(ceremony_type_code)
    rendered = _PLACEHOLDER_RE.sub(lambda m: samples.get(m.group(1), m.group(0)), body_fa)
    if len(rendered) > max_length:
        raise app_error(
            422,
            ErrorCode.INVITATION_MESSAGE_TOO_LONG,
            max_length=max_length,
            rendered_length=len(rendered),
            rendered=rendered,
        )


async def svc_create_template(
    db: AsyncSession,
    payload: "MessageTemplateCreate",
    user_id: int | None = None,
) -> dict[str, Any]:
    await _enforce_invitation_length(
        db,
        trigger_code=payload.trigger_code,
        body_fa=payload.body_fa,
        ceremony_type_id=payload.ceremony_type_id,
    )
    tpl = MessageTemplate(
        ceremony_type_id=payload.ceremony_type_id,
        trigger_code=payload.trigger_code,
        body_fa=payload.body_fa,
        is_active=True,
        notes=payload.notes,
    )
    db.add(tpl)
    try:
        await db.flush()
    except IntegrityError as err:
        raise app_error(409, ErrorCode.DB_INTEGRITY_ERROR) from err
    return {
        "id": int(tpl.id),
        "ceremony_type_id": tpl.ceremony_type_id,
        "trigger_code": tpl.trigger_code,
        "body_fa": tpl.body_fa,
        "is_active": True,
        "notes": tpl.notes,
        "updated_at": tpl.updated_at,
    }


async def svc_update_template(
    db: AsyncSession,
    template_id: int,
    payload: "MessageTemplateUpdate",
    user_id: int | None = None,
) -> None:
    values: dict[str, Any] = {}
    if payload.body_fa is not None:
        # Re-check on edit, not only on create: the ceiling is configurable and
        # a body edited past it is the same cost as one created past it.
        existing = (
            (
                await db.execute(
                    select(MessageTemplate.trigger_code, MessageTemplate.ceremony_type_id).where(
                        MessageTemplate.id == template_id
                    )
                )
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise app_error(404, ErrorCode.NOT_FOUND)
        await _enforce_invitation_length(
            db,
            trigger_code=str(existing["trigger_code"]),
            body_fa=payload.body_fa,
            ceremony_type_id=existing["ceremony_type_id"],
        )
        values["body_fa"] = payload.body_fa
    if payload.is_active is not None:
        values["is_active"] = payload.is_active
    if payload.notes is not None:
        values["notes"] = payload.notes
    if not values:
        return
    res = await db.execute(
        update(MessageTemplate).where(MessageTemplate.id == template_id).values(**values)
    )
    if not res.rowcount:
        raise app_error(404, ErrorCode.NOT_FOUND)


async def svc_delete_template(db: AsyncSession, template_id: int) -> None:
    res = await db.execute(delete(MessageTemplate).where(MessageTemplate.id == template_id))
    if not res.rowcount:
        raise app_error(404, ErrorCode.NOT_FOUND)


async def svc_render_preview(
    db: AsyncSession, payload: "MessageTemplatePreviewIn"
) -> dict[str, Any]:
    """Render a body against the sample cast of one ceremony type.

    The type is what makes the preview truthful. Template bodies are written
    per ceremony type — a ترحیم body says «یادبود» where a wedding body says
    «هدیه» — so rendering every one of them against a single wedding cast put
    the word «عروسی» inside the preview of a mourning message.

    An unresolvable ``ceremony_type_id`` is a 404 rather than a quiet fallback:
    the wrong cast is exactly the failure this endpoint exists to prevent.
    """
    ceremony_type_code: str | None = None
    if payload.ceremony_type_id is not None:
        ceremony_type_code = (
            await db.execute(
                select(CeremonyType.code).where(CeremonyType.id == payload.ceremony_type_id)
            )
        ).scalar_one_or_none()
        if ceremony_type_code is None:
            raise app_error(404, ErrorCode.NOT_FOUND)

    vars_supplied = preview_samples(ceremony_type_code)
    if payload.variables:
        vars_supplied.update(payload.variables)

    def _sub(m: re.Match[str]) -> str:
        # Same marker svc_render_body uses at dispatch time, so a token this
        # trigger has no value for looks in the preview exactly the way it
        # would look in the message the guest receives.
        return vars_supplied.get(m.group(1), "{?" + m.group(1) + "?}")

    rendered = _PLACEHOLDER_RE.sub(_sub, payload.body_fa)
    return {
        "rendered": rendered,
        "variables_used": vars_supplied,
        "ceremony_type_code": ceremony_type_code,
    }


def svc_get_placeholder_catalogue() -> PlaceholderCatalogueOut:
    """Every placeholder an admin may use, plus the triggers they may target.

    Static — read straight off the catalogue constant, no DB round-trip.
    """
    return PlaceholderCatalogueOut(
        placeholders=[
            PlaceholderOut(
                name=p.name,
                triggers=list(p.triggers),
                source=p.source,
                sample=p.sample,
            )
            for p in PLACEHOLDERS
        ],
        triggers=list(ADMIN_EDITABLE_TRIGGERS),
        trigger_docs=[
            TriggerDocOut(code=code, **TRIGGER_DOCS[code])
            for code in ADMIN_EDITABLE_TRIGGERS
            if code in TRIGGER_DOCS
        ],
    )
