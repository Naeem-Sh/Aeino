"""Service layer for the RBAC system."""

import logging
from typing import TYPE_CHECKING, Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error

from .crud import (
    crud_add_member,
    crud_bulk_upsert_permissions,
    crud_create_entity,
    crud_create_group,
    crud_delete_entity,
    crud_delete_group,
    crud_get_entity_by_key,
    crud_get_group_by_name,
    crud_get_group_permissions,
    crud_get_member_by_id,
    crud_list_entities,
    crud_list_groups,
    crud_list_members,
    crud_remove_member,
    crud_resolve_user_permissions,
    crud_update_entity,
    crud_update_group,
)

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from .schema import (
        EntityCreate,
        EntityUpdate,
        GroupCreate,
        GroupUpdate,
        MemberAdd,
        MemberBulkAdd,
        PermissionBulkUpsert,
    )


# ────────────── Entities ──────────────


async def svc_list_entities(db: AsyncSession) -> list[dict[str, Any]]:
    return await crud_list_entities(db)


async def svc_create_entity(db: AsyncSession, payload: "EntityCreate") -> dict[str, Any]:
    try:
        ent = await crud_create_entity(db, payload.key, payload.label_fa, payload.description_fa)
    except IntegrityError as err:
        raise app_error(409, ErrorCode.ACCESS_ENTITY_KEY_TAKEN) from err
    return ent


async def svc_update_entity(db: AsyncSession, entity_id: int, payload: "EntityUpdate") -> None:
    ok = await crud_update_entity(db, entity_id, payload.label_fa, payload.description_fa)
    if not ok:
        raise app_error(404, ErrorCode.ACCESS_ENTITY_NOT_FOUND)


async def svc_delete_entity(db: AsyncSession, entity_id: int) -> None:
    ok = await crud_delete_entity(db, entity_id)
    if not ok:
        raise app_error(404, ErrorCode.ACCESS_ENTITY_NOT_FOUND)


# ────────────── Groups ──────────────


async def svc_list_groups(db: AsyncSession, is_active: bool | None = None) -> list[dict[str, Any]]:
    return await crud_list_groups(db, is_active)


async def svc_create_group(db: AsyncSession, payload: "GroupCreate") -> dict[str, Any]:
    if await crud_get_group_by_name(db, payload.name):
        raise app_error(409, ErrorCode.ACCESS_GROUP_NAME_TAKEN)
    return await crud_create_group(db, payload.name, payload.description)


async def svc_update_group(db: AsyncSession, group_id: int, payload: "GroupUpdate") -> None:
    ok = await crud_update_group(db, group_id, payload.name, payload.description, payload.is_active)
    if not ok:
        raise app_error(404, ErrorCode.ACCESS_GROUP_NOT_FOUND)


async def svc_delete_group(db: AsyncSession, group_id: int) -> None:
    ok = await crud_delete_group(db, group_id)
    if not ok:
        raise app_error(404, ErrorCode.ACCESS_GROUP_NOT_FOUND)


# ────────────── Permissions ──────────────


async def svc_get_group_permissions(db: AsyncSession, group_id: int) -> list[dict[str, Any]]:
    return await crud_get_group_permissions(db, group_id)


async def svc_bulk_upsert_permissions(db: AsyncSession, payload: "PermissionBulkUpsert") -> None:
    try:
        await crud_bulk_upsert_permissions(
            db,
            payload.group_id,
            [p.model_dump() for p in payload.permissions],
        )
    except IntegrityError as err:
        # A stale/nonexistent group_id (or entity_id) fails the FK on insert —
        # surface it the same way every other RBAC mutation reports a missing
        # target instead of leaking an unhandled 500.
        raise app_error(404, ErrorCode.ACCESS_GROUP_NOT_FOUND) from err


# ────────────── Members ──────────────


async def svc_list_members(
    db: AsyncSession,
    group_id: int | None = None,
    user_id: int | None = None,
) -> list[dict[str, Any]]:
    return await crud_list_members(db, group_id=group_id, user_id=user_id)


async def svc_add_member(db: AsyncSession, payload: "MemberAdd") -> dict[str, Any]:
    try:
        m = await crud_add_member(db, payload.user_id, payload.group_id)
    except IntegrityError as err:
        raise app_error(409, ErrorCode.DB_INTEGRITY_ERROR) from err
    row = await crud_get_member_by_id(db, int(m["id"]))  # type: ignore[call-overload]
    return row if row else m


async def svc_bulk_add_members(db: AsyncSession, payload: "MemberBulkAdd") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for uid in payload.user_ids:
        try:
            m = await crud_add_member(db, uid, payload.group_id)
        except IntegrityError:
            logger.debug("rbac: user %d already in group %d — skip", uid, payload.group_id)
            continue
        row = await crud_get_member_by_id(db, int(m["id"]))  # type: ignore[call-overload]
        out.append(row if row else m)
    return out


async def svc_remove_member(db: AsyncSession, member_id: int) -> None:
    ok = await crud_remove_member(db, member_id)
    if not ok:
        raise app_error(404, ErrorCode.ACCESS_MEMBERSHIP_NOT_FOUND)


# ────────────── Permission resolution ──────────────


async def svc_resolve_user_permissions(
    db: AsyncSession, user_id: int
) -> dict[str, dict[str, bool]]:
    return await crud_resolve_user_permissions(db, user_id)


async def svc_user_has_permission(
    db: AsyncSession,
    user_id: int,
    entity_key: str,
    activity: str,
) -> bool:
    """Return True if any of the user's active groups grants the activity on the entity."""
    if activity not in {
        "can_view",
        "can_create",
        "can_edit",
        "can_delete",
        "can_print",
        "can_export",
    }:
        return False
    matrix = await crud_resolve_user_permissions(db, user_id)
    row = matrix.get(entity_key)
    if not row:
        return False
    return bool(row.get(activity, False))


# ────────────── Seed defaults ──────────────


DEFAULT_ENTITIES: list[tuple[str, str, str]] = [
    # (key, label_fa, description_fa)
    ("admin_user", "کاربر ادمین", "کاربران پشتیبانی و ادمین آیینو"),
    ("access_group", "گروه دسترسی", "گروه‌های مجوز ادمین"),
    ("ceremony", "مراسم", "تمام مراسم‌ها — مدیریت متمرکز"),
    (
        "ceremony_agreement",
        "توافق‌نامه‌ی میزبانی",
        "آپلود، انتشار و آرشیو نسخه‌های متن توافق‌نامه‌ی میزبانی (ADR 0026)",
    ),
    ("gift", "هدیه", "تراکنش‌های هدیه"),
    ("refund", "بازگشت وجه", "بازگردانی هدیه (Refund)"),
    ("settlement", "تسویه", "تسویه‌های میزبان"),
    ("user", "کاربر", "کاربران معمولی (host/guest)"),
    ("audit_log", "گزارش رویداد", "audit log فقط-خواندنی"),
    ("system_setting", "تنظیمات سیستم", "تنظیمات قابل تغییر runtime"),
    ("formula", "فرمول کارمزد", "فرمول‌های کارمزد و محاسبات داینامیک"),
    ("message_template", "قالب پیامک", "قالب‌های پیامک تراکنشی"),
    ("acc_account", "سرفصل حسابداری", "نمودار حساب‌های (Chart of Accounts)"),
    ("acc_journal", "سند حسابداری", "سندهای حسابداری (Journal Entries)"),
    (
        "verification_override",
        "بازنگری احراز",
        "اوریراید دستی هویت میزبان، استعلام فوت و تطبیق نام شبا — برای زمانی که سرویس‌های بیرونی پاسخ نمی‌دهند یا اشتباه پاسخ داده‌اند",  # noqa: E501
    ),
    ("finance_dashboard", "داشبورد مالی", "خلاصه درآمدها — setup fee، کارمزد هدیه، تعداد مراسم"),
    ("ops_dashboard", "داشبورد عملیات", "وضعیت درگاه پرداخت و بهداشت سرویس‌ها"),
    (
        "host_user_mgmt",
        "مدیریت کاربران میزبان",
        "جستجو، مشاهده جزئیات، و تعلیق/رفع تعلیق کاربران میزبان",
    ),
    (
        "theme_config",
        "تنظیمات استایل سراسری",
        "رنگ‌ها، فونت، شعاع گوشه و پالت رنگی آیین‌های جشن و سوگ — فقط super_admin",
    ),
    ("user_journey", "پرونده کاربری", "مشاهده تاریخچه کامل فعالیت یک کاربر میزبان"),
    ("support_ticket", "تیکت پشتیبانی", "تیکت‌های پشتیبانی کاربران و گفتگوی مرتبط"),
    (
        "judicial_report",
        "گزارش قضایی",
        "گزارش جامع جهت استفاده مراجع قضایی — شامل کلیه مراسم، هدایا و تسویه‌ها",
    ),
    ("finance_reconcile", "تطبیق مالی", "مقایسه رکوردهای هدیه با تراکنش‌های تأییدشده درگاه"),
    (
        "suspicious_profile",
        "پروفایل مشکوک",
        "صف بررسی پروفایل‌های مشکوک به تقلب و تصمیم تأیید/رد آن‌ها",
    ),
]


async def svc_seed_default_entities(db: AsyncSession) -> int:
    """Ensure all default access entities exist. Idempotent. Returns inserted count."""
    inserted = 0
    for key, label, desc in DEFAULT_ENTITIES:
        existing = await crud_get_entity_by_key(db, key)
        if existing is None:
            await crud_create_entity(db, key, label, desc)
            inserted += 1
    return inserted
