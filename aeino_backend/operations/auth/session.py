"""Redis-backed session management.

Web session layout in Redis DB 0:
  session:{sha256(sid)}      → JSON {user_id, csrf_secret, phone}   TTL = session lifetime
  session:user:{uid}         → sha256(sid)                    TTL = session lifetime

Mobile bearer token layout in Redis DB 0:
  mobile_token:{sha256(raw)} → JSON {user_id}                TTL = token lifetime
  mobile_session:user:{uid}  → sha256(raw)                   TTL = token lifetime

Single-session invariant applies to both: a new session/token for a user invalidates
the previous one atomically. Both the web session id and the mobile bearer token are
stored under their SHA-256 hash, so a Redis dump cannot be directly replayed — the raw
sid/token is only ever held client-side (in the cookie / Authorization header).
"""

import hashlib
import json
import secrets

from redis.asyncio import Redis

_SESSION = "session:"
_USER_SESSION = "session:user:"

_MOBILE_TOKEN = "mobile_token:"  # noqa: S105
_MOBILE_USER = "mobile_session:user:"


def _sha256(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


async def create_session(
    redis: Redis,
    user_id: int,
    lifetime_seconds: int,
    phone: str | None = None,
) -> tuple[str, str]:
    """Create a new session and return (sid, csrf_secret).

    The raw ``sid`` is returned to the client (cookie); Redis only ever stores its
    SHA-256 hash, so a Redis dump cannot be replayed as a session cookie.
    """
    sid = secrets.token_urlsafe(32)
    csrf_secret = secrets.token_urlsafe(32)
    sid_hash = _sha256(sid)

    user_key = f"{_USER_SESSION}{user_id}"
    old_hash: str | None = await redis.get(user_key)
    if old_hash:
        await redis.delete(f"{_SESSION}{old_hash}")

    payload = json.dumps({"user_id": user_id, "csrf_secret": csrf_secret, "phone": phone})
    async with redis.pipeline(transaction=True) as pipe:
        pipe.setex(f"{_SESSION}{sid_hash}", lifetime_seconds, payload)
        pipe.setex(user_key, lifetime_seconds, sid_hash)
        await pipe.execute()

    return sid, csrf_secret


async def get_session(redis: Redis, sid: str) -> dict[str, object] | None:
    """Return session data dict or None if missing/expired. ``sid`` is the raw cookie."""
    raw: str | None = await redis.get(f"{_SESSION}{_sha256(sid)}")
    if not raw:
        return None
    return json.loads(raw)  # type: ignore[no-any-return]


async def delete_session(redis: Redis, sid: str, user_id: int | None = None) -> None:
    """Delete session entry (by hashed sid) and optionally the user→sid mapping."""
    async with redis.pipeline(transaction=True) as pipe:
        pipe.delete(f"{_SESSION}{_sha256(sid)}")
        if user_id is not None:
            pipe.delete(f"{_USER_SESSION}{user_id}")
        await pipe.execute()


# ---------------------------------------------------------------------------
# Mobile bearer token helpers
# ---------------------------------------------------------------------------


async def create_mobile_token(redis: Redis, user_id: int, lifetime_seconds: int) -> tuple[str, str]:
    """Create a mobile bearer token and return (raw_token, token_hash).

    The raw token is returned to the client; only its SHA-256 hash is stored in
    Redis so a Redis dump cannot be directly replayed.  The single-session
    invariant is enforced: any existing mobile token for the user is revoked.
    """
    raw = secrets.token_urlsafe(32)
    h = _sha256(raw)

    user_key = f"{_MOBILE_USER}{user_id}"
    # The session pool is created with decode_responses=True, so GET returns str,
    # not bytes. Calling .decode() on it raised AttributeError on every mobile
    # RE-login — crashing the request AND leaving the previous token un-revoked
    # (single-session invariant silently broken).
    old_hash: str | None = await redis.get(user_key)
    if old_hash:
        await redis.delete(f"{_MOBILE_TOKEN}{old_hash}")

    payload = json.dumps({"user_id": user_id})
    async with redis.pipeline(transaction=True) as pipe:
        pipe.setex(f"{_MOBILE_TOKEN}{h}", lifetime_seconds, payload)
        pipe.setex(user_key, lifetime_seconds, h)
        await pipe.execute()

    return raw, h


async def get_mobile_session(redis: Redis, raw_token: str) -> dict[str, object] | None:
    """Look up a mobile bearer token and return its session data, or None."""
    h = _sha256(raw_token)
    data: str | None = await redis.get(f"{_MOBILE_TOKEN}{h}")
    if not data:
        return None
    return json.loads(data)  # type: ignore[no-any-return]


async def delete_mobile_session(redis: Redis, raw_token: str, user_id: int | None = None) -> None:
    """Revoke a mobile token and optionally the user→token-hash mapping."""
    h = _sha256(raw_token)
    async with redis.pipeline(transaction=True) as pipe:
        pipe.delete(f"{_MOBILE_TOKEN}{h}")
        if user_id is not None:
            pipe.delete(f"{_MOBILE_USER}{user_id}")
        await pipe.execute()
