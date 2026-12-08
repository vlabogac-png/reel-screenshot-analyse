from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image

from app.api.routes.analyses import router as analyses_router
from app.api.routes.artifacts import router as artifacts_router
from app.api.routes.csv_tools import router as csv_tools_router
from app.api.routes.health import router as health_router
from app.api.routes.integrations import router as integrations_router
from app.config import settings
from app.database import init_db


app = FastAPI(title=settings.app_name)
logger = logging.getLogger(__name__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    settings.storage_root.mkdir(parents=True, exist_ok=True)
    Image.MAX_IMAGE_PIXELS = settings.max_image_pixels
    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
    except Exception as exc:  # pragma: no cover - startup guard
        logger.warning("HEIF opener could not be registered: %s", exc)
    init_db()


app.include_router(health_router, prefix=settings.api_prefix, tags=["health"])
app.include_router(analyses_router, prefix=settings.api_prefix, tags=["analyses"])
app.include_router(csv_tools_router, prefix=settings.api_prefix, tags=["csv"])
app.include_router(integrations_router, prefix=settings.api_prefix, tags=["integrations"])
app.include_router(artifacts_router, prefix=settings.api_prefix, tags=["artifacts"])
