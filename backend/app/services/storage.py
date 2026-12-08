from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from app.config import settings
from app.models import Artifact
from app.security import sign_artifact_token


class ArtifactStorage:
    def __init__(self) -> None:
        settings.storage_root.mkdir(parents=True, exist_ok=True)

    def persist_file(self, job_id: str, source_path: Path) -> Path:
        destination_dir = settings.storage_root / job_id
        destination_dir.mkdir(parents=True, exist_ok=True)

        destination_path = destination_dir / f"{uuid.uuid4()}_{source_path.name}"
        shutil.copy2(source_path, destination_path)
        return destination_path

    def persist_bytes(self, job_id: str, file_bytes: bytes, filename: str) -> Path:
        destination_dir = settings.storage_root / job_id
        destination_dir.mkdir(parents=True, exist_ok=True)

        destination_path = destination_dir / f"{uuid.uuid4()}_{filename}"
        destination_path.write_bytes(file_bytes)
        return destination_path

    def build_signed_url(self, artifact: Artifact) -> str:
        token = sign_artifact_token(artifact.id, artifact.expires_at)
        return f"{settings.api_prefix}/artifacts/{artifact.id}?token={token}"
