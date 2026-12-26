"""What an audit row may show to a caller who is not super_admin.

The audit log replays request bodies and query strings, and ``audit_log.can_view``
is grantable to a plain admin. A super_admin's ``PUT /api/admin/pricing`` leaves
the MI-3 refund cut-off behind, ``settings/update`` leaves the value of a row a
plain admin's settings list never shows (AZ-4/AZ-6), ``block-ip`` the address
only the super-admin blocklist lists (AZ-7). So for a non-super reader:

- a request to a route gated by ``require_super_admin`` keeps its row (who, which
  route, when, outcome) but loses its values: every body value, and every query
  value except the identifiers in ``_IDENTIFIER_PARAMS``. The set of such routes
  is derived from the app's route table, so a new super-admin route is covered
  the day it is added, without anyone remembering to list it here;
- a request under ``/api/admin/`` that no current route serves (a retired route,
  a 404/405 probe) is withheld the same way, because its gate cannot be judged;
- ``settings/update`` is the one opening: its values are shown when every key it
  names is a row a plain admin may already read in the settings list.

Withheld at read time, not at write time, so a super_admin keeps the full record.
"""

import re
from functools import cache
from urllib.parse import parse_qs, unquote_plus

from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy.ext.asyncio import AsyncSession

from operations.admin.auth.dependencies import require_super_admin
from operations.admin.system_setting.service import svc_keys_readable_by_any_admin

from .sanitize import REDACTED

_ADMIN_PREFIX = "/api/admin/"
_SETTING_UPDATE_PATH = "/api/admin/settings/update"
# Query params that name a record rather than carry a value: the row's id, the
# setting's key. Everything else on a withheld route is redacted.
_IDENTIFIER_PARAMS = frozenset({"id", "key"})


def _gated_by_super_admin(dependant: Dependant) -> bool:
    return any(
        dep.call is require_super_admin or _gated_by_super_admin(dep)
        for dep in dependant.dependencies
    )


@cache
def _admin_route_gates(app: FastAPI) -> tuple[tuple[re.Pattern[str], bool], ...]:
    """(path regex, gated by require_super_admin) for every admin HTTP route.

    Router-level and endpoint-level dependencies both sit in the effective
    route's dependant, and nested ones are walked, so every binding shape of the
    gate counts.
    """
    return tuple(
        (ctx.path_regex, _gated_by_super_admin(ctx.dependant))
        for ctx in iter_route_contexts(app.routes)
        if isinstance(ctx.original_route, APIRoute) and (ctx.path or "").startswith(_ADMIN_PREFIX)
    )


def withheld_route(app: FastAPI, path: str) -> bool:
    """True when a non-super reader must not see the values recorded for ``path``."""
    if not path.startswith(_ADMIN_PREFIX):
        return False
    gates = [gated for regex, gated in _admin_route_gates(app) if regex.match(path)]
    # No route serves it → its gate cannot be judged → fail closed.
    return not gates or any(gates)


def _setting_keys(row: dict[str, object]) -> list[str]:
    return parse_qs(str(row.get("query_string") or "")).get("key", [])


def _is_setting_update(row: dict[str, object]) -> bool:
    return str(row.get("request_path") or "") == _SETTING_UPDATE_PATH


def _redact_query(query: object) -> object:
    if not query:
        return query
    parts = []
    for part in str(query).split("&"):
        name, sep, _ = part.partition("=")
        if unquote_plus(name) in _IDENTIFIER_PARAMS:
            parts.append(part)
        else:
            # A bare token with no "=" may itself be the value.
            parts.append(f"{name}={REDACTED}" if sep else REDACTED)
    return "&".join(parts)


def _redact_body(body: object) -> object:
    if body is None:
        return None
    if isinstance(body, dict):
        return dict.fromkeys(body, REDACTED)
    return {"body": REDACTED}


def _visible_row(
    row: dict[str, object], app: FastAPI, readable_keys: set[str]
) -> dict[str, object]:
    path = str(row.get("request_path") or "")
    if not withheld_route(app, path):
        return row
    if _is_setting_update(row):
        keys = _setting_keys(row)
        if keys and all(k in readable_keys for k in keys):
            return row
    return {
        **row,
        "request_body": _redact_body(row.get("request_body")),
        "query_string": _redact_query(row.get("query_string")),
    }


async def visible_audit_rows(
    db: AsyncSession,
    app: FastAPI,
    rows: list[dict[str, object]],
    *,
    is_super_admin: bool,
) -> list[dict[str, object]]:
    """The rows as the caller may see them. One settings query per call, not per row."""
    if is_super_admin:
        return rows
    keys = sorted({k for r in rows if _is_setting_update(r) for k in _setting_keys(r)})
    readable_keys = await svc_keys_readable_by_any_admin(db, keys)
    return [_visible_row(r, app, readable_keys) for r in rows]
