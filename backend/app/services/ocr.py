from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps, ImageStat

from app.config import settings
from app.services.types import OCRCandidate


class OCRService:
    def extract_from_image(self, image_path: Path) -> list[OCRCandidate]:
        try:
            import pytesseract
        except ImportError:
            return self._mock_candidates_if_enabled(image_path)

        try:
            image = Image.open(image_path).convert("RGB")
        except OSError:
            return []

        width, height = image.size
        crop_x1 = self._analysis_x1(width)
        crop_y0 = self._analysis_y0(height)
        crop_y1 = self._analysis_y1(height)
        if crop_x1 <= 1 or crop_y1 <= crop_y0 + 1:
            return self._mock_candidates_if_enabled(image_path)

        ocr_region = image.crop((0, crop_y0, crop_x1, crop_y1))
        gray = ocr_region.convert("L")
        contrast = min(1.0, (ImageStat.Stat(gray).stddev[0] or 0.0) / 128.0)

        grouped: dict[tuple[int, int, int], dict[str, object]] = defaultdict(
            lambda: {
                "words": [],
                "confidences": [],
                "x1": 10_000_000,
                "y1": 10_000_000,
                "x2": 0,
                "y2": 0,
                "block_key": (0, 0),
            }
        )
        block_stats: dict[tuple[int, int], dict[str, int]] = defaultdict(lambda: {"lines": 0, "words": 0})

        variants = self._build_variants(ocr_region)
        configs = self._tesseract_configs()

        for variant_idx, (_variant_name, variant_image, scale) in enumerate(variants):
            for config_idx, (_config_name, config_value) in enumerate(configs):
                try:
                    data = pytesseract.image_to_data(
                        variant_image,
                        output_type=pytesseract.Output.DICT,
                        config=config_value,
                    )
                except Exception:
                    continue

                count = len(data.get("text", []))
                for i in range(count):
                    raw_text = str(data["text"][i]).strip()
                    if not raw_text:
                        continue

                    conf_raw = str(data.get("conf", ["-1"])[i]).strip()
                    try:
                        conf_val = max(0.0, float(conf_raw))
                    except ValueError:
                        conf_val = 0.0

                    if conf_val < settings.ocr_min_confidence:
                        continue

                    block_num = int(data.get("block_num", [0])[i])
                    par_num = int(data.get("par_num", [0])[i])
                    line_num = int(data.get("line_num", [0])[i])
                    namespace = (variant_idx * 10 + config_idx + 1) * 10_000
                    block_key = (namespace + block_num, par_num)
                    key = (namespace + block_num, par_num, line_num)

                    x = int(data.get("left", [0])[i])
                    y = int(data.get("top", [0])[i])
                    w_box = int(data.get("width", [0])[i])
                    h_box = int(data.get("height", [0])[i])

                    if w_box <= 0 or h_box <= 0:
                        continue

                    x = int(x / scale)
                    y = int(y / scale)
                    w_box = max(1, int(w_box / scale))
                    h_box = max(1, int(h_box / scale))

                    x1 = max(0, min(crop_x1 - 1, x))
                    y1 = max(crop_y0, min(crop_y1 - 1, crop_y0 + y))
                    x2 = max(x1 + 1, min(crop_x1, x1 + w_box))
                    y2 = max(y1 + 1, min(crop_y1, y1 + h_box))

                    grouped[key]["words"].append(raw_text)
                    grouped[key]["confidences"].append(conf_val)
                    grouped[key]["x1"] = min(grouped[key]["x1"], x1)
                    grouped[key]["y1"] = min(grouped[key]["y1"], y1)
                    grouped[key]["x2"] = max(grouped[key]["x2"], x2)
                    grouped[key]["y2"] = max(grouped[key]["y2"], y2)
                    grouped[key]["block_key"] = block_key
                    block_stats[block_key]["words"] += 1

        candidates: list[OCRCandidate] = []
        line_records_by_block: dict[tuple[int, int], list[dict[str, float | int | str]]] = defaultdict(list)
        for group_data in grouped.values():
            words = group_data["words"]
            if not words:
                continue

            line_text = " ".join(words).strip()
            if len(line_text) < 4:
                continue

            block_key = group_data["block_key"]
            block_stats[block_key]["lines"] += 1

        for group_data in grouped.values():
            words = group_data["words"]
            if not words:
                continue

            line_text = " ".join(words).strip()
            if len(line_text) < 4:
                continue

            confidences = group_data["confidences"]
            confidence = min(1.0, (sum(confidences) / len(confidences)) / 100.0)
            x1 = group_data["x1"]
            y1 = group_data["y1"]
            x2 = group_data["x2"]
            y2 = group_data["y2"]
            area = max(1, (x2 - x1) * (y2 - y1))
            bbox_area_ratio = min(1.0, area / float(width * height))
            x_center_norm = max(0.0, min(1.0, ((x1 + x2) / 2.0) / float(width)))
            x_start_norm = max(0.0, min(1.0, x1 / float(width)))
            x_end_norm = max(0.0, min(1.0, x2 / float(width)))
            y_center_norm = max(0.0, min(1.0, ((y1 + y2) / 2.0) / float(height)))
            line_height_ratio = max(0.0, min(1.0, (y2 - y1) / float(height)))
            block_key = group_data["block_key"]
            block_line_count = block_stats[block_key]["lines"]
            block_word_count = block_stats[block_key]["words"]
            line_word_count = len(words)

            cleaned_text = self._clean_text(line_text)
            if len(cleaned_text) < 4:
                continue

            candidates.append(
                OCRCandidate(
                    text=cleaned_text,
                    confidence=confidence,
                    timestamp_sec=0.0,
                    bbox_area_ratio=bbox_area_ratio,
                    contrast=contrast,
                    frame_path=image_path,
                    x_center_norm=x_center_norm,
                    x_start_norm=x_start_norm,
                    x_end_norm=x_end_norm,
                    y_center_norm=y_center_norm,
                    line_height_ratio=line_height_ratio,
                    block_line_count=block_line_count,
                    block_word_count=block_word_count,
                    line_word_count=line_word_count,
                )
            )
            line_records_by_block[block_key].append(
                {
                    "text": cleaned_text,
                    "confidence": confidence,
                    "x1": x1,
                    "y1": y1,
                    "x2": x2,
                    "y2": y2,
                    "line_word_count": line_word_count,
                }
            )

        # Add multiline candidates to better capture common 2-3 line hook overlays.
        for block_key, line_records in line_records_by_block.items():
            if len(line_records) < 2:
                continue

            sorted_lines = sorted(line_records, key=lambda item: float(item["y1"]))
            for start in range(len(sorted_lines)):
                for span in (2, 3):
                    chunk = sorted_lines[start : start + span]
                    if len(chunk) < span:
                        continue
                    if not self._is_multiline_chunk(chunk, image_height=height):
                        continue

                    merged_text = " ".join(str(item["text"]) for item in chunk).strip()
                    merged_text = self._clean_text(merged_text)
                    if len(merged_text) < 10:
                        continue

                    x1 = min(int(item["x1"]) for item in chunk)
                    y1 = min(int(item["y1"]) for item in chunk)
                    x2 = max(int(item["x2"]) for item in chunk)
                    y2 = max(int(item["y2"]) for item in chunk)
                    area = max(1, (x2 - x1) * (y2 - y1))
                    merged_confidence = min(
                        1.0,
                        sum(float(item["confidence"]) for item in chunk) / max(1, len(chunk)),
                    )
                    line_word_count = sum(int(item["line_word_count"]) for item in chunk)

                    candidates.append(
                        OCRCandidate(
                            text=merged_text,
                            confidence=merged_confidence,
                            timestamp_sec=0.0,
                            bbox_area_ratio=min(1.0, area / float(width * height)),
                            contrast=contrast,
                            frame_path=image_path,
                            x_center_norm=max(0.0, min(1.0, ((x1 + x2) / 2.0) / float(width))),
                            x_start_norm=max(0.0, min(1.0, x1 / float(width))),
                            x_end_norm=max(0.0, min(1.0, x2 / float(width))),
                            y_center_norm=max(0.0, min(1.0, ((y1 + y2) / 2.0) / float(height))),
                            line_height_ratio=max(0.0, min(1.0, (y2 - y1) / float(height))),
                            block_line_count=block_stats[block_key]["lines"],
                            block_word_count=block_stats[block_key]["words"],
                            line_word_count=line_word_count,
                        )
                    )

        if candidates:
            return self._dedupe_candidates(candidates)

        return self._mock_candidates_if_enabled(image_path)

    @staticmethod
    def _analysis_y1(full_height: int) -> int:
        ratio = max(0.0, min(0.49, settings.ocr_exclude_bottom_ratio))
        top_ratio = max(0.0, min(0.25, settings.ocr_exclude_top_ratio))
        if ratio <= 0.0 and top_ratio <= 0.0:
            return full_height
        return max(1, int(full_height * (1.0 - ratio)))

    @staticmethod
    def _analysis_y0(full_height: int) -> int:
        top_ratio = max(0.0, min(0.25, settings.ocr_exclude_top_ratio))
        return max(0, int(full_height * top_ratio))

    @staticmethod
    def _analysis_x1(full_width: int) -> int:
        right_ratio = max(0.0, min(0.4, settings.ocr_exclude_right_ratio))
        return max(1, int(full_width * (1.0 - right_ratio)))

    @staticmethod
    def _tesseract_configs() -> list[tuple[str, str]]:
        requested_langs = [settings.ocr_languages.strip(), "eng"]
        unique_langs: list[str] = []
        for language in requested_langs:
            if language and language not in unique_langs:
                unique_langs.append(language)

        configs: list[tuple[str, str]] = []
        for language in unique_langs:
            configs.extend(
                [
                    (f"psm6_{language}", f"--oem 3 --psm 6 -l {language}"),
                    (f"psm11_{language}", f"--oem 3 --psm 11 -l {language}"),
                ]
            )
        return configs

    @staticmethod
    def _build_variants(region: Image.Image) -> list[tuple[str, Image.Image, float]]:
        gray = ImageOps.grayscale(region)
        contrast = ImageEnhance.Contrast(gray).enhance(2.2)
        white_text_mask = contrast.point(lambda p: 255 if p > 165 else 0)

        return [
            ("base", region, 1.0),
            ("contrast", contrast, 1.0),
            ("contrast_up2", contrast.resize((contrast.width * 2, contrast.height * 2), Image.Resampling.LANCZOS), 2.0),
            (
                "white_mask",
                white_text_mask.resize(
                    (white_text_mask.width * 2, white_text_mask.height * 2),
                    Image.Resampling.NEAREST,
                ),
                2.0,
            ),
        ]

    @staticmethod
    def _clean_text(text: str) -> str:
        cleaned = re.sub(r"\s+", " ", text).strip()
        cleaned = re.sub(r"[|_`~]{2,}", " ", cleaned).strip()
        return cleaned

    @staticmethod
    def _is_multiline_chunk(chunk: list[dict[str, float | int | str]], image_height: int) -> bool:
        max_gap = max(4, int(image_height * 0.03))
        for idx in range(1, len(chunk)):
            prev = chunk[idx - 1]
            curr = chunk[idx]
            gap = int(curr["y1"]) - int(prev["y2"])
            if gap > max_gap:
                return False
        return True

    @staticmethod
    def _dedupe_candidates(candidates: list[OCRCandidate]) -> list[OCRCandidate]:
        deduped: dict[tuple[str, float, float], OCRCandidate] = {}
        for candidate in candidates:
            normalized = re.sub(r"\s+", " ", candidate.text.lower()).strip()
            if len(normalized) < 4:
                continue
            key = (normalized, round(candidate.x_center_norm, 2), round(candidate.y_center_norm, 2))
            existing = deduped.get(key)
            if existing is None or candidate.confidence > existing.confidence:
                deduped[key] = candidate
        return sorted(deduped.values(), key=lambda item: item.confidence, reverse=True)

    def _mock_candidates_if_enabled(self, image_path: Path) -> list[OCRCandidate]:
        if not settings.mock_external_services:
            return []

        if "no-text" in image_path.name.lower():
            return []

        return [
            OCRCandidate(
                text="STOP SCROLLING: 3 KI-TRICKS",
                confidence=0.92,
                timestamp_sec=0.0,
                bbox_area_ratio=0.22,
                contrast=0.8,
                frame_path=image_path,
            )
        ]
