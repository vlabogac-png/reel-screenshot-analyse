from __future__ import annotations

from celery import Celery

from app.config import settings


celery_app = Celery(
    "insta_inspo",
    broker=settings.broker_url,
    backend=settings.result_backend,
    include=["app.tasks"],
)
celery_app.conf.update(
    task_track_started=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_always_eager=settings.celery_task_always_eager,
)
