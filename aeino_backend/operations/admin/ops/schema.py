"""Pydantic schemas for admin ops endpoints."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class GatewayHealthResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    gateway_name: str
    status: Literal["ok", "degraded", "down"]
    latency_ms: int | None
    last_checked: str


class GatewayStatusOut(BaseModel):
    model_config = ConfigDict(extra="ignore", from_attributes=True)

    gateways: list[GatewayHealthResult]
