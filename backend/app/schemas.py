from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class AnalysisCreateResponse(BaseModel):
    analysis_id: str
    status: str


class AnalysisStatusResponse(BaseModel):
    analysis_id: str
    status: str
    progress: int
    error_code: str | None
    error_message: str | None
    created_at: datetime


class SourceOut(BaseModel):
    type: str
    filename: str
    mime_type: str
    size_bytes: int
    width: int
    height: int
    image_url: str | None


class HookOut(BaseModel):
    text: str | None
    timestamp_sec: float | None
    confidence: float | None
    source: Literal["openai_vision", "ocr_fallback", "none"]
    frame_url: str | None


class DescriptionOut(BaseModel):
    short: str
    language: str
    criteria_text_used: str | None


class AnalysisResultResponse(BaseModel):
    analysis_id: str
    source: SourceOut
    hook: HookOut
    description: DescriptionOut
    created_at: datetime


class RetryResponse(BaseModel):
    analysis_id: str
    status: str


class JobListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    progress: int
    created_at: datetime
    source_name: str


class JobListResponse(BaseModel):
    items: list[JobListItem]
