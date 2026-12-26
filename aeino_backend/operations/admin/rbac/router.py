"""RBAC router — /api/admin/rbac/*."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_admin_permission,
    require_super_admin,
)
from operations.admin.shared_schemas import MessageOkOut

from .schema import (
    EntityCreate,
    EntityOut,
    EntityUpdate,
    GroupCreate,
    GroupOut,
    GroupUpdate,
    MemberAdd,
    MemberBulkAdd,
    MemberOut,
    PermissionBulkUpsert,
    PermissionRowOut,
)
from .service import (
    svc_add_member,
    svc_bulk_add_members,
    svc_bulk_upsert_permissions,
    svc_create_entity,
    svc_create_group,
    svc_delete_entity,
    svc_delete_group,
    svc_get_group_permissions,
    svc_list_entities,
    svc_list_groups,
    svc_list_members,
    svc_remove_member,
    svc_update_entity,
    svc_update_group,
)

router = APIRouter(
    prefix="/api/admin/rbac",
    tags=["admin.rbac"],
    dependencies=[Depends(get_admin_user)],
)


# ────────── Entities ──────────


@router.get(
    "/entities",
    response_model=list[EntityOut],
    dependencies=[Depends(require_admin_permission("access_group"))],
)
async def list_entities(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[EntityOut]:
    rows = await svc_list_entities(db)
    return [EntityOut(**r) for r in rows]


@router.post(
    "/entities",
    response_model=EntityOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def create_entity(
    body: EntityCreate,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> EntityOut:
    ent = await svc_create_entity(db, body)
    return EntityOut(**ent)


@router.patch(
    "/entities",
    response_model=MessageOkOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def update_entity(
    body: EntityUpdate,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_update_entity(db, id, body)
    return MessageOkOut()


@router.delete(
    "/entities",
    response_model=MessageOkOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def delete_entity(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_delete_entity(db, id)
    return MessageOkOut()


# ────────── Groups ──────────


@router.get(
    "/groups",
    response_model=list[GroupOut],
    dependencies=[Depends(require_admin_permission("access_group"))],
)
async def list_groups(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    is_active: Annotated[bool | None, Query()] = None,
) -> list[GroupOut]:
    rows = await svc_list_groups(db, is_active)
    return [GroupOut(**r) for r in rows]


@router.post(
    "/groups",
    response_model=GroupOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def create_group(
    body: GroupCreate,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> GroupOut:
    grp = await svc_create_group(db, body)
    return GroupOut(
        id=int(grp["id"]),
        name=str(grp["name"]),
        is_active=True,
        is_system=False,
        member_count=0,
    )


@router.patch(
    "/groups",
    response_model=MessageOkOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def update_group(
    body: GroupUpdate,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_update_group(db, id, body)
    return MessageOkOut()


@router.delete(
    "/groups",
    response_model=MessageOkOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def delete_group(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_delete_group(db, id)
    return MessageOkOut()


# ────────── Permissions ──────────


@router.get(
    "/permissions",
    response_model=list[PermissionRowOut],
    dependencies=[Depends(require_admin_permission("access_group"))],
)
async def get_group_permissions(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    group_id: Annotated[int, Query(...)] = 0,
) -> list[PermissionRowOut]:
    rows = await svc_get_group_permissions(db, group_id)
    return [PermissionRowOut(**r) for r in rows]


@router.post(
    "/permissions/bulk",
    response_model=MessageOkOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def bulk_upsert_permissions(
    body: PermissionBulkUpsert,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> MessageOkOut:
    await svc_bulk_upsert_permissions(db, body)
    return MessageOkOut()


# ────────── Members ──────────


@router.get(
    "/members",
    response_model=list[MemberOut],
    dependencies=[Depends(require_admin_permission("access_group"))],
)
async def list_members(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    group_id: Annotated[int | None, Query()] = None,
    user_id: Annotated[int | None, Query()] = None,
) -> list[MemberOut]:
    rows = await svc_list_members(db, group_id, user_id)
    return [MemberOut(**r) for r in rows]


@router.post(
    "/members",
    response_model=MemberOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def add_member(
    body: MemberAdd,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> MemberOut:
    m = await svc_add_member(db, body)
    return MemberOut(**m)


@router.post(
    "/members/bulk",
    response_model=list[MemberOut],
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def bulk_add_members(
    body: MemberBulkAdd,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[MemberOut]:
    rows = await svc_bulk_add_members(db, body)
    return [MemberOut(**r) for r in rows]


@router.delete(
    "/members",
    response_model=MessageOkOut,
    dependencies=[Depends(require_admin_csrf), Depends(require_super_admin)],
)
async def remove_member(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_remove_member(db, id)
    return MessageOkOut()
