"""CRUD layer for admin user management."""

from datetime import UTC, datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from operations.admin.auth.models import AdminUser
from operations.admin.rbac.models import AccessGroup, AccessGroupMember


async def crud_list_admin_users(
    db: AsyncSession, page: int, page_size: int
) -> tuple[list[dict[str, object]], int]:
    total = int((await db.execute(select(func.count(AdminUser.id)))).scalar_one())
    stmt = (
        select(
            AdminUser.id,
            AdminUser.email,
            AdminUser.phone,
            AdminUser.full_name,
            AdminUser.role,
            AdminUser.is_active,
            AdminUser.suspended_at,
            AdminUser.suspended_reason,
            AdminUser.last_login_at,
            AdminUser.last_login_ip,
            AdminUser.totp_enabled_at,
            AdminUser.force_password_change,
            AdminUser.force_totp_enroll,
            AdminUser.created_at,
        )
        .order_by(AdminUser.created_at.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    rows = (await db.execute(stmt)).mappings().all()
    users: list[dict[str, object]] = []
    for r in rows:
        d = dict(r)
        d["totp_enabled"] = d.pop("totp_enabled_at") is not None
        users.append(d)
    # Attach groups for the paginated subset only
    if users:
        ids = [int(u["id"]) for u in users]  # type: ignore[call-overload]  # RowMapping int
        grp_stmt = (
            select(AccessGroupMember.user_id, AccessGroup.name)
            .join(AccessGroup, AccessGroup.id == AccessGroupMember.group_id)
            .where(AccessGroupMember.user_id.in_(ids))
        )
        grp_rows = (await db.execute(grp_stmt)).mappings().all()
        by_user: dict[int, list[str]] = {}
        for g in grp_rows:
            by_user.setdefault(int(g["user_id"]), []).append(str(g["name"]))
        for u in users:
            u["groups"] = by_user.get(int(u["id"]), [])  # type: ignore[call-overload]  # RowMapping int
    return users, total


async def crud_get_admin_user(db: AsyncSession, user_id: int) -> dict[str, object] | None:
    stmt = select(
        AdminUser.id,
        AdminUser.email,
        AdminUser.phone,
        AdminUser.full_name,
        AdminUser.role,
        AdminUser.is_active,
        AdminUser.suspended_at,
        AdminUser.suspended_reason,
        AdminUser.last_login_at,
        AdminUser.last_login_ip,
        AdminUser.totp_enabled_at,
        AdminUser.force_password_change,
        AdminUser.force_totp_enroll,
        AdminUser.created_at,
    ).where(AdminUser.id == user_id)
    row = (await db.execute(stmt)).mappings().first()
    if not row:
        return None
    d = dict(row)
    d["totp_enabled"] = d.pop("totp_enabled_at") is not None
    return d


async def crud_email_exists(db: AsyncSession, email: str) -> bool:
    row = (await db.execute(select(AdminUser.id).where(AdminUser.email == email.lower()))).first()
    return row is not None


async def crud_create_admin_shell(
    db: AsyncSession,
    email: str,
    full_name: str,
    phone: str | None,
    role: str,
) -> int:
    """Insert the admin row with no password / TOTP, awaiting activation."""
    u = AdminUser(
        email=email.lower(),
        phone=phone,
        full_name=full_name,
        role=role,
        is_active=True,
        force_password_change=True,
        force_totp_enroll=True,
    )
    db.add(u)
    await db.flush()
    return int(u.id)


async def crud_update_admin_user(db: AsyncSession, user_id: int, values: dict[str, object]) -> bool:
    if values.get("suspended_reason"):
        values["suspended_at"] = datetime.now(UTC)
    elif "is_active" in values and values["is_active"] is True:
        values["suspended_at"] = None
        values["suspended_reason"] = None
    if not values:
        return True
    res = await db.execute(update(AdminUser).where(AdminUser.id == user_id).values(**values))
    return bool(res.rowcount)


async def crud_replace_group_memberships(
    db: AsyncSession, user_id: int, group_ids: list[int]
) -> None:
    await db.execute(delete(AccessGroupMember).where(AccessGroupMember.user_id == user_id))
    if not group_ids:
        return
    db.add_all(AccessGroupMember(user_id=user_id, group_id=gid) for gid in group_ids)
    await db.flush()


async def crud_count_super_admins(db: AsyncSession) -> int:
    return int(
        (
            await db.execute(
                select(__import__("sqlalchemy").func.count())
                .select_from(AdminUser)
                .where(AdminUser.role == "super_admin", AdminUser.is_active.is_(True))
            )
        ).scalar_one()
    )


async def crud_reset_totp(db: AsyncSession, user_id: int) -> bool:
    res = await db.execute(
        update(AdminUser)
        .where(AdminUser.id == user_id)
        .values(
            totp_secret_encrypted=None,
            totp_enabled_at=None,
            totp_recovery_codes=None,
            totp_failed_attempts=0,
            totp_locked_until=None,
            force_totp_enroll=True,
        )
    )
    return bool(res.rowcount)


async def crud_clear_password(db: AsyncSession, user_id: int) -> bool:
    res = await db.execute(
        update(AdminUser)
        .where(AdminUser.id == user_id)
        .values(password_hash=None, force_password_change=True)
    )
    return bool(res.rowcount)
