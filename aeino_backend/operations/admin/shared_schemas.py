"""Shared response schemas reused across all admin routers."""

from pydantic import BaseModel


class MessageOkOut(BaseModel):
    message: str = "ok"


class OkOut(BaseModel):
    ok: bool = True


class UserIdOut(BaseModel):
    user_id: int
