from __future__ import annotations

from app.celery_app import celery_app
from app.database import SessionLocal
from app.services.errors import TransientPipelineError
from app.services.pipeline import AnalysisPipeline


@celery_app.task(
    bind=True,
    autoretry_for=(TransientPipelineError,),
    retry_backoff=True,
    retry_backoff_max=120,
    retry_jitter=True,
    retry_kwargs={"max_retries": 5},
)
def process_analysis_job(self, analysis_id: str) -> None:
    db = SessionLocal()
    try:
        pipeline = AnalysisPipeline(db)
        pipeline.run(analysis_id)
    finally:
        db.close()
