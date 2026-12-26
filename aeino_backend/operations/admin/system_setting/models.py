"""SystemSetting model — key/value store for runtime-configurable values."""

from typing import Any

from sqlalchemy import Boolean, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, IntPK, TimestampMixin


class SystemSetting(Base, IntPK, TimestampMixin):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    label_fa: Mapped[str] = mapped_column(String(200), nullable=False)
    description_fa: Mapped[str | None] = mapped_column(Text, nullable=True)
    value_type: Mapped[str] = mapped_column(String(20), nullable=False, server_default="string")
    # value_type values: string | int | float | bool | json
    is_super_admin_only: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true"
    )
    is_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # Locked settings cannot be modified through the API (only via migrations).

    # Withdrawn from the admin Settings panel without being destroyed: the row
    # keeps its value, but it is neither listed nor writable. Used for keys whose
    # live source moved elsewhere (see _SUPERSEDED_BY_CONTENT_STUDIO in
    # service.py) — leaving them visible invites an admin to "fix" copy in a
    # panel that no longer feeds the site. Reversible by flipping the flag; the
    # rows are only dropped in a later, deliberate migration.
    is_hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
