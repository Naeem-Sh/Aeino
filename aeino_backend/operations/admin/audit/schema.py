"""Pydantic schemas for audit log viewer."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AuditLogOut(BaseModel):
    id: int
    actor_user_id: int | None = None
    actor_role: str | None = None
    actor_email: str | None = None
    actor_phone: str | None = None
    action: str | None = None
    resource_type: str | None = None
    resource_id: int | None = None
    request_method: str
    request_path: str
    query_string: str | None = None
    ip_address: str
    user_agent: str | None = None
    request_id: str | None = None
    status_code: int
    duration_ms: int
    request_body: dict[str, object] | None = None
    response_summary: str | None = None
    error_code: str | None = None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class AuditLogListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[AuditLogOut]
    total: int
    page: int
    page_size: int


class LoginEventOut(BaseModel):
    id: int
    user_id: int
    phone: str | None = None
    email: str | None = None
    event_type: str
    success: bool
    ip_address: str
    user_agent: str | None = None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class LoginEventListOut(BaseModel):
    items: list[LoginEventOut]
    total: int
    page: int
    page_size: int

    model_config = ConfigDict(from_attributes=True)


class AuditStatsOut(BaseModel):
    total_events: int
    error_events: int
    unique_actors: int
    last_event_at: datetime | None = None
