"""Admin session storage in Redis.

Separate from host sessions (auth/session.py) because admin sessions:
  - are bound to IP at login
  - have shorter TTL (8h, no rolling)
  - allow multiple concurrent sessions per admin (each is a distinct device)

Key layout (Redis DB 0):
  admin_session:{sid}            JSON {user_id, csrf_secret, ip, created_at, role, email}  TTL=8h
  admin_session:user:{uid}:{sid} marker for "list my sessions" + bulk revoke  TTL=8h
  admin_preauth:{token}          JSON {user_id, stage}  TTL=5m (between password+TOTP)
"""

import json
import secrets
import time
from typing import Any

from redis.asyncio import Redis

from settings import settings

_SESSION = "admin_session:"
_USER_SESSION = "admin_session:user:"
_PREAUTH = "admin_preauth:"

ADMIN_SESSION_TTL = settings.admin_session_lifetime_hours * 3600
PREAUTH_TTL = 300  # 5 min


# ─────────────── Pre-auth tokens (between step 1 and step 2) ───────────────


async def create_preauth(redis: Redis, user_id: int, stage: str = "totp") -> str:
    token = secrets.token_urlsafe(24)
    payload = json.dumps({"user_id": user_id, "stage": stage, "ts": int(time.time())})
    await redis.setex(f"{_PREAUTH}{token}", PREAUTH_TTL, payload)
    return token


async def peek_preauth(redis: Redis, token: str) -> dict[str, Any] | None:
    """Read the pre-auth token WITHOUT consuming it.

    The token must survive a failed TOTP attempt so the admin can retry within
    the 5-minute window instead of being forced back to the password step. Call
    delete_preauth explicitly once the TOTP code verifies.
    """
    raw = await redis.get(f"{_PREAUTH}{token}")
    if not raw:
        return None
    return json.loads(raw)  # type: ignore[no-any-return]


async def delete_preauth(redis: Redis, token: str) -> None:
    """Invalidate the pre-auth token — call only after a successful TOTP verify."""
    await redis.delete(f"{_PREAUTH}{token}")


# ─────────────── Full admin sessions ───────────────


async def create_admin_session(
    redis: Redis,
    user_id: int,
    role: str,
    ip: str,
    email: str | None = None,
) -> tuple[str, str]:
    """Create a new admin session bound to the given IP. Returns (sid, csrf_secret)."""
    sid = secrets.token_urlsafe(32)
    csrf_secret = secrets.token_urlsafe(32)
    payload = json.dumps(
        {
            "user_id": user_id,
            "csrf_secret": csrf_secret,
            "ip": ip,
            "role": role,
            "email": email,
            "created_at": int(time.time()),
        }
    )

    async with redis.pipeline(transaction=True) as pipe:
        pipe.setex(f"{_SESSION}{sid}", ADMIN_SESSION_TTL, payload)
        pipe.setex(f"{_USER_SESSION}{user_id}:{sid}", ADMIN_SESSION_TTL, "1")
        await pipe.execute()

    return sid, csrf_secret


async def get_admin_session(redis: Redis, sid: str) -> dict[str, Any] | None:
    raw = await redis.get(f"{_SESSION}{sid}")
    if not raw:
        return None
    return json.loads(raw)  # type: ignore[no-any-return]


async def delete_admin_session(redis: Redis, sid: str, user_id: int | None = None) -> None:
    async with redis.pipeline(transaction=True) as pipe:
        pipe.delete(f"{_SESSION}{sid}")
        if user_id is not None:
            pipe.delete(f"{_USER_SESSION}{user_id}:{sid}")
        await pipe.execute()


async def list_user_sessions(redis: Redis, user_id: int) -> list[dict[str, Any]]:
    """List active sessions for a given admin (for 'my devices' screen)."""
    pattern = f"{_USER_SESSION}{user_id}:*"
    sessions: list[dict[str, Any]] = []
    cursor = 0
    while True:
        cursor, keys = await redis.scan(cursor=cursor, match=pattern, count=100)
        for key in keys:
            # key shape: "admin_session:user:{uid}:{sid}"
            sid = key.rsplit(":", 1)[-1]
            data = await get_admin_session(redis, sid)
            if data:
                sessions.append({"sid": sid, **data})
        if cursor == 0:
            break
    return sessions


async def revoke_all_user_sessions(redis: Redis, user_id: int) -> int:
    """Revoke every active session of an admin (used by 'reset password' etc.)."""
    sessions = await list_user_sessions(redis, user_id)
    count = 0
    for s in sessions:
        await delete_admin_session(redis, str(s["sid"]), user_id)
        count += 1
    return count
