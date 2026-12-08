from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import JSONResponse, Response

from app.config import settings
from app.deps import get_current_user_id
from app.services.csv_enricher import CSVEnricher, CSVImagePayload
from app.services.image_upload import UploadValidationError


router = APIRouter()


@router.post("/csv/enrich")
async def enrich_csv(
    csv_file: UploadFile = File(...),
    image_files: list[UploadFile] = File(...),
    filename_column: str = Form("Datei"),
    description_column: str = Form("Visuelle Beschreibung"),
    language: str = Form("de"),
    criteria_text: str | None = Form(None),
    overwrite: bool = Form(False),
    output_format: str = Form("csv"),
    user_id: str = Depends(get_current_user_id),
) -> Response:
    _ = user_id
    if language not in {"de", "en"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="language must be 'de' or 'en'")
    if criteria_text and len(criteria_text) > settings.max_criteria_chars:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"criteria_text exceeds {settings.max_criteria_chars} characters",
        )
    if not image_files:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="image_files is required")

    csv_payload = await csv_file.read()
    if not csv_payload:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="csv_file is empty")

    images: list[CSVImagePayload] = []
    for upload in image_files:
        payload = await upload.read()
        if not payload:
            continue
        images.append(
            CSVImagePayload(
                filename=upload.filename or "unnamed.jpg",
                content_type=upload.content_type,
                payload=payload,
            )
        )
    if not images:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="No non-empty image_files provided")

    output_format = (output_format or "csv").strip().lower()
    if output_format not in {"csv", "json"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="output_format must be 'csv' or 'json'",
        )

    enricher = CSVEnricher()
    try:
        if output_format == "json":
            result_payload = enricher.enrich_json(
                csv_payload=csv_payload,
                images=images,
                filename_column=filename_column.strip() or "Datei",
                description_column=description_column.strip() or "Visuelle Beschreibung",
                language=language,
                criteria_text=criteria_text,
                overwrite=overwrite,
            )
        else:
            result_bytes = enricher.enrich(
                csv_payload=csv_payload,
                images=images,
                filename_column=filename_column.strip() or "Datei",
                description_column=description_column.strip() or "Visuelle Beschreibung",
                language=language,
                criteria_text=criteria_text,
                overwrite=overwrite,
            )
    except UploadValidationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="csv_file must be UTF-8 encoded",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    csv_name = Path(csv_file.filename or "input.csv").stem
    if output_format == "json":
        download_name = f"{csv_name}_enriched.json"
        return JSONResponse(
            content=result_payload,  # type: ignore[arg-type]
            headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
        )

    download_name = f"{csv_name}_enriched.csv"
    return Response(
        content=result_bytes,  # type: ignore[arg-type]
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
    )
