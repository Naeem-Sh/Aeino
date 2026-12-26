"""Database bootstrap — executed once per deploy by the `migrate` container.

Logic:
  Fresh DB  → Base.metadata.create_all()  then  alembic stamp head
  Existing  → alembic upgrade head  (applies only new migrations)

After schema is up-to-date, the least-privilege runtime role is re-granted and the
APP_DB_USER login refreshed (db_roles.py — api/worker/scheduler never hold the owner
credential), then idempotent seed routines run:
  - ceremony_types
  - access_entities (RBAC registry)
  - super_admin_full_access access_group + permissions
  - default chart of accounts
  - formula templates (commission.gift, gift.suggested_amount)
  - system_settings defaults
"""

import asyncio
import logging
import sys
from datetime import UTC

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

# All model modules MUST be imported so Base.metadata is fully populated.
import operations.admin.accounting.models
import operations.admin.audit.models
import operations.admin.auth.models
import operations.admin.formula.models
import operations.admin.identity_suspension.models
import operations.admin.ip_blocklist.models

# message_template_mgmt re-exports notification.models.MessageTemplate — no separate model
import operations.admin.rbac.models
import operations.admin.refund.models
import operations.admin.suspicious_profile.models
import operations.admin.system_setting.models
import operations.auth.models
import operations.bank_card.models
import operations.ceremony.models
import operations.ceremony_report.models
import operations.gift.models
import operations.invitation.models
import operations.kyc.models
import operations.legal.models
import operations.notification.models
import operations.payment.models
import operations.settlement.models
import operations.site_content.models
import operations.support.models  # noqa: F401
from db_roles import RUNTIME_ROLE, apply_runtime_grants, ensure_runtime_login
from models import Base
from settings import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-5s  %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("migrate")
# alembic.ini's fileConfig resets the *root* logger to WARN when
# `alembic upgrade head` runs, which used to silence every line this script
# logged afterwards — the entire seed/backfill phase went missing from the
# deploy log on any existing database. Pinning this logger's own level (and
# keeping it non-propagating-safe via the basicConfig handler above) makes the
# rest of the run visible regardless of what alembic does to the root logger.
log.setLevel(logging.INFO)


async def _alembic_table_exists() -> bool:
    """True if alembic_version exists — signals a previously managed DB."""
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            row = await conn.execute(
                text(
                    "SELECT EXISTS ("
                    "  SELECT 1 FROM information_schema.tables"
                    "  WHERE table_schema = 'public'"
                    "  AND table_name = 'alembic_version'"
                    ")"
                )
            )
            return bool(row.scalar())
    finally:
        await engine.dispose()


async def _create_schema() -> None:
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    finally:
        await engine.dispose()


def _alembic_stamp_head() -> None:
    cfg = Config("alembic.ini")
    command.stamp(cfg, "head")


def _alembic_upgrade_head() -> None:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")


async def _provision_runtime_role() -> None:
    """Grant aeino_runtime on the current schema and create/refresh the APP_DB_USER login
    the runtime services connect with (db_roles.py). One transaction: a failure leaves
    the previous grants in place and fails the deploy, so api never starts against a
    role that does not exist or is over-privileged."""
    if not settings.app_db_user or not settings.app_db_password:
        raise RuntimeError(
            "APP_DB_USER and APP_DB_PASSWORD are required: api/worker/scheduler log in as "
            "that least-privilege role (docs/DEPLOYMENT_GUIDE.rtl.md)"
        )
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await apply_runtime_grants(conn)
            await ensure_runtime_login(conn, settings.app_db_user, settings.app_db_password)
    finally:
        await engine.dispose()
    log.info("    Runtime role %s ready for login %s", RUNTIME_ROLE, settings.app_db_user)


_DEFAULT_CEREMONY_TYPES = [
    # Per ADR 0027, ceremony types are statically locked to exactly these two
    # rows for phase 1 — no admin path exists to add/enable further types.
    # Rule columns (ADR 0025): date_rule / date_past_window_days /
    # duplicate_rule / duplicate_cap.
    {
        "code": "wedding",
        "name_fa": "جشن عروسی",
        "is_active": True,
        "date_rule": "future_only",
        "date_past_window_days": None,
        "duplicate_rule": "pair",
        "duplicate_cap": 2,
    },
    {
        "code": "funeral",
        "name_fa": "مجلس ترحیم",
        "is_active": True,
        "date_rule": "past_window",
        "date_past_window_days": 10,
        "duplicate_rule": "single",
        "duplicate_cap": 1,
    },
]

# Principal-character roles per type (ADR 0025). sort_order 0 → ceremony's
# beneficiary_primary_*, 1 → beneficiary_secondary_*. Only active types get
# seeded roles; admins define roles for the rest when they enable them.
_DEFAULT_CEREMONY_TYPE_ROLES = {
    "wedding": [
        {"key": "bride", "label_fa": "عروس", "needs_national_id": True, "sort_order": 0},
        {"key": "groom", "label_fa": "داماد", "needs_national_id": True, "sort_order": 1},
    ],
    "funeral": [
        {"key": "deceased", "label_fa": "مرحوم", "needs_national_id": True, "sort_order": 0},
    ],
}


async def _seed_ceremony_types() -> None:
    """Insert any default ceremony type whose ``code`` isn't in the table yet.

    Per-code idempotency (not a whole-table existence check) so that adding a
    new entry to ``_DEFAULT_CEREMONY_TYPES`` gets backfilled on the next
    deploy even on a DB that already has some rows — a DB seeded before a
    type was added would otherwise never receive it.
    """
    from sqlalchemy import select

    from operations.ceremony.models import CeremonyType

    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            existing_codes = {
                row.code for row in (await conn.execute(select(CeremonyType.code))).all()
            }
            missing = [t for t in _DEFAULT_CEREMONY_TYPES if t["code"] not in existing_codes]
            if not missing:
                return
            await conn.execute(CeremonyType.__table__.insert(), missing)
            log.info("    Seeded %d ceremony types.", len(missing))
    finally:
        await engine.dispose()


async def _seed_ceremony_type_roles() -> None:
    """Insert default principal-character roles for active types (ADR 0025).

    Per-type idempotency (checks which ceremony_type_ids already have at
    least one role) rather than a whole-table existence check, so it also
    backfills roles for a type added after the table was first populated —
    e.g. wedding seeded early, funeral's roles added later.
    """
    from sqlalchemy import select

    from operations.ceremony.models import CeremonyType, CeremonyTypeRole

    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            code_to_id = {
                row.code: row.id
                for row in (await conn.execute(select(CeremonyType.id, CeremonyType.code))).all()
            }
            types_with_roles = {
                row.ceremony_type_id
                for row in (
                    await conn.execute(select(CeremonyTypeRole.ceremony_type_id).distinct())
                ).all()
            }
            rows = [
                {**role, "ceremony_type_id": code_to_id[code]}
                for code, roles in _DEFAULT_CEREMONY_TYPE_ROLES.items()
                if code in code_to_id and code_to_id[code] not in types_with_roles
                for role in roles
            ]
            if rows:
                await conn.execute(CeremonyTypeRole.__table__.insert(), rows)
                log.info("    Seeded %d ceremony type roles.", len(rows))
    finally:
        await engine.dispose()


async def _seed_admin_defaults() -> None:
    """Seed access_entities, default access_groups, CoA, formula templates,
    system settings — all idempotent."""
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from operations.admin.accounting.service import svc_seed_default_coa
    from operations.admin.rbac.crud import (
        crud_bulk_upsert_permissions,
        crud_create_group,
        crud_get_group_by_name,
        crud_list_entities,
    )
    from operations.admin.rbac.models import AccessGroup
    from operations.admin.rbac.service import svc_seed_default_entities
    from operations.admin.system_setting.service import svc_seed_defaults

    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            # 1) access_entities
            n_entities = await svc_seed_default_entities(session)
            log.info("    RBAC entities seeded: %d new", n_entities)

            # 2) super_admin_full_access group with all permissions True
            existing = await crud_get_group_by_name(session, "super_admin_full_access")
            if existing is None:
                grp = await crud_create_group(
                    session,
                    "super_admin_full_access",
                    "گروه پیش‌فرض دسترسی کامل برای super_admin",
                )
                # Mark is_system=True so it can't be deleted
                await session.execute(
                    AccessGroup.__table__.update()
                    .where(AccessGroup.id == int(grp["id"]))  # type: ignore[call-overload]
                    .values(is_system=True)
                )
                # Grant all flags on all entities
                entities = await crud_list_entities(session)
                rows = [
                    {
                        "entity_id": e["id"],
                        "can_view": True,
                        "can_create": True,
                        "can_edit": True,
                        "can_delete": True,
                        "can_print": True,
                        "can_export": True,
                    }
                    for e in entities
                ]
                await crud_bulk_upsert_permissions(session, int(grp["id"]), rows)  # type: ignore[call-overload]
                log.info("    super_admin_full_access group created")

            # 3) Read-only support group
            existing = await crud_get_group_by_name(session, "support_readonly")
            if existing is None:
                grp = await crud_create_group(
                    session,
                    "support_readonly",
                    "گروه پیش‌فرض پشتیبانی فقط-خواندنی",
                )
                await session.execute(
                    AccessGroup.__table__.update()
                    .where(AccessGroup.id == int(grp["id"]))  # type: ignore[call-overload]
                    .values(is_system=True)
                )
                read_only_entities = (
                    "user",
                    "ceremony",
                    "gift",
                    "settlement",
                    "audit_log",
                    "refund",
                )
                entities = await crud_list_entities(session)
                rows = [
                    {
                        "entity_id": e["id"],
                        "can_view": e["key"] in read_only_entities,
                        "can_create": False,
                        "can_edit": False,
                        "can_delete": False,
                        "can_print": False,
                        "can_export": False,
                    }
                    for e in entities
                ]
                await crud_bulk_upsert_permissions(session, int(grp["id"]), rows)  # type: ignore[call-overload]
                log.info("    support_readonly group created")

            # 4) Default Chart of Accounts
            n_coa = await svc_seed_default_coa(session)
            log.info("    CoA accounts seeded: %d new", n_coa)

            # 5) System settings defaults
            n_set = await svc_seed_defaults(session)
            log.info("    System settings seeded: %d new", n_set)

            # 5b) (removed) legal.text_<version> settings — the agreement body is
            # seeded into `agreement_documents` by _seed_agreement_documents()
            # below, which reads the same templates/*.md files. See ADR 0026.

            # 5c) Site content — editable public-surface copy (Content Studio)
            from operations.site_content.service import svc_seed_site_content

            n_content = await svc_seed_site_content(session)
            log.info("    Site content seeded: %d new", n_content)

            # 5d) Carry copy the operator edited in the old Settings panel into
            # site_content. Needed because the seed above is insert-if-absent:
            # a server seeded before the Content Studio move kept the shipped
            # defaults and never picked up its own customised copy.
            from operations.site_content.service import svc_backfill_from_system_settings

            n_carried = await svc_backfill_from_system_settings(session)
            log.info("    Site content carried over from system_settings: %d", n_carried)

            # 5e) Move rows still holding a superseded shipped default onto the
            # current one. The seed above is insert-if-absent, so a copy change
            # made after a server was seeded would otherwise never reach it.
            # Admin-edited rows are left alone.
            from operations.site_content.service import svc_retire_superseded_defaults

            n_retired = await svc_retire_superseded_defaults(session)
            log.info("    Site content defaults refreshed: %d", n_retired)

            await session.commit()

            # 6) Formula templates — needs a super_admin user_id; defer if none exists yet.
            # Admin accounts live in admin_users since ADR 0039 (not users.role).
            from operations.admin.auth.models import AdminUser

            sa_row = (
                await session.execute(
                    select(AdminUser.id).where(AdminUser.role == "super_admin").limit(1)
                )
            ).scalar_one_or_none()
            if sa_row is not None:
                from operations.admin.formula.service import svc_seed_default_templates

                n_fm = await svc_seed_default_templates(session, int(sa_row))
                log.info("    Formula templates seeded: %d new", n_fm)
                await session.commit()
            else:
                log.info(
                    "    Formula templates skipped — no super_admin yet. Run scripts/seed_admin.py."
                )
    finally:
        await engine.dispose()


async def _seed_admin_from_env() -> None:
    """Auto-create the first super_admin account from env vars at deploy time.

    Required env vars (all three must be set):
      SEED_ADMIN_EMAIL        e-mail used for admin login
      SEED_ADMIN_PASSWORD     plaintext password (≥10 chars, never stored)
      SEED_ADMIN_FULL_NAME    display name

    Optional:
      SEED_ADMIN_PHONE        defaults to a generated placeholder
      SEED_ADMIN_ROLE         one of super_admin / admin / support (default: super_admin)

    Behaviour:
      - Skips entirely when any required var is missing.
      - Skips when ANY admin-role user already exists (idempotent).
      - On success logs TOTP secret + provisioning URI + recovery codes.
        *** Read the deploy logs immediately and store the codes safely. ***
    """
    import json
    import os
    from datetime import datetime

    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from operations.admin.auth.models import AdminUser
    from operations.admin.rbac.crud import crud_add_member, crud_get_group_by_name
    from operations.admin.rbac.models import AccessGroupMember
    from security import (
        encrypt_totp_secret,
        generate_recovery_codes,
        generate_totp_secret,
        hash_password,
        totp_provisioning_uri,
    )

    email = os.environ.get("SEED_ADMIN_EMAIL", "").strip()
    password = os.environ.get("SEED_ADMIN_PASSWORD", "").strip()
    full_name = os.environ.get("SEED_ADMIN_FULL_NAME", "").strip()
    phone = os.environ.get("SEED_ADMIN_PHONE", "").strip() or None
    role = os.environ.get("SEED_ADMIN_ROLE", "super_admin").strip()

    if not (email and password and full_name):
        log.info(
            "    Admin auto-seed skipped — "
            "SEED_ADMIN_EMAIL / SEED_ADMIN_PASSWORD / SEED_ADMIN_FULL_NAME not set."
        )
        return

    if len(password) < 10:
        log.warning("    Admin auto-seed SKIPPED — SEED_ADMIN_PASSWORD is too short (< 10 chars).")
        return

    valid_roles = ("super_admin", "admin", "support")
    if role not in valid_roles:
        log.warning(
            "    Admin auto-seed SKIPPED — SEED_ADMIN_ROLE=%r is not one of %s.", role, valid_roles
        )
        return

    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            # Skip if any admin account already exists (idempotent). Every
            # admin_users row is staff (ADR 0039), so existence alone is enough.
            existing_admin = (
                await session.execute(select(AdminUser.id).limit(1))
            ).scalar_one_or_none()
            if existing_admin is not None:
                log.info("    Admin auto-seed skipped — admin account(s) already exist.")
                return

            # Check the exact email too (belt-and-suspenders).
            existing_email = (
                await session.execute(select(AdminUser.id).where(AdminUser.email == email.lower()))
            ).scalar_one_or_none()
            if existing_email is not None:
                log.info("    Admin auto-seed skipped — %r already exists.", email)
                return

            secret = generate_totp_secret()
            codes = generate_recovery_codes(8)
            encrypted_secret = encrypt_totp_secret(secret)
            password_hash = hash_password(password)

            # admin_users.phone is nullable and informational only (not a login
            # key), so unlike users.phone it needs no generated placeholder.
            u = AdminUser(
                email=email.lower(),
                phone=phone,
                full_name=full_name,
                role=role,
                is_active=True,
                password_hash=password_hash,
                force_password_change=False,
                totp_secret_encrypted=encrypted_secret,
                totp_recovery_codes=json.dumps(codes),
                force_totp_enroll=False,
                totp_enabled_at=datetime.now(UTC),
            )
            session.add(u)
            await session.flush()
            user_id = int(u.id)

            # Add to super_admin_full_access group if it exists. Check-then-add:
            # never rely on try/except for the duplicate, because an IntegrityError
            # during flush poisons the async session and fails the later commit.
            if role == "super_admin":
                grp = await crud_get_group_by_name(session, "super_admin_full_access")
                if grp:
                    group_id = int(grp["id"])  # type: ignore[call-overload]
                    already_member = (
                        await session.execute(
                            select(AccessGroupMember.id).where(
                                AccessGroupMember.user_id == user_id,
                                AccessGroupMember.group_id == group_id,
                            )
                        )
                    ).scalar_one_or_none()
                    if already_member is None:
                        await crud_add_member(session, user_id, group_id)

            await session.commit()

            # Seed formula templates now that a super_admin exists.
            if role == "super_admin":
                from operations.admin.formula.service import svc_seed_default_templates

                n_fm = await svc_seed_default_templates(session, user_id)
                await session.commit()
                log.info("    Formula templates seeded: %d new", n_fm)

            uri = totp_provisioning_uri(secret, account_name=email)
            log.info("=" * 60)
            log.info("  ADMIN ACCOUNT CREATED — READ THESE CREDENTIALS NOW")
            log.info("=" * 60)
            log.info("  user_id   : %d", user_id)
            log.info("  email     : %s", email)
            log.info("  role      : %s", role)
            log.info("  full_name : %s", full_name)
            log.info("-" * 60)
            log.info("  TOTP secret (scan into Google Authenticator / Authy):")
            log.info("    %s", secret)
            log.info("  Provisioning URI:")
            log.info("    %s", uri)
            log.info("-" * 60)
            log.info("  Recovery codes (one-time use — store somewhere safe):")
            for code in codes:
                log.info("    %s", code)
            log.info("=" * 60)
            log.info("  ACTION: save these codes then clear your deploy log access.")
            log.info("=" * 60)
    finally:
        await engine.dispose()


async def main() -> None:
    log.info("==> Aeino DB bootstrap starting")
    log.info("    DATABASE_URL: %s", settings.database_url.split("@")[-1])

    managed = await _alembic_table_exists()

    if not managed:
        log.info("    Fresh database — running create_all() ...")
        await _create_schema()
        log.info("    Schema created. Stamping Alembic at head ...")
        _alembic_stamp_head()
        log.info("==> Done — fresh install complete.")
    else:
        log.info("    Existing database — running alembic upgrade head ...")
        _alembic_upgrade_head()
        log.info("==> Done — migrations applied.")

    await _provision_runtime_role()
    await _seed_ceremony_types()
    await _seed_ceremony_type_roles()
    await _seed_admin_defaults()
    await _seed_agreement_documents()
    await _migrate_legacy_legal_settings()
    await _migrate_legacy_pricing_settings()
    await _seed_admin_from_env()
    await _seed_notification_templates()


async def _seed_agreement_documents() -> None:
    """Seed the v1 hosting-agreement document and backfill existing ceremonies (ADR 0026).

    Idempotent two-step data migration:
      1. If no ``ceremony_hosting_agreement`` row exists yet, render the existing
         ``operations/legal/templates/v1.md`` to sanitized HTML, hash it, and
         insert it as the published v1 row (the immutable replacement for the
         editable ``legal.text_v1`` SYSTEM_SETTING).
      2. Backfill ``legal_terms_document_id`` + ``legal_terms_content_hash`` onto
         every existing ceremony that accepted v1 but predates the FK columns
         (only rows where the FK is still NULL — safe to re-run).
    """
    from datetime import datetime

    from sqlalchemy import select, update
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from operations.ceremony.models import Ceremony
    from operations.legal import read_legal_text
    from operations.legal.models import (
        AGREEMENT_KEY_HOSTING,
        AGREEMENT_KEY_PRIVACY_POLICY,
        AGREEMENT_STATUS_PUBLISHED,
        AgreementDocument,
    )
    from operations.legal.service import compute_content_hash, markdown_to_html

    async def _seed_one(
        session: AsyncSession, *, document_key: str, template: str, title: str
    ) -> tuple[int, str]:
        """Insert the v1 published row for one document_key if missing.

        Returns (id, content_hash).
        """
        existing = (
            await session.execute(
                select(AgreementDocument.id, AgreementDocument.content_hash)
                .where(AgreementDocument.document_key == document_key)
                .order_by(AgreementDocument.version_number.desc())
                .limit(1)
            )
        ).first()
        if existing is not None:
            return int(existing.id), str(existing.content_hash)

        md_text = read_legal_text(template)
        content_html = markdown_to_html(md_text)
        content_hash = compute_content_hash(content_html)
        row = AgreementDocument(
            document_key=document_key,
            version_number=1,
            title=title,
            original_filename=f"{template}.md",
            original_file=md_text.encode("utf-8"),
            original_mime="text/markdown",
            content_html=content_html,
            content_hash=content_hash,
            status=AGREEMENT_STATUS_PUBLISHED,
            published_at=datetime.now(UTC),
            created_by_admin_id=None,
        )
        session.add(row)
        await session.flush()
        log.info("    Seeded agreement document '%s' v1 (id=%d).", document_key, int(row.id))
        return int(row.id), content_hash

    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            doc_id, doc_hash = await _seed_one(
                session,
                document_key=AGREEMENT_KEY_HOSTING,
                template="v1",
                title="قوانین و شرایط میزبانی — نسخه ۱",
            )
            await _seed_one(
                session,
                document_key=AGREEMENT_KEY_PRIVACY_POLICY,
                template="privacy_v1",
                title="سیاست حریم خصوصی — نسخه ۱",
            )

            result = await session.execute(
                update(Ceremony)
                .where(
                    Ceremony.legal_terms_document_id.is_(None),
                    Ceremony.legal_terms_version == "v1",
                )
                .values(legal_terms_document_id=doc_id, legal_terms_content_hash=doc_hash)
            )
            await session.commit()
            if result.rowcount:
                log.info("    Backfilled %d ceremonies with agreement v1 FK.", result.rowcount)
    finally:
        await engine.dispose()


async def _migrate_legacy_legal_settings() -> None:
    """Retire the pre-ADR-0026 ``legal.*`` SYSTEM_SETTING rows. Idempotent.

    Those rows (``legal.text_<version>``, ``legal.current_version``) are the
    superseded copy of a legal text: nothing reads them, so editing one changed
    the panel and nothing else. They are deleted rather than hidden — a hidden
    row would just be a second, stale copy of the agreement.

    Deleting is only safe once the operator's own work is preserved, so this runs
    in two steps:

      1. **Carry across.** For every ``legal.text_<version>`` row whose body
         differs from the shipped template it was seeded from, the body is
         rendered and inserted into ``agreement_documents`` as a **draft** of the
         matching document family. An admin reviews it on the Agreements page and
         publishes it if it is the text they meant to be live. A row still equal
         to its template carries no operator intent and is dropped silently.
      2. **Purge.** All the retired rows are deleted.

    Re-running is a no-op: step 1 skips a body already present under the same
    content hash, and step 2 finds no rows left to delete.
    """
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from operations.admin.system_setting.service import (
        svc_purge_retired_legal_keys,
        svc_retired_legal_texts,
    )
    from operations.legal import read_legal_text
    from operations.legal.crud import (
        crud_find_agreement_by_hash,
        crud_insert_agreement,
        crud_next_version_number,
    )
    from operations.legal.models import (
        AGREEMENT_KEY_HOSTING,
        AGREEMENT_KEY_PRIVACY_POLICY,
        AGREEMENT_STATUS_DRAFT,
    )
    from operations.legal.service import compute_content_hash, markdown_to_html

    def _shipped_template(version: str) -> str | None:
        """The .md this key was seeded from, or None once the file is gone."""
        try:
            return read_legal_text(version)
        except FileNotFoundError:
            return None

    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            carried = 0
            for key, body in (await svc_retired_legal_texts(session)).items():
                version = key.removeprefix("legal.text_")
                # Template stems are `v1` (hosting) and `privacy_v1` (privacy).
                document_key = (
                    AGREEMENT_KEY_PRIVACY_POLICY
                    if version.startswith("privacy")
                    else AGREEMENT_KEY_HOSTING
                )
                shipped = _shipped_template(version)
                if shipped is not None and body.strip() == shipped.strip():
                    continue  # untouched seed — nothing of the operator's to keep

                content_html = markdown_to_html(body)
                if not content_html.strip():
                    continue  # sanitizes to nothing — not a legal text
                content_hash = compute_content_hash(content_html)
                if await crud_find_agreement_by_hash(session, document_key, content_hash):
                    continue  # already carried by an earlier run

                number = await crud_next_version_number(session, document_key)
                await crud_insert_agreement(
                    session,
                    document_key=document_key,
                    version_number=number,
                    title=f"متن ویرایش‌شده در تنظیمات — منتقل‌شده (از {key})",
                    original_filename=f"{document_key}_v{number}.md",
                    original_file=body.encode("utf-8"),
                    original_mime="text/markdown",
                    content_html=content_html,
                    content_hash=content_hash,
                    status=AGREEMENT_STATUS_DRAFT,
                    published_at=None,
                    created_by_admin_id=None,
                )
                carried += 1
                log.info(
                    "    Carried edited '%s' into %s as draft v%d — review and publish it "
                    "on the admin Agreements page.",
                    key,
                    document_key,
                    number,
                )

            purged = await svc_purge_retired_legal_keys(session)
            await session.commit()
            if carried or purged:
                log.info(
                    "    Legacy legal settings retired: %d carried to drafts, %d rows deleted.",
                    carried,
                    purged,
                )
    finally:
        await engine.dispose()


async def _migrate_legacy_pricing_settings() -> None:
    """Retire the superseded commission/refund settings keys. Idempotent.

    Each retired key was a knob whose label did not match its effect (see
    ``_RETIRED_BY_PRICING``). Two of them held a number an operator had chosen,
    so the value is carried to the key that is actually read before the old row
    is deleted:

      ``commission.fallback_rial``      → ``commission.fixed_rial``
      ``refund.auto_threshold_rial``    → ``refund.auto_approval_threshold_rial``

    ``commission.formula_code`` carries nothing: the template code is a constant
    now, and a value other than ``commission.gift`` was a typo that had been
    silently pricing every gift at the fallback.

    A value is only carried when the destination is still at its shipped default
    — an operator who has already used the new Pricing card outranks a legacy
    row. Re-running is therefore a no-op, and so is a fresh install (no old rows).
    """
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from operations.admin.system_setting.crud import crud_get_setting, crud_update_value
    from operations.admin.system_setting.service import (
        svc_purge_retired_pricing_keys,
        svc_retired_pricing_values,
    )
    from operations.gift.commission import COMMISSION_FORMULA_CODE, DEFAULT_FIXED_RIAL

    # (retired key, destination key, destination's shipped default)
    carries: tuple[tuple[str, str, int], ...] = (
        ("commission.fallback_rial", "commission.fixed_rial", DEFAULT_FIXED_RIAL),
        ("refund.auto_threshold_rial", "refund.auto_approval_threshold_rial", 1_000_000),
    )

    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            legacy = await svc_retired_pricing_values(session)
            if not legacy:
                return

            code = legacy.get("commission.formula_code")
            if code is not None and str(code) != COMMISSION_FORMULA_CODE:
                log.warning(
                    "    commission.formula_code was %r, not %r — that template never "
                    "existed, so every gift was priced at the fallback. The unified rule "
                    "starts in 'simple' mode; review it on the admin Settings page.",
                    code,
                    COMMISSION_FORMULA_CODE,
                )

            carried = 0
            for source_key, dest_key, dest_default in carries:
                value = legacy.get(source_key)
                if not isinstance(value, int) or isinstance(value, bool):
                    continue
                dest = await crud_get_setting(session, dest_key)
                if dest is None or dest["value"] != dest_default:
                    continue  # already customised — the operator's newer choice wins
                await crud_update_value(session, dest_key, value)
                carried += 1
                log.info("    Carried %s=%s → %s.", source_key, value, dest_key)

            purged = await svc_purge_retired_pricing_keys(session)
            await session.commit()
            log.info(
                "    Legacy pricing settings retired: %d values carried, %d rows deleted.",
                carried,
                purged,
            )
    finally:
        await engine.dispose()


async def _seed_notification_templates() -> None:
    """Insert default MessageTemplate rows — idempotent."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from operations.notification.service import svc_seed_default_templates

    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            n = await svc_seed_default_templates(session)
            await session.commit()
            log.info("    Notification templates seeded: %d new", n)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
