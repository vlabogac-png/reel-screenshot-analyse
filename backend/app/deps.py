from __future__ import annotations

from fastapi import Header

from app.config import settings


def get_current_user_id(x_user_id: str | None = Header(default=None)) -> str:
    return x_user_id or settings.default_user_id
