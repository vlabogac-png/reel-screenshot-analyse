from __future__ import annotations

from pathlib import Path
import re

from sqlalchemy.orm import Session

from app.models import AnalysisJob, AnalysisResult, Artifact, ArtifactType, JobStatus
from app.services.errors import PipelineError, TransientPipelineError
from app.services.hook_scoring import HookScorer
from app.services.ocr import OCRService
from app.services.types import HookSelection
from app.services.vision_description import VisionDescriber

DEFAULT_VISUAL_CRITERIA_PROMPT = (
    "Analysiere den Screenshot dieses Reels und erstelle eine kompakte visuelle Beschreibung in Stichpunkten.\n"
    "Ziel: Anhand dieser Beschreibung soll ein passendes Video aus einer Bibliothek ausgewählt werden können.\n"
    "Beschreibe folgende Punkte:\n"
    "\n"
    "Setting: (z.B. Homeoffice, Studio, Outdoor, Café, …)\n"
    "Bildaufbau: (z.B. Talking Head Nahaufnahme, Halbtotale, Person + Text-Overlay, nur B-Roll, …)\n"
    "Farbstimmung: (z.B. warm & hell, kühl & clean, moody & dunkel, …)\n"
    "Person: (z.B. spricht in Kamera, Gestik, stehend/sitzend, casual/business – oder \"keine Person sichtbar\")\n"
    "Energie: (z.B. ruhig-informativ, energetisch-motivierend, locker-unterhaltsam, …)\n"
    "Besonderheiten: (z.B. Screen-Recording, Split-Screen, Requisiten, besondere Perspektive – oder \"keine\")\n"
    "\n"
    "Halte jede Beschreibung auf 3-8 Wörter pro Punkt. Keine Interpretation des Inhalts, nur visuelle Beschreibung."
)


class AnalysisPipeline:
    _HOOK_SOURCE_OPENAI = "openai_vision"
    _HOOK_SOURCE_OCR = "ocr_fallback"
    _HOOK_SOURCE_NONE = "none"
    _UI_NOISE_TERMS = {
        "audio nicht verfügbar",
        "audio nicht verfugbar",
        "audio unavailable",
        "folgen",
        "follow",
        "likes",
        "kommentare",
        "comments",
        "datei",
        "format",
        "dimensionen",
        "caption",
        "caption raw",
        "media type",
        "strategy",
        "account",
        "ergebnis",
        "antwort",
        "confidence",
    }

    def __init__(self, db: Session) -> None:
        self.db = db
        self.ocr_service = OCRService()
        self.hook_scorer = HookScorer()
        self.vision_describer = VisionDescriber()

    def run(self, analysis_id: str) -> None:
        job = self.db.get(AnalysisJob, analysis_id)
        if job is None:
            return

        self._set_job_state(job, JobStatus.PROCESSING, progress=10)

        try:
            self._run_real(job)
            self._set_job_state(job, JobStatus.DONE, progress=100, error_code=None, error_message=None)
        except PipelineError as exc:
            self._set_job_state(job, JobStatus.FAILED, progress=100, error_code=exc.code, error_message=exc.message)
            if exc.transient:
                raise TransientPipelineError(exc.code, exc.message) from exc
        except Exception as exc:
            self._set_job_state(
                job,
                JobStatus.FAILED,
                progress=100,
                error_code="FAILED_INTERNAL",
                error_message=str(exc),
            )
            raise

    def _run_real(self, job: AnalysisJob) -> None:
        source_artifact = (
            self.db.query(Artifact)
            .filter(Artifact.job_id == job.id, Artifact.artifact_type == ArtifactType.SOURCE_IMAGE)
            .order_by(Artifact.created_at.desc())
            .first()
        )

        if source_artifact is None:
            raise PipelineError("FAILED_IMAGE_DECODE", "Source image artifact is missing")

        image_path = Path(source_artifact.storage_path)
        self._set_progress(job, 35)

        # OpenAI is primary hook extractor; OCR is fallback.
        hook: HookSelection | None = None
        hook_source = self._HOOK_SOURCE_NONE

        openai_hook_text = self.vision_describer.extract_hook_text(image_path, language=job.language)
        if self._is_valid_openai_hook(openai_hook_text):
            hook = HookSelection(
                text=openai_hook_text.strip(),
                timestamp_sec=0.0,
                confidence=0.9,
                frame_path=image_path,
                score=0.9,
            )
            hook_source = self._HOOK_SOURCE_OPENAI

        self._set_progress(job, 55)

        if hook is None:
            try:
                candidates = self.ocr_service.extract_from_image(image_path)
            except Exception as exc:
                raise PipelineError("FAILED_OCR", "OCR processing failed") from exc

            ocr_hook = self.hook_scorer.choose(candidates)
            if ocr_hook is not None:
                hook = ocr_hook
                hook_source = self._HOOK_SOURCE_OCR

        self._set_progress(job, 70)

        effective_criteria_text = self._effective_criteria_text(job.criteria_text)
        try:
            description = self.vision_describer.describe_image(
                image_path,
                language=job.language,
                criteria_text=effective_criteria_text,
            )
        except Exception as exc:
            raise PipelineError("FAILED_DESCRIPTION", "Image description failed") from exc

        result = self._upsert_result(job, hook, hook_source, description, effective_criteria_text)
        result.criteria_text_used = effective_criteria_text
        self.db.flush()

        self._set_progress(job, 95)

    @staticmethod
    def _normalize_text(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip()

    @classmethod
    def _is_valid_openai_hook(cls, hook_text: str | None) -> bool:
        if not hook_text:
            return False

        cleaned = cls._normalize_text(hook_text)
        if len(cleaned) < 8:
            return False

        words = [token for token in re.split(r"\s+", cleaned) if token]
        if len(words) < 3:
            return False

        lowered = cleaned.lower()
        if any(term in lowered for term in cls._UI_NOISE_TERMS):
            return False

        return True

    def _upsert_result(
        self,
        job: AnalysisJob,
        hook: HookSelection | None,
        hook_source: str,
        description: str,
        criteria_text_used: str,
    ) -> AnalysisResult:
        result = job.result
        if result is None:
            result = AnalysisResult(
                job_id=job.id,
                hook_text=hook.text if hook else None,
                hook_timestamp_sec=None,
                hook_confidence=hook.confidence if hook else None,
                hook_source=hook_source,
                description_short=description,
                description_language=job.language,
                criteria_text_used=criteria_text_used,
            )
            self.db.add(result)
        else:
            result.hook_text = hook.text if hook else None
            result.hook_timestamp_sec = None
            result.hook_confidence = hook.confidence if hook else None
            result.hook_source = hook_source
            result.description_short = description
            result.description_language = job.language
            result.criteria_text_used = criteria_text_used

        self.db.flush()
        return result

    @staticmethod
    def _effective_criteria_text(criteria_text: str | None) -> str:
        custom = (criteria_text or "").strip()
        return custom if custom else DEFAULT_VISUAL_CRITERIA_PROMPT

    def _set_progress(self, job: AnalysisJob, progress: int) -> None:
        job.progress = progress
        self.db.flush()
        self.db.commit()

    def _set_job_state(
        self,
        job: AnalysisJob,
        status: JobStatus,
        progress: int,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        job.status = status
        job.progress = progress
        job.error_code = error_code
        job.error_message = error_message
        self.db.flush()
        self.db.commit()
