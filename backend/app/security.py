from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timezone

from cryptography.fernet import Fernet
from itsdangerous import BadSignature, URLSafeSerializer

from app.config import settings


def _fernet() -> Fernet:
    digest = hashlib.sha256(settings.encryption_secret.encode("utf-8")).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_text(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_text(value: str | None) -> str | None:
    if not value:
        return None
    return _fernet().decrypt(value.encode("utf-8")).decode("utf-8")


def sign_artifact_token(artifact_id: str, expires_at: datetime) -> str:
    serializer = URLSafeSerializer(settings.artifact_signing_secret, salt="artifact-token")
    payload = {"artifact_id": artifact_id, "exp": int(expires_at.timestamp())}
    return serializer.dumps(payload)


def verify_artifact_token(token: str, artifact_id: str) -> bool:
    serializer = URLSafeSerializer(settings.artifact_signing_secret, salt="artifact-token")
    try:
        payload = serializer.loads(token)
    except BadSignature:
        return False

    if payload.get("artifact_id") != artifact_id:
        return False

    exp = payload.get("exp")
    now = int(datetime.now(timezone.utc).timestamp())
    return isinstance(exp, int) and exp >= now
