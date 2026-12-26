"""Pydantic schemas for the RBAC module."""

from pydantic import BaseModel, ConfigDict, Field

# ────────────────────────── Access Entity ──────────────────────────


class EntityOut(BaseModel):
    id: int
    key: str
    label_fa: str
    description_fa: str | None = None
    model_config = ConfigDict(from_attributes=True)


class EntityCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    key: str = Field(..., min_length=2, max_length=60, pattern=r"^[a-z][a-z0-9_.]*$")
    label_fa: str = Field(..., min_length=1, max_length=120)
    description_fa: str | None = None


class EntityUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    label_fa: str | None = Field(None, min_length=1, max_length=120)
    description_fa: str | None = None


# ────────────────────────── Access Group ───────────────────────────


class GroupOut(BaseModel):
    id: int
    name: str
    description: str | None = None
    is_active: bool
    is_system: bool
    member_count: int = 0
    model_config = ConfigDict(from_attributes=True)


class GroupCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(..., min_length=2, max_length=120)
    description: str | None = None


class GroupUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = Field(None, min_length=2, max_length=120)
    description: str | None = None
    is_active: bool | None = None


# ────────────────────── Group × Entity Permission ──────────────────


class PermissionRow(BaseModel):
    model_config = ConfigDict(extra="ignore")

    entity_id: int
    can_view: bool = False
    can_create: bool = False
    can_edit: bool = False
    can_delete: bool = False
    can_print: bool = False
    can_export: bool = False


class PermissionRowOut(PermissionRow):
    id: int | None = None
    entity_key: str
    entity_label_fa: str
    model_config = ConfigDict(from_attributes=True)


class PermissionBulkUpsert(BaseModel):
    model_config = ConfigDict(extra="ignore")

    group_id: int
    permissions: list[PermissionRow]


# ────────────────────── Group Membership ───────────────────────────


class MemberOut(BaseModel):
    id: int
    user_id: int
    group_id: int
    user_full_name: str | None = None
    user_email: str | None = None
    user_phone: str | None = None
    group_name: str | None = None
    model_config = ConfigDict(from_attributes=True)


class MemberAdd(BaseModel):
    model_config = ConfigDict(extra="ignore")

    user_id: int
    group_id: int


class MemberBulkAdd(BaseModel):
    model_config = ConfigDict(extra="ignore")

    group_id: int
    user_ids: list[int] = Field(..., min_length=1, max_length=100)
