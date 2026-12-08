from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path("/tmp/insta_inspo_test.db")
if TEST_DB.exists():
    TEST_DB.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["CELERY_TASK_ALWAYS_EAGER"] = "true"
os.environ["MOCK_EXTERNAL_SERVICES"] = "true"
os.environ["ENCRYPTION_SECRET"] = "test-secret"
os.environ["ARTIFACT_SIGNING_SECRET"] = "test-sign-secret"

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def reset_database() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)
