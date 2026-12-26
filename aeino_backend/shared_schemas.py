"""Shared Pydantic response schemas used by multiple modules.

Import from here (not re-define per module) to keep the response contract uniform.
"""

from pydantic import BaseModel


class StatusResponse(BaseModel):
    status: str = "success"


class IdResponse(BaseModel):
    id: int


class DetailResponse(BaseModel):
    detail: str
