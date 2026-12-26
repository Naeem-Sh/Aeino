"""Least-privilege database role for the runtime services (AZ-2).

api, worker and scheduler log in as APP_DB_USER, a LOGIN member of the NOLOGIN group
role ``aeino_runtime``. Only the ``migrate`` service holds the owner credential, so an
injection or RCE in the app can read and write rows but cannot DROP, ALTER, TRUNCATE,
re-grant, or create objects in the schema.

Revision e8b4c2d6f1a3 creates the group and its grants. migrate.py also calls
apply_runtime_grants() on every deploy, for two reasons: a fresh install takes the
create_all + stamp path and never replays that revision, and re-granting from nothing
each deploy removes any privilege someone added by hand. Default privileges cover the
tables the owner creates later.

PostgreSQL treats a GRANT or REVOKE by a role without the right as a WARNING, not an
error, so both steps read the result back and raise unless it is exact.

check_runtime_db_role() is the other half (AZ-5): api, worker and scheduler call it before
serving anything, so a DATABASE_URL pointed back at the owner refuses to start instead of
relying on docker-compose.yml alone to hand them the right login.
"""

import base64
import hashlib
import hmac
import logging
import os
import re

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from settings import Settings, settings

log = logging.getLogger(__name__)

RUNTIME_ROLE = "aeino_runtime"
# Migration bookkeeping: the app never touches it.
NO_ACCESS_TABLES = ("alembic_version",)

DML = frozenset({"SELECT", "INSERT", "UPDATE", "DELETE"})
SEQUENCE_GRANT = frozenset({"USAGE", "SELECT"})
_TABLE_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
_SEQUENCE_PRIVILEGES = ("USAGE", "SELECT", "UPDATE")

# A role name PostgreSQL accepts unquoted; anything else is refused, never quoted around.
_LOGIN_NAME = re.compile(r"^[a-z_][a-z0-9_]{2,62}$")
# URL-unreserved only: compose interpolates the password raw into DATABASE_URL, and
# ASCII keeps the SCRAM verifier below valid without SASLprep.
_PASSWORD = re.compile(r"^[A-Za-z0-9._~-]{24,128}$")
_SCRAM_ITERATIONS = 4096

_CREATE_GROUP = (
    "DO $$ BEGIN"
    " IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aeino_runtime') THEN"
    "  CREATE ROLE aeino_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;"
    " END IF;"
    " END $$"
)
_GRANTS = (
    # PostgreSQL < 15 lets PUBLIC create objects in `public`; the runtime role must not.
    "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
    "GRANT USAGE ON SCHEMA public TO aeino_runtime",
    "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM aeino_runtime",
    "REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM aeino_runtime",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO aeino_runtime",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO aeino_runtime",
    "DO $$ BEGIN"
    " IF to_regclass('public.alembic_version') IS NOT NULL THEN"
    "  REVOKE ALL ON public.alembic_version FROM aeino_runtime;"
    " END IF;"
    " END $$",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public"
    " GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO aeino_runtime",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO aeino_runtime",
)

_RELATIONS_SQL = text(
    # relkind is the one-byte "char" type, which asyncpg returns as bytes.
    "SELECT relname, relkind::text AS relkind FROM pg_class"
    " WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p', 'v', 'm', 'f', 'S')"
)
# has_table_privilege(role, ...) counts the role's own grants, its groups' and PUBLIC's.
_PRIVILEGES_SQL = text(
    "SELECT c.relname, p.privilege"
    " FROM pg_class c"
    " CROSS JOIN unnest(CAST(:privileges AS text[])) AS p(privilege)"
    " WHERE c.relnamespace = 'public'::regnamespace"
    "   AND c.relkind IN ('r', 'p', 'v', 'm', 'f')"
    "   AND has_table_privilege(CAST(:role AS name), c.oid, p.privilege)"
    " UNION ALL"
    " SELECT c.relname, p.privilege"
    " FROM pg_class c"
    " CROSS JOIN unnest(CAST(:seq_privileges AS text[])) AS p(privilege)"
    " WHERE c.relnamespace = 'public'::regnamespace"
    "   AND c.relkind = 'S'"
    "   AND has_sequence_privilege(CAST(:role AS name), c.oid, p.privilege)"
)
_DEFAULT_ACL_SQL = text(
    "SELECT d.defaclobjtype::text AS objtype, a.privilege_type"
    " FROM pg_default_acl d CROSS JOIN LATERAL aclexplode(d.defaclacl) AS a"
    " WHERE d.defaclrole = (SELECT oid FROM pg_roles WHERE rolname = current_user)"
    "   AND d.defaclnamespace = 'public'::regnamespace"
    "   AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = :role)"
)
_ROLE_FLAGS_SQL = text(
    "SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls"
    " FROM pg_roles WHERE rolname = :role"
)


class RuntimeGrantError(RuntimeError):
    """The runtime role is not exactly what this module provisions."""


async def runtime_privileges(conn: AsyncConnection) -> dict[str, frozenset[str]]:
    """Every table, view and sequence in `public` → aeino_runtime's effective privileges."""
    found: dict[str, set[str]] = {row.relname: set() for row in await conn.execute(_RELATIONS_SQL)}
    rows = await conn.execute(
        _PRIVILEGES_SQL,
        {
            "role": RUNTIME_ROLE,
            "privileges": list(_TABLE_PRIVILEGES),
            "seq_privileges": list(_SEQUENCE_PRIVILEGES),
        },
    )
    for row in rows:
        found[row.relname].add(row.privilege)
    return {name: frozenset(privileges) for name, privileges in found.items()}


def _expected(name: str, *, sequence: bool) -> frozenset[str]:
    if sequence:
        return SEQUENCE_GRANT
    if name in NO_ACCESS_TABLES:
        return frozenset()
    return DML


async def _role_problems(conn: AsyncConnection, role: str, *, login: bool) -> list[str]:
    row = (await conn.execute(_ROLE_FLAGS_SQL, {"role": role})).one_or_none()
    if row is None:
        return [f"role {role} does not exist"]
    problems = [
        f"{role} has {flag}"
        for flag, held in (
            ("SUPERUSER", row.rolsuper),
            ("CREATEDB", row.rolcreatedb),
            ("CREATEROLE", row.rolcreaterole),
            ("REPLICATION", row.rolreplication),
            ("rolbypassrls", row.rolbypassrls),
        )
        if held
    ]
    if row.rolcanlogin != login:
        problems.append(f"{role} is {'NOLOGIN' if login else 'LOGIN'}")
    return problems


async def apply_runtime_grants(conn: AsyncConnection) -> None:
    """Create aeino_runtime if missing, re-grant it from nothing on every relation in
    `public`, then prove the result. Runs in the caller's transaction as the owner;
    any error rolls all of it back, so the previous grants stay in place."""
    await conn.execute(text(_CREATE_GROUP))
    for statement in _GRANTS:
        await conn.execute(text(statement))
    await verify_runtime_grants(conn)


async def verify_runtime_grants(conn: AsyncConnection) -> None:
    """Raise unless aeino_runtime holds exactly DML on every table, USAGE/SELECT on every
    sequence, nothing on alembic_version or CREATE on `public`, and the owner's default
    privileges grant the same to tables and sequences created later."""
    problems = await _role_problems(conn, RUNTIME_ROLE, login=False)
    kinds = {row.relname: row.relkind for row in await conn.execute(_RELATIONS_SQL)}
    for name, privileges in sorted((await runtime_privileges(conn)).items()):
        expected = _expected(name, sequence=kinds[name] == "S")
        if privileges != expected:
            problems.append(f"{name}: has {sorted(privileges)}, expected {sorted(expected)}")
    if await conn.scalar(
        text("SELECT has_schema_privilege(CAST(:role AS name), 'public', 'CREATE')"),
        {"role": RUNTIME_ROLE},
    ):
        problems.append("can CREATE in schema public")
    defaults: dict[str, set[str]] = {}
    for row in await conn.execute(_DEFAULT_ACL_SQL, {"role": RUNTIME_ROLE}):
        defaults.setdefault(row.objtype, set()).add(row.privilege_type)
    if defaults != {"r": set(DML), "S": set(SEQUENCE_GRANT)}:
        problems.append(f"default privileges are {defaults}")
    if problems:
        # The usual cause is a non-owner running the step: its GRANTs are only warnings.
        raise RuntimeGrantError(f"{RUNTIME_ROLE} is not exact: " + "; ".join(problems))


def scram_verifier(password: str) -> str:
    """A SCRAM-SHA-256 verifier for `password` (RFC 5802/7677). PostgreSQL stores a
    pre-hashed password as is, so the plaintext never reaches the server or its logs."""
    salt = os.urandom(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode("ascii"), salt, _SCRAM_ITERATIONS)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()

    def b64(raw: bytes) -> str:
        return base64.b64encode(raw).decode("ascii")

    return f"SCRAM-SHA-256${_SCRAM_ITERATIONS}:{b64(salt)}${b64(stored_key)}:{b64(server_key)}"


async def ensure_runtime_login(conn: AsyncConnection, user: str, password: str) -> None:
    """Create or update the LOGIN role the runtime services use, as a member of
    aeino_runtime only. Refuses any name or existing role that would hand the app
    more than the group grants."""
    if not _LOGIN_NAME.fullmatch(user):
        raise RuntimeGrantError("APP_DB_USER must match [a-z_][a-z0-9_]{2,62}")
    if not _PASSWORD.fullmatch(password) or password.upper().startswith("CHANGE_ME"):
        raise RuntimeGrantError(
            "APP_DB_PASSWORD must be 24-128 URL-safe characters [A-Za-z0-9._~-], not a placeholder"
        )
    owner = await conn.scalar(text("SELECT current_user"))
    if user in (owner, RUNTIME_ROLE, "postgres"):
        raise RuntimeGrantError(f"APP_DB_USER may not be {user}: it must be a separate role")

    verifier = scram_verifier(password)
    exists = await conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :u"), {"u": user})
    if exists is None:
        statement = (
            "CREATE ROLE {user} WITH LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE"
            " NOREPLICATION PASSWORD '{verifier}' IN ROLE aeino_runtime"
        )
    else:
        problems = await _role_problems(conn, user, login=True)
        problems = [p for p in problems if not p.endswith("is NOLOGIN")]
        if problems:
            raise RuntimeGrantError(
                "refusing to use an over-privileged role: " + "; ".join(problems)
            )
        statement = "ALTER ROLE {user} WITH LOGIN INHERIT PASSWORD '{verifier}'"
    # The name passed the unquoted-identifier pattern and the verifier is base64 + '$:',
    # so neither can break out of the statement.
    await conn.exec_driver_sql(statement.format(user=user, verifier=verifier))
    await conn.exec_driver_sql(f"GRANT aeino_runtime TO {user}")

    problems = await _role_problems(conn, user, login=True)
    others = await conn.scalars(
        text(
            "SELECT r.rolname FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid"
            " WHERE m.member = (SELECT oid FROM pg_roles WHERE rolname = :u)"
            "   AND r.rolname <> 'aeino_runtime'"
        ),
        {"u": user},
    )
    problems += [f"{user} is also a member of {name}" for name in others]
    owned = await conn.scalar(
        text(
            "SELECT count(*) FROM pg_class"
            " WHERE relnamespace = 'public'::regnamespace"
            "   AND pg_has_role(CAST(:u AS name), relowner, 'MEMBER')"
        ),
        {"u": user},
    )
    if owned:
        problems.append(f"{user} owns {owned} relation(s) in public")
    if problems:
        raise RuntimeGrantError("refusing to use an over-privileged role: " + "; ".join(problems))


# The connection's own role and every role it can SET ROLE to (pg_has_role MEMBER is
# true for current_user itself): attributes are not inherited, but SET ROLE reaches them.
_PRIVILEGED_ROLES_SQL = text(
    "SELECT rolname, rolsuper, rolcreaterole, rolcreatedb FROM pg_roles"
    " WHERE pg_has_role(current_user, oid, 'MEMBER')"
    "   AND (rolsuper OR rolcreaterole OR rolcreatedb)"
)
_OWNERSHIP_SQL = text(
    "SELECT current_user AS name,"
    "  (SELECT count(*) FROM pg_class"
    "    WHERE relnamespace = 'public'::regnamespace"
    "      AND pg_has_role(current_user, relowner, 'MEMBER')) AS relations,"
    "  (SELECT count(*) FROM pg_proc"
    "    WHERE pronamespace = 'public'::regnamespace"
    "      AND pg_has_role(current_user, proowner, 'MEMBER')) AS functions,"
    "  (SELECT pg_has_role(current_user, nspowner, 'MEMBER') FROM pg_namespace"
    "    WHERE nspname = 'public') AS owns_schema,"
    "  (SELECT pg_has_role(current_user, datdba, 'MEMBER') FROM pg_database"
    "    WHERE datname = current_database()) AS owns_database,"
    "  has_schema_privilege(current_user, 'public', 'CREATE') AS can_create"
)


class UnsafeDatabaseRoleError(RuntimeError):
    """The process's database login could change the schema, or could not be checked."""


async def unsafe_role_reasons(conn: AsyncConnection) -> list[str]:
    """Why the connection's login could change the schema (empty = safe)."""
    reasons: list[str] = []
    for row in await conn.execute(_PRIVILEGED_ROLES_SQL):
        flags = [
            flag
            for flag, held in (
                ("SUPERUSER", row.rolsuper),
                ("CREATEROLE", row.rolcreaterole),
                ("CREATEDB", row.rolcreatedb),
            )
            if held
        ]
        reasons.append(f"reaches role {row.rolname} with {', '.join(flags)}")
    own = (await conn.execute(_OWNERSHIP_SQL)).one()
    if own.relations:
        reasons.append(f"owns {own.relations} relation(s) in public")
    if own.functions:
        reasons.append(f"owns {own.functions} function(s) in public")
    if own.owns_schema:
        reasons.append("owns schema public")
    if own.owns_database:
        reasons.append("owns the database")
    if own.can_create:
        reasons.append("has CREATE on schema public")
    return [f"{own.name} {reason}" for reason in reasons]


async def check_runtime_db_role(engine: AsyncEngine, cfg: Settings | None = None) -> None:
    """Startup gate for api, worker and scheduler. Outside dev, a login that could change
    the schema, or a database that cannot be asked, refuses the start. Dev only warns:
    the workstation and test databases run as the owner, which needs DDL."""
    cfg = cfg or settings
    enforce = cfg.environment != "dev"
    try:
        async with engine.connect() as conn:
            reasons = await unsafe_role_reasons(conn)
    except Exception as exc:
        # Fail closed on anything: refused, timed out, bad password, missing catalog row.
        if enforce:
            raise UnsafeDatabaseRoleError(
                f"could not verify the database role ({type(exc).__name__})"
            ) from exc
        log.warning("database role not checked: %s", type(exc).__name__)
        return
    if not reasons:
        return
    message = (
        "the database login can change the schema ("
        + "; ".join(reasons)
        + ") — connect as APP_DB_USER, a member of "
        + RUNTIME_ROLE
        + " (docs/DEPLOYMENT_GUIDE.rtl.md)"
    )
    if enforce:
        raise UnsafeDatabaseRoleError(message)
    log.warning(message)
