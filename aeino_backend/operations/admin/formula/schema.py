"""Pydantic schemas for formula management."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class FormulaTemplateOut(BaseModel):
    id: int
    code: str
    label_fa: str
    description_fa: str | None = None
    is_active: bool
    context_keys: list[str]
    current_version_number: int | None = None
    current_expression: str | None = None
    versions_count: int = 0
    model_config = ConfigDict(from_attributes=True)


class FormulaTemplateCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str = Field(..., min_length=3, max_length=80, pattern=r"^[a-z][a-z0-9_.]*$")
    label_fa: str = Field(..., min_length=1, max_length=160)
    description_fa: str | None = None


class FormulaTemplateUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    label_fa: str | None = Field(None, min_length=1, max_length=160)
    description_fa: str | None = None
    is_active: bool | None = None


class FormulaVersionOut(BaseModel):
    id: int
    template_id: int
    version_number: int
    expression: str
    notes: str | None = None
    is_current: bool
    created_by_user_id: int
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class FormulaVersionCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    expression: str = Field(..., min_length=1, max_length=4000)
    notes: str | None = None
    activate_immediately: bool = False


class FormulaPreviewIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    expression: str = Field(..., min_length=1, max_length=4000)
    template_code: str
    variables: dict[str, object] | None = None


class FormulaPreviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ok: bool
    result: object | None = None
    error_code: str | None = None
    error_detail: str | None = None
    variables_used: dict[str, object]


class FormulaEvalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    template_code: str
    version_number: int
    result: object


class FormulaContextEntry(BaseModel):
    variables: dict[str, str]
    sample: dict[str, object]


class FormulaContextsOut(BaseModel):
    contexts: dict[str, FormulaContextEntry]
    safe_functions: list[str]
