from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.deps import get_current_user_id
from app.models import AnalysisJob, AnalysisResult, Artifact, ArtifactType, JobStatus
from app.schemas import (
    AnalysisCreateResponse,
    AnalysisResultResponse,
    AnalysisStatusResponse,
    DescriptionOut,
    HookOut,
    JobListItem,
    JobListResponse,
    RetryResponse,
    SourceOut,
)
from app.services.image_upload import ImageUploadValidator, UploadValidationError
from app.services.storage import ArtifactStorage
from app.tasks import process_analysis_job


router = APIRouter()


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


@router.post("/analyses", response_model=AnalysisCreateResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_analysis(
    image_file: UploadFile = File(...),
    language: str = Form("de"),
    criteria_text: str | None = Form(None),
    output_mode: str = Form("hook_and_description"),
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> AnalysisCreateResponse:
    if language not in {"de", "en"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="language must be 'de' or 'en'")

    if output_mode != "hook_and_description":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="output_mode must be 'hook_and_description'",
        )

    if criteria_text and len(criteria_text) > settings.max_criteria_chars:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"criteria_text exceeds {settings.max_criteria_chars} characters",
        )

    payload = await image_file.read()
    validator = ImageUploadValidator()
    try:
        validated = validator.validate(
            filename=image_file.filename,
            content_type=image_file.content_type,
            payload=payload,
        )
    except UploadValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc

    job = AnalysisJob(
        user_id=user_id,
        instagram_url=None,
        source_type="image_upload",
        source_name=validated.source_name,
        source_mime_type=validated.source_mime_type,
        source_size_bytes=validated.source_size_bytes,
        source_width=validated.source_width,
        source_height=validated.source_height,
        criteria_text=(criteria_text.strip() if criteria_text else None),
        language=language,
        output_mode=output_mode,
        status=JobStatus.QUEUED,
        progress=0,
    )
    db.add(job)
    db.flush()

    storage = ArtifactStorage()
    stored_path = storage.persist_bytes(job.id, validated.normalized_bytes, validated.storage_filename)

    artifact = Artifact(
        job_id=job.id,
        artifact_type=ArtifactType.SOURCE_IMAGE,
        storage_path=str(stored_path),
        mime_type="image/jpeg",
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=settings.artifact_url_ttl_seconds),
    )
    db.add(artifact)
    db.commit()

    process_analysis_job.delay(job.id)

    return AnalysisCreateResponse(analysis_id=job.id, status=job.status.value)


@router.get("/analyses", response_model=JobListResponse)
def list_analyses(
    limit: int = 50,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> JobListResponse:
    rows = (
        db.query(AnalysisJob)
        .filter(AnalysisJob.user_id == user_id)
        .order_by(AnalysisJob.created_at.desc())
        .limit(min(max(1, limit), 200))
        .all()
    )

    return JobListResponse(
        items=[
            JobListItem(
                id=row.id,
                status=row.status.value,
                progress=row.progress,
                created_at=row.created_at,
                source_name=row.source_name,
            )
            for row in rows
        ]
    )


@router.get("/analyses/{analysis_id}", response_model=AnalysisStatusResponse)
def get_analysis_status(
    analysis_id: str,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> AnalysisStatusResponse:
    job = db.get(AnalysisJob, analysis_id)
    if job is None or job.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="analysis not found")

    return AnalysisStatusResponse(
        analysis_id=job.id,
        status=job.status.value,
        progress=job.progress,
        error_code=job.error_code,
        error_message=job.error_message,
        created_at=job.created_at,
    )


@router.get("/analyses/{analysis_id}/result", response_model=AnalysisResultResponse)
def get_analysis_result(
    analysis_id: str,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> AnalysisResultResponse:
    job = db.get(AnalysisJob, analysis_id)
    if job is None or job.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="analysis not found")

    if job.status != JobStatus.DONE:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="analysis not completed")

    result: AnalysisResult | None = job.result
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="analysis result not found")

    source_artifact = (
        db.query(Artifact)
        .filter(Artifact.job_id == job.id, Artifact.artifact_type == ArtifactType.SOURCE_IMAGE)
        .order_by(Artifact.created_at.desc())
        .first()
    )

    image_url: str | None = None
    if source_artifact is not None and _to_utc(source_artifact.expires_at) > datetime.now(timezone.utc):
        image_url = ArtifactStorage().build_signed_url(source_artifact)

    return AnalysisResultResponse(
        analysis_id=job.id,
        source=SourceOut(
            type=job.source_type,
            filename=job.source_name,
            mime_type=job.source_mime_type,
            size_bytes=job.source_size_bytes,
            width=job.source_width,
            height=job.source_height,
            image_url=image_url,
        ),
        hook=HookOut(
            text=result.hook_text,
            timestamp_sec=None,
            confidence=result.hook_confidence,
            source=result.hook_source or "none",
            frame_url=image_url,
        ),
        description=DescriptionOut(
            short=result.description_short,
            language=result.description_language,
            criteria_text_used=result.criteria_text_used,
        ),
        created_at=result.created_at,
    )


@router.post("/analyses/{analysis_id}/retry", response_model=RetryResponse)
def retry_analysis(
    analysis_id: str,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> RetryResponse:
    job = db.get(AnalysisJob, analysis_id)
    if job is None or job.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="analysis not found")

    if job.status not in {JobStatus.FAILED, JobStatus.DONE}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="analysis cannot be retried yet")

    job.status = JobStatus.QUEUED
    job.progress = 0
    job.error_code = None
    job.error_message = None
    db.commit()

    process_analysis_job.delay(job.id)

    return RetryResponse(analysis_id=job.id, status=job.status.value)
