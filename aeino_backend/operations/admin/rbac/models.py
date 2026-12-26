"""SQLAlchemy models for the RBAC system.

Tables:
  access_entities      — registry of controllable domain objects
  access_groups        — named permission group (e.g. "Finance", "Support read-only")
  access_group_perms   — (group, entity) → 6 activity flags
  access_group_members — junction (user × group)
"""

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import Base, IntPK, TimestampMixin

if TYPE_CHECKING:
    from operations.admin.auth.models import AdminUser


class AccessEntity(Base, IntPK, TimestampMixin):
    """A controllable domain object: 'gift', 'refund', 'formula', 'user', ..."""

    __tablename__ = "access_entities"

    key: Mapped[str] = mapped_column(String(60), unique=True, nullable=False, index=True)
    label_fa: Mapped[str] = mapped_column(String(120), nullable=False)
    description_fa: Mapped[str | None] = mapped_column(Text, nullable=True)

    permissions: Mapped[list["AccessGroupPermission"]] = relationship(
        back_populates="entity", cascade="all, delete-orphan", lazy="noload"
    )


class AccessGroup(Base, IntPK, TimestampMixin):
    """A named permission group. Users belong to zero or more groups."""

    __tablename__ = "access_groups"

    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    # Built-in groups are protected from deletion by name.
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    permissions: Mapped[list["AccessGroupPermission"]] = relationship(
        back_populates="group", cascade="all, delete-orphan", lazy="noload"
    )
    members: Mapped[list["AccessGroupMember"]] = relationship(
        back_populates="group", cascade="all, delete-orphan", lazy="noload"
    )


class AccessGroupPermission(Base, IntPK):
    """Permission matrix row — (group × entity) → six boolean activity flags."""

    __tablename__ = "access_group_permissions"

    group_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("access_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entity_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("access_entities.id", ondelete="CASCADE"), nullable=False, index=True
    )

    can_view: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    can_create: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    can_edit: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    can_delete: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    can_print: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    can_export: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    group: Mapped["AccessGroup"] = relationship(back_populates="permissions", lazy="noload")
    entity: Mapped["AccessEntity"] = relationship(back_populates="permissions", lazy="noload")

    __table_args__ = (UniqueConstraint("group_id", "entity_id", name="uq_access_group_perm"),)


class AccessGroupMember(Base, IntPK, TimestampMixin):
    """User membership in a permission group."""

    __tablename__ = "access_group_members"

    # Actor FK → admin_users (ADR 0039). Members of an access group are staff.
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("admin_users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    group_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("access_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )

    admin_user: Mapped["AdminUser"] = relationship(
        back_populates="access_group_memberships", lazy="noload"
    )
    group: Mapped["AccessGroup"] = relationship(back_populates="members", lazy="noload")

    __table_args__ = (UniqueConstraint("user_id", "group_id", name="uq_access_group_member"),)
