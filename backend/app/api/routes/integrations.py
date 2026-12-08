from __future__ import annotations

from fastapi import APIRouter, HTTPException, status


router = APIRouter()


@router.post("/integrations/meta/connect")
def connect_meta():
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="Meta integration is deprecated in screenshot-only mode",
    )


@router.post("/integrations/google-sheets/connect")
def connect_google_sheets():
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="Google Sheets integration is not supported in the CSV-only mode",
    )

