"""Field-level audit logging for admin sensitive-data reads (finding L-6).

The per-request ``ActivityLogMiddleware`` row records that an admin hit a
path (actor + method + path + time), but for a financial system that is not
enough: «who viewed which IBAN / کد ملی, and when» has to be reconstructed
from path logs. This helper emits an explicit ``admin.view.*`` audit row from
a GET endpoint that reveals a host's bank card, national id, or IBAN, so the
question is answerable directly.

It goes through the same bounded, non-blocking queue as every other audit
event (``record_admin_action`` → ``enqueue_audit``), so a full queue drops the
event with a warning and never blocks — or fails — the read it describes.
"""

from typing import Any

from fastapi import Request

from net_utils import client_ip

from .writer import record_admin_action


async def record_admin_read(
    *,
    request: Request,
    admin: dict[str, object],
    action: str,
    resource_type: str,
    resource_id: int | None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Log an admin view of a sensitive field/record.

    ``action`` is an ``admin.view.*`` verb. ``resource_id`` is the subject
    whose data was revealed (the host user id for a PII read, the bank-card
    id for a single card), or ``None`` for a list read.
    """
    await record_admin_action(
        actor_user_id=int(str(admin["id"])),
        actor_role=str(admin.get("role")),
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        request_method=request.method,
        request_path=request.url.path,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
        metadata=metadata,
    )
