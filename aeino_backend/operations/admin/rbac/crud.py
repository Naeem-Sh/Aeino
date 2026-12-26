"""CRUD layer for the RBAC system."""

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from operations.admin.auth.models import AdminUser

from .models import AccessEntity, AccessGroup, AccessGroupMember, AccessGroupPermission

# ─────────────── Entity ───────────────


async def crud_list_entities(db: AsyncSession) -> list[dict[str, object]]:
    stmt = (
        select(
            AccessEntity.id, AccessEntity.key, AccessEntity.label_fa, AccessEntity.description_fa
        )
        .order_by(AccessEntity.key)
        .limit(200)
    )
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


async def crud_get_entity_by_key(db: AsyncSession, key: str) -> dict[str, object] | None:
    stmt = select(AccessEntity.id, AccessEntity.key, AccessEntity.label_fa).where(
        AccessEntity.key == key
    )
    row = (await db.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def crud_create_entity(
    db: AsyncSession, key: str, label_fa: str, description_fa: str | None
) -> dict[str, object]:
    entity = AccessEntity(key=key, label_fa=label_fa, description_fa=description_fa)
    db.add(entity)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise exc
    return {
        "id": entity.id,
        "key": entity.key,
        "label_fa": entity.label_fa,
        "description_fa": entity.description_fa,
    }


async def crud_update_entity(
    db: AsyncSession, entity_id: int, label_fa: str | None, description_fa: str | None
) -> bool:
    values: dict[str, object] = {}
    if label_fa is not None:
        values["label_fa"] = label_fa
    if description_fa is not None:
        values["description_fa"] = description_fa
    if not values:
        return True
    result = await db.execute(
        update(AccessEntity).where(AccessEntity.id == entity_id).values(**values)
    )
    return bool(result.rowcount)


async def crud_delete_entity(db: AsyncSession, entity_id: int) -> bool:
    result = await db.execute(delete(AccessEntity).where(AccessEntity.id == entity_id))
    return bool(result.rowcount)


# ─────────────── Group ───────────────


async def crud_list_groups(
    db: AsyncSession, is_active: bool | None = None
) -> list[dict[str, object]]:
    stmt = (
        select(
            AccessGroup.id,
            AccessGroup.name,
            AccessGroup.description,
            AccessGroup.is_active,
            AccessGroup.is_system,
            func.count(AccessGroupMember.id).label("member_count"),
        )
        .outerjoin(AccessGroupMember, AccessGroupMember.group_id == AccessGroup.id)
        .group_by(AccessGroup.id)
    )
    if is_active is not None:
        stmt = stmt.where(AccessGroup.is_active == is_active)
    stmt = stmt.order_by(AccessGroup.name).limit(200)
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


async def crud_get_group_by_name(db: AsyncSession, name: str) -> dict[str, object] | None:
    stmt = select(AccessGroup.id, AccessGroup.name, AccessGroup.is_system).where(
        AccessGroup.name == name
    )
    row = (await db.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def crud_create_group(
    db: AsyncSession, name: str, description: str | None
) -> dict[str, object]:
    grp = AccessGroup(name=name, description=description, is_active=True, is_system=False)
    db.add(grp)
    await db.flush()
    return {"id": grp.id, "name": grp.name}


async def crud_update_group(
    db: AsyncSession,
    group_id: int,
    name: str | None,
    description: str | None,
    is_active: bool | None,
) -> bool:
    values: dict[str, object] = {}
    if name is not None:
        values["name"] = name
    if description is not None:
        values["description"] = description
    if is_active is not None:
        values["is_active"] = is_active
    if not values:
        return True
    result = await db.execute(
        update(AccessGroup).where(AccessGroup.id == group_id).values(**values)
    )
    return bool(result.rowcount)


async def crud_delete_group(db: AsyncSession, group_id: int) -> bool:
    # Refuse to delete a system group
    sys_check = await db.execute(select(AccessGroup.is_system).where(AccessGroup.id == group_id))
    sys = sys_check.scalar_one_or_none()
    if sys is None:
        return False
    if bool(sys):
        return False
    result = await db.execute(delete(AccessGroup).where(AccessGroup.id == group_id))
    return bool(result.rowcount)


# ─────────────── Permission matrix ───────────────


async def crud_get_group_permissions(db: AsyncSession, group_id: int) -> list[dict[str, object]]:
    """Return a row per entity, with the group's flags (or all False if none)."""
    stmt = (
        select(
            AccessEntity.id.label("entity_id"),
            AccessEntity.key.label("entity_key"),
            AccessEntity.label_fa.label("entity_label_fa"),
            AccessGroupPermission.id,
            func.coalesce(AccessGroupPermission.can_view, False).label("can_view"),
            func.coalesce(AccessGroupPermission.can_create, False).label("can_create"),
            func.coalesce(AccessGroupPermission.can_edit, False).label("can_edit"),
            func.coalesce(AccessGroupPermission.can_delete, False).label("can_delete"),
            func.coalesce(AccessGroupPermission.can_print, False).label("can_print"),
            func.coalesce(AccessGroupPermission.can_export, False).label("can_export"),
        )
        .outerjoin(
            AccessGroupPermission,
            (AccessGroupPermission.entity_id == AccessEntity.id)
            & (AccessGroupPermission.group_id == group_id),
        )
        .order_by(AccessEntity.key)
        .limit(200)
    )
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


async def crud_bulk_upsert_permissions(
    db: AsyncSession,
    group_id: int,
    rows: list[dict[str, object]],
) -> None:
    """Replace all permissions for the group with the provided rows."""
    await db.execute(
        delete(AccessGroupPermission).where(AccessGroupPermission.group_id == group_id)
    )
    if not rows:
        return
    db.add_all(
        AccessGroupPermission(
            group_id=group_id,
            entity_id=int(r["entity_id"]),  # type: ignore[call-overload]  # RowMapping int
            can_view=bool(r.get("can_view", False)),
            can_create=bool(r.get("can_create", False)),
            can_edit=bool(r.get("can_edit", False)),
            can_delete=bool(r.get("can_delete", False)),
            can_print=bool(r.get("can_print", False)),
            can_export=bool(r.get("can_export", False)),
        )
        for r in rows
    )
    await db.flush()


# ─────────────── Membership ───────────────


async def crud_list_members(
    db: AsyncSession,
    group_id: int | None = None,
    user_id: int | None = None,
) -> list[dict[str, object]]:
    stmt = (
        select(
            AccessGroupMember.id,
            AccessGroupMember.user_id,
            AccessGroupMember.group_id,
            AdminUser.full_name.label("user_full_name"),
            AdminUser.email.label("user_email"),
            AdminUser.phone.label("user_phone"),
            AccessGroup.name.label("group_name"),
        )
        .join(AdminUser, AdminUser.id == AccessGroupMember.user_id)
        .join(AccessGroup, AccessGroup.id == AccessGroupMember.group_id)
        .order_by(AccessGroupMember.id.desc())
    )
    if group_id is not None:
        stmt = stmt.where(AccessGroupMember.group_id == group_id)
    if user_id is not None:
        stmt = stmt.where(AccessGroupMember.user_id == user_id)
    stmt = stmt.limit(200)
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


async def crud_add_member(db: AsyncSession, user_id: int, group_id: int) -> dict[str, object]:
    member = AccessGroupMember(user_id=user_id, group_id=group_id)
    db.add(member)
    await db.flush()
    return {"id": member.id, "user_id": member.user_id, "group_id": member.group_id}


async def crud_get_member_by_id(db: AsyncSession, member_id: int) -> dict[str, object] | None:
    """Fetch a single group-member row joined with user and group names."""
    stmt = (
        select(
            AccessGroupMember.id,
            AccessGroupMember.user_id,
            AccessGroupMember.group_id,
            AdminUser.full_name.label("user_full_name"),
            AdminUser.email.label("user_email"),
            AdminUser.phone.label("user_phone"),
            AccessGroup.name.label("group_name"),
        )
        .join(AdminUser, AdminUser.id == AccessGroupMember.user_id)
        .join(AccessGroup, AccessGroup.id == AccessGroupMember.group_id)
        .where(AccessGroupMember.id == member_id)
    )
    row = (await db.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def crud_remove_member(db: AsyncSession, member_id: int) -> bool:
    result = await db.execute(delete(AccessGroupMember).where(AccessGroupMember.id == member_id))
    return bool(result.rowcount)


# ─────────────── Permission resolution ───────────────


async def crud_resolve_user_permissions(
    db: AsyncSession, user_id: int
) -> dict[str, dict[str, bool]]:
    """Return {entity_key: {can_view, can_create, ...}} merging all active groups."""
    stmt = (
        select(
            AccessEntity.key,
            func.bool_or(AccessGroupPermission.can_view).label("can_view"),
            func.bool_or(AccessGroupPermission.can_create).label("can_create"),
            func.bool_or(AccessGroupPermission.can_edit).label("can_edit"),
            func.bool_or(AccessGroupPermission.can_delete).label("can_delete"),
            func.bool_or(AccessGroupPermission.can_print).label("can_print"),
            func.bool_or(AccessGroupPermission.can_export).label("can_export"),
        )
        .select_from(AccessGroupPermission)
        .join(AccessGroup, AccessGroup.id == AccessGroupPermission.group_id)
        .join(AccessGroupMember, AccessGroupMember.group_id == AccessGroup.id)
        .join(AccessEntity, AccessEntity.id == AccessGroupPermission.entity_id)
        .where(
            AccessGroupMember.user_id == user_id,
            AccessGroup.is_active.is_(True),
        )
        .group_by(AccessEntity.key)
    )
    rows = (await db.execute(stmt)).mappings().all()
    return {
        str(r["key"]): {
            "can_view": bool(r["can_view"]),
            "can_create": bool(r["can_create"]),
            "can_edit": bool(r["can_edit"]),
            "can_delete": bool(r["can_delete"]),
            "can_print": bool(r["can_print"]),
            "can_export": bool(r["can_export"]),
        }
        for r in rows
    }
