from __future__ import annotations

import csv
import io
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
import re
import unicodedata

from app.services.image_upload import ImageUploadValidator, UploadValidationError
from app.services.pipeline import DEFAULT_VISUAL_CRITERIA_PROMPT
from app.services.vision_description import VisionDescriber


@dataclass(slots=True)
class CSVImagePayload:
    filename: str
    content_type: str | None
    payload: bytes


@dataclass(slots=True)
class CSVEnrichStats:
    rows_total: int = 0
    rows_enriched: int = 0
    rows_skipped_existing: int = 0
    rows_missing_filename: int = 0
    rows_missing_image: int = 0
    images_provided: int = 0
    images_valid: int = 0
    images_invalid: int = 0
    images_used: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "rows_total": self.rows_total,
            "rows_enriched": self.rows_enriched,
            "rows_skipped_existing": self.rows_skipped_existing,
            "rows_missing_filename": self.rows_missing_filename,
            "rows_missing_image": self.rows_missing_image,
            "images_provided": self.images_provided,
            "images_valid": self.images_valid,
            "images_invalid": self.images_invalid,
            "images_used": self.images_used,
        }


@dataclass(slots=True)
class _PreparedImages:
    image_map: dict[str, list[Path]]
    temp_paths: list[Path]
    valid_count: int
    invalid_count: int
    invalid_filenames: list[str]
    path_to_source_name: dict[Path, str]
    path_to_keys: dict[Path, set[str]]


@dataclass(slots=True)
class _EnrichResult:
    filename_field: str
    description_field: str
    fieldnames: list[str]
    rows: list[dict[str, str | None]]
    dialect: csv.Dialect
    criteria_text_used: str
    stats: CSVEnrichStats
    missing_images: list[str]
    skipped_existing: list[str]
    invalid_images: list[str]
    skipped_rows: list[dict[str, object]]
    skipped_images: list[dict[str, object]]


class CSVEnricher:
    def __init__(self) -> None:
        self._validator = ImageUploadValidator()
        self._describer = VisionDescriber()

    def enrich(
        self,
        *,
        csv_payload: bytes,
        images: list[CSVImagePayload],
        filename_column: str,
        description_column: str,
        language: str,
        criteria_text: str | None,
        overwrite: bool,
    ) -> bytes:
        result, temp_paths = self._enrich_rows(
            csv_payload=csv_payload,
            images=images,
            filename_column=filename_column,
            description_column=description_column,
            language=language,
            criteria_text=criteria_text,
            overwrite=overwrite,
        )
        try:
            output = io.StringIO(newline="")
            writer = csv.DictWriter(output, fieldnames=result.fieldnames, dialect=result.dialect)
            writer.writeheader()
            writer.writerows(result.rows)
            # UTF-8 BOM makes Excel handle umlauts more reliably.
            return output.getvalue().encode("utf-8-sig")
        finally:
            for temp_path in temp_paths:
                temp_path.unlink(missing_ok=True)

    def enrich_json(
        self,
        *,
        csv_payload: bytes,
        images: list[CSVImagePayload],
        filename_column: str,
        description_column: str,
        language: str,
        criteria_text: str | None,
        overwrite: bool,
    ) -> dict[str, object]:
        result, temp_paths = self._enrich_rows(
            csv_payload=csv_payload,
            images=images,
            filename_column=filename_column,
            description_column=description_column,
            language=language,
            criteria_text=criteria_text,
            overwrite=overwrite,
        )
        try:
            return {
                "filename_column": result.filename_field,
                "description_column": result.description_field,
                "language": language,
                "criteria_text_used": result.criteria_text_used,
                "fieldnames": result.fieldnames,
                "rows": result.rows,
                "stats": result.stats.to_dict(),
                "missing_images": result.missing_images,
                "skipped_existing": result.skipped_existing,
                "invalid_images": result.invalid_images,
                "skipped_rows": result.skipped_rows,
                "skipped_images": result.skipped_images,
            }
        finally:
            for temp_path in temp_paths:
                temp_path.unlink(missing_ok=True)

    def _enrich_rows(
        self,
        *,
        csv_payload: bytes,
        images: list[CSVImagePayload],
        filename_column: str,
        description_column: str,
        language: str,
        criteria_text: str | None,
        overwrite: bool,
    ) -> tuple[_EnrichResult, list[Path]]:
        stats = CSVEnrichStats(images_provided=len(images))
        missing_images: set[str] = set()
        skipped_existing: set[str] = set()
        skipped_rows: list[dict[str, object]] = []
        referenced_keys: set[str] = set()
        skipped_existing_keys: set[str] = set()

        text = csv_payload.decode("utf-8-sig")
        sample = text[:8192]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=[",", ";", "\t", "|"])
        except csv.Error:
            dialect = csv.excel

        source = io.StringIO(text, newline="")
        reader = csv.DictReader(source, dialect=dialect)
        fieldnames = list(reader.fieldnames or [])
        if not fieldnames:
            raise ValueError("CSV has no header row")

        filename_field = self._resolve_header(fieldnames, filename_column)
        if filename_field is None:
            raise ValueError(f"Filename column '{filename_column}' not found in CSV header")

        description_field = self._resolve_header(fieldnames, description_column) or description_column
        out_fieldnames = list(fieldnames)
        if description_field not in out_fieldnames:
            out_fieldnames.append(description_field)

        row_list: list[dict[str, str | None]] = list(reader)
        stats.rows_total = len(row_list)

        prepared = self._prepare_image_map(images)
        stats.images_valid = prepared.valid_count
        stats.images_invalid = prepared.invalid_count

        effective_criteria = (criteria_text or "").strip() or DEFAULT_VISUAL_CRITERIA_PROMPT

        # Avoid duplicated OpenAI calls if the same image is referenced multiple times.
        description_cache: dict[Path, str] = {}
        used_paths: set[Path] = set()

        for row_index, row in enumerate(row_list):
            filename_value = str(row.get(filename_field) or "").strip()
            if not filename_value:
                stats.rows_missing_filename += 1
                skipped_rows.append(
                    {
                        "row_index": row_index,
                        "filename": None,
                        "reason_code": "missing_filename",
                        "reason": "Filename column is empty",
                    }
                )
                continue

            lookup_keys = self._name_keys(filename_value)
            referenced_keys.update(lookup_keys)

            existing = str(row.get(description_field) or "").strip()
            if existing and not overwrite:
                stats.rows_skipped_existing += 1
                skipped_existing.add(filename_value)
                skipped_existing_keys.update(lookup_keys)
                skipped_rows.append(
                    {
                        "row_index": row_index,
                        "filename": filename_value,
                        "reason_code": "skipped_existing",
                        "reason": "Description already present and overwrite=false",
                    }
                )
                continue

            image_path = self._lookup_image_path(prepared.image_map, filename_value)
            if image_path is None:
                stats.rows_missing_image += 1
                missing_images.add(filename_value)
                skipped_rows.append(
                    {
                        "row_index": row_index,
                        "filename": filename_value,
                        "reason_code": "missing_image",
                        "reason": "No matching uploaded image found for this filename",
                        "lookup_keys": lookup_keys,
                    }
                )
                continue

            stats.images_used += 1
            used_paths.add(image_path)
            cached = description_cache.get(image_path)
            if cached is None:
                cached = self._describer.describe_image(
                    image_path=image_path,
                    language=language,
                    criteria_text=effective_criteria,
                ).strip()
                description_cache[image_path] = cached
            description = cached
            if description:
                row[description_field] = description
                stats.rows_enriched += 1

        skipped_images: list[dict[str, object]] = []
        for image_path, source_name in prepared.path_to_source_name.items():
            if image_path in used_paths:
                continue
            keys = prepared.path_to_keys.get(image_path) or set()
            referenced = bool(keys & referenced_keys)
            if not referenced:
                reason_code = "not_referenced_in_csv"
                reason = "Image uploaded but not referenced in CSV"
            elif bool(keys & skipped_existing_keys):
                reason_code = "skipped_existing"
                reason = "Image referenced but row(s) were skipped (existing description, overwrite=false)"
            else:
                reason_code = "referenced_but_unused"
                reason = "Image referenced but not used (unexpected)"
            skipped_images.append(
                {
                    "filename": source_name,
                    "reason_code": reason_code,
                    "reason": reason,
                    "referenced_in_csv": referenced,
                }
            )

        return (
            _EnrichResult(
                filename_field=filename_field,
                description_field=description_field,
                fieldnames=out_fieldnames,
                rows=row_list,
                dialect=dialect,
                criteria_text_used=effective_criteria,
                stats=stats,
                missing_images=sorted(missing_images),
                skipped_existing=sorted(skipped_existing),
                invalid_images=prepared.invalid_filenames,
                skipped_rows=skipped_rows,
                skipped_images=sorted(skipped_images, key=lambda item: str(item.get("filename") or "")),
            ),
            prepared.temp_paths,
        )

    def _prepare_image_map(
        self, images: list[CSVImagePayload]
    ) -> _PreparedImages:
        image_map: dict[str, list[Path]] = defaultdict(list)
        temp_paths: list[Path] = []
        invalid_count = 0
        invalid_filenames: list[str] = []
        path_to_source_name: dict[Path, str] = {}
        path_to_keys: dict[Path, set[str]] = {}
        for image in images:
            try:
                validated = self._validator.validate(
                    filename=image.filename,
                    content_type=image.content_type,
                    payload=image.payload,
                )
            except UploadValidationError:
                # CSV enrichment should be tolerant when a folder selection includes
                # non-image files (e.g. .DS_Store). We just skip invalid entries.
                invalid_count += 1
                invalid_filenames.append(image.filename or "unnamed")
                continue
            suffix = Path(validated.storage_filename).suffix.lower() or ".jpg"
            with tempfile.NamedTemporaryFile(mode="wb", suffix=suffix, delete=False) as temp:
                temp.write(validated.normalized_bytes)
                temp_path = Path(temp.name)
            temp_paths.append(temp_path)
            path_to_source_name[temp_path] = validated.source_name
            path_to_keys[temp_path] = set(self._name_keys(validated.source_name))

            for key in self._name_keys(validated.source_name):
                image_map[key].append(temp_path)

        if not image_map:
            raise ValueError(
                "No valid image files provided (supported: HEIC/HEIF/PNG/JPG/JPEG)."
                + (f" Skipped {invalid_count} invalid file(s)." if invalid_count else "")
            )
        return _PreparedImages(
            image_map=image_map,
            temp_paths=temp_paths,
            valid_count=len(temp_paths),
            invalid_count=invalid_count,
            invalid_filenames=sorted(set(invalid_filenames)),
            path_to_source_name=path_to_source_name,
            path_to_keys=path_to_keys,
        )

    @staticmethod
    def _resolve_header(headers: list[str], preferred: str) -> str | None:
        wanted = preferred.strip().lower()
        for header in headers:
            if header.strip().lower() == wanted:
                return header
        return None

    @staticmethod
    def _strip_invisible(value: str) -> str:
        # Remove control/format characters (e.g. zero-width spaces) that can
        # break filename matching while still looking "identical" in UIs.
        normalized = unicodedata.normalize("NFKC", value)
        return "".join(ch for ch in normalized if not unicodedata.category(ch).startswith("C"))

    @staticmethod
    def _name_keys(value: str) -> list[str]:
        raw = (value or "").strip()
        if not raw:
            return []

        # Normalize common CSV filename variants:
        # - windows paths (backslashes)
        # - quoted strings
        # - full relative paths
        raw = raw.strip().strip('"').strip("'")
        raw = raw.replace("\\", "/").strip()
        raw = raw.split("/")[-1].strip()
        raw = raw.strip().strip('"').strip("'").strip()
        raw = CSVEnricher._strip_invisible(raw)
        raw = raw.strip().lower()
        if not raw:
            return []

        path = Path(raw)
        keys = [raw]
        stem = path.stem.strip().lower()
        if stem and stem not in keys:
            keys.append(stem)

        # Canonical key (letters+digits only) to survive stray punctuation/invisible chars.
        canonical_raw = re.sub(r"[^a-z0-9]+", "", raw)
        canonical_stem = re.sub(r"[^a-z0-9]+", "", stem)
        for candidate in (canonical_raw, canonical_stem):
            if candidate and candidate not in keys:
                keys.append(candidate)
        return keys

    def _lookup_image_path(self, image_map: dict[str, list[Path]], filename: str) -> Path | None:
        for key in self._name_keys(filename):
            candidates = image_map.get(key)
            if candidates:
                return candidates[0]
        return None
