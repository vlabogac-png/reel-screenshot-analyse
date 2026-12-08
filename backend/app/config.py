from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Insta Inspo Hook API"
    app_env: str = "development"
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg2://insta:insta@postgres:5432/insta_inspo"

    redis_url: str = "redis://redis:6379/0"
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None
    celery_task_always_eager: bool = False

    storage_root: Path = Path("/tmp/insta-inspo-artifacts")
    artifact_signing_secret: str = "change-this-secret"
    artifact_url_ttl_seconds: int = 86400

    encryption_secret: str = "replace-this-encryption-secret"

    mock_external_services: bool = False

    openai_api_key: str | None = None
    openai_hook_model: str = "gpt-4.1"
    openai_vision_model: str = "gpt-4.1-mini"
    openai_text_model: str = "gpt-4.1-mini"
    enable_llm_normalization: bool = True

    max_upload_bytes: int = 25 * 1024 * 1024
    max_criteria_chars: int = 2000
    max_image_pixels: int = 50_000_000
    ocr_exclude_bottom_ratio: float = 0.25
    ocr_exclude_top_ratio: float = 0.05
    ocr_exclude_right_ratio: float = 0.14
    ocr_min_confidence: float = 8.0
    ocr_languages: str = "deu+eng"

    default_user_id: str = "demo-user"

    @property
    def broker_url(self) -> str:
        return self.celery_broker_url or self.redis_url

    @property
    def result_backend(self) -> str:
        return self.celery_result_backend or self.redis_url


settings = Settings()
