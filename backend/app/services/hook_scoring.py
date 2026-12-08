from __future__ import annotations

import re
from collections import defaultdict

from openai import OpenAI

from app.config import settings
from app.services.types import HookSelection, OCRCandidate


class TextNormalizer:
    def __init__(self) -> None:
        self._cache: dict[str, str] = {}
        self._client = OpenAI(api_key=settings.openai_api_key) if settings.openai_api_key else None

    def normalize(self, value: str) -> str:
        if value in self._cache:
            return self._cache[value]

        heuristic = self._heuristic(value)

        if settings.mock_external_services or not settings.enable_llm_normalization or not self._client:
            self._cache[value] = heuristic
            return heuristic

        try:
            response = self._client.responses.create(
                model=settings.openai_text_model,
                input=[
                    {
                        "role": "system",
                        "content": "Normalize OCR text for deduplication. Output plain lowercase text only.",
                    },
                    {"role": "user", "content": f"Text: {value}"},
                ],
                max_output_tokens=64,
            )
            normalized = (response.output_text or "").strip().lower()
            if not normalized:
                normalized = heuristic
        except Exception:
            normalized = heuristic

        self._cache[value] = normalized
        return normalized

    @staticmethod
    def _heuristic(value: str) -> str:
        lowered = value.lower().strip()
        lowered = re.sub(r"\s+", " ", lowered)
        lowered = re.sub(r"[^a-z0-9äöüß\s?!.,:-]", "", lowered)
        return lowered.strip()


class HookScorer:
    # OCR scorer is used only as fallback when the primary OpenAI hook extraction is unavailable/invalid.
    def __init__(self, normalizer: TextNormalizer | None = None) -> None:
        self.normalizer = normalizer or TextNormalizer()

    def choose(self, candidates: list[OCRCandidate]) -> HookSelection | None:
        if not candidates:
            return None

        groups: dict[str, list[OCRCandidate]] = defaultdict(list)
        for candidate in candidates:
            normalized = self.normalizer.normalize(candidate.text)
            if len(normalized) < 4:
                continue
            groups[normalized].append(candidate)

        if not groups:
            return None

        ranked: list[tuple[HookSelection, OCRCandidate]] = []

        for normalized_text, grouped_candidates in groups.items():
            representative = max(grouped_candidates, key=lambda c: len(c.text))

            avg_conf = sum(c.confidence for c in grouped_candidates) / len(grouped_candidates)
            persistence_score = min(1.0, len(grouped_candidates) / 3.0)
            readability_score = sum((c.bbox_area_ratio * 0.7 + c.contrast * 0.3) for c in grouped_candidates) / len(
                grouped_candidates
            )
            line_height_score = max(0.0, min(1.0, representative.line_height_ratio / 0.03))
            center_alignment = 1.0 - min(1.0, abs(representative.x_center_norm - 0.5) / 0.5)
            region_bonus = self._region_bonus(representative.y_center_norm)
            block_penalty = self._dense_block_penalty(
                representative.block_line_count,
                representative.block_word_count,
            )

            text_len = len(representative.text.strip())
            if text_len < 6:
                text_quality = 0.2
            elif text_len < 14:
                text_quality = 0.6
            elif text_len <= 160:
                text_quality = 1.0
            else:
                text_quality = 0.7

            sentence_bonus = self._sentence_bonus(representative.text)
            noise_penalty = self._noise_penalty(normalized_text, representative.text)
            edge_penalty = self._edge_penalty(
                representative.x_start_norm,
                representative.x_end_norm,
                representative.line_word_count,
            )
            top_ui_penalty = self._top_ui_penalty(representative.y_center_norm)
            tiny_text_penalty = self._tiny_text_penalty(
                representative.line_height_ratio,
                representative.line_word_count,
            )
            truncation_penalty = self._truncation_penalty(representative.text)
            gibberish_penalty = self._gibberish_penalty(representative.text)

            score = (
                (avg_conf * 0.24)
                + (readability_score * 0.15)
                + (text_quality * 0.11)
                + (persistence_score * 0.04)
                + (sentence_bonus * 0.09)
                + (line_height_score * 0.16)
                + (center_alignment * 0.11)
                + (region_bonus * 0.16)
                - noise_penalty
                - block_penalty
                - edge_penalty
                - top_ui_penalty
                - tiny_text_penalty
                - truncation_penalty
                - gibberish_penalty
            )
            confidence = max(0.0, min(1.0, score))

            selection = HookSelection(
                text=representative.text,
                timestamp_sec=0.0,
                confidence=confidence,
                frame_path=representative.frame_path,
                score=score,
            )
            ranked.append((selection, representative))

        if not ranked:
            return None

        ranked.sort(key=lambda item: item[0].score, reverse=True)
        best_selection, best_candidate = ranked[0]

        preferred = [
            item
            for item in ranked
            if 0.20 <= item[1].y_center_norm <= 0.88 and 0.12 <= item[1].x_center_norm <= 0.9
        ]
        if preferred:
            preferred_best, preferred_candidate = preferred[0]
            best_is_top_ui = best_candidate.y_center_norm < 0.2 or best_candidate.y_center_norm > 0.92
            near_tie = preferred_best.score >= (best_selection.score - 0.08)
            if best_is_top_ui or near_tie:
                best_selection = preferred_best

        if best_selection.score < 0.32:
            return None
        return best_selection

    @staticmethod
    def _region_bonus(y_center_norm: float) -> float:
        # Hooks are usually in upper/middle/lower third of the visual, not in top UI/meta area.
        if 0.2 <= y_center_norm <= 0.88:
            return 1.0
        if 0.14 <= y_center_norm < 0.2:
            return 0.35
        if 0.88 < y_center_norm <= 0.94:
            return 0.45
        return 0.05

    @staticmethod
    def _dense_block_penalty(block_line_count: int, block_word_count: int) -> float:
        penalty = 0.0
        if block_line_count >= 5:
            penalty += 0.18
        if block_line_count >= 8:
            penalty += 0.15
        if block_word_count >= 28:
            penalty += 0.15
        if block_word_count >= 50:
            penalty += 0.18
        return min(0.6, penalty)

    @staticmethod
    def _sentence_bonus(text: str) -> float:
        cleaned = text.strip()
        if not cleaned:
            return 0.0

        words = [w for w in re.split(r"\s+", cleaned) if w]
        if any(ch in cleaned for ch in ".!?") and len(words) >= 6:
            return 1.0
        if len(words) >= 10:
            return 0.8
        if len(words) >= 6:
            return 0.5
        return 0.0

    @staticmethod
    def _noise_penalty(normalized_text: str, original_text: str) -> float:
        penalty = 0.0
        lowered = normalized_text.lower()
        words = [w for w in lowered.split(" ") if w]

        noisy_terms = {
            "audio nicht verfugbar",
            "audio nicht verfügbar",
            "folgen",
            "ergebnis",
            "antwort",
            "caption",
            "caption raw",
            "media type",
            "strategy",
            "likes",
            "kommentare",
            "account",
            "datum",
            "datei",
            "format",
            "dimensionen",
            "hook",
            "confidence",
            "beschreibung",
            "shortcode",
        }

        if any(term in lowered for term in noisy_terms):
            penalty += 0.42

        if len(words) <= 3:
            penalty += 0.15

        if ":" in original_text and len(words) <= 4:
            penalty += 0.18

        if re.search(r"\b\d+\s*x\s*\d+\b", lowered):
            penalty += 0.35

        if re.search(r"\baudio\s+nicht\s+verf\w*bar\b", lowered):
            penalty += 0.4

        if re.fullmatch(r"\d{1,2}:\d{2}", original_text.strip()):
            penalty += 0.28

        if re.fullmatch(r"[-–—_ ]+", original_text.strip()):
            penalty += 0.4

        return min(0.8, penalty)

    @staticmethod
    def _edge_penalty(x_start_norm: float, x_end_norm: float, line_word_count: int) -> float:
        penalty = 0.0
        if x_start_norm <= 0.04:
            penalty += 0.2
        elif x_start_norm <= 0.08:
            penalty += 0.12

        if x_end_norm >= 0.98 and line_word_count >= 7:
            penalty += 0.16
        elif x_end_norm >= 0.95 and line_word_count >= 10:
            penalty += 0.08

        return min(0.35, penalty)

    @staticmethod
    def _top_ui_penalty(y_center_norm: float) -> float:
        if y_center_norm < 0.1:
            return 0.46
        if y_center_norm < 0.16:
            return 0.32
        if y_center_norm < 0.2:
            return 0.2
        if y_center_norm > 0.96:
            return 0.22
        return 0.0

    @staticmethod
    def _tiny_text_penalty(line_height_ratio: float, line_word_count: int) -> float:
        if line_height_ratio < 0.012 and line_word_count >= 7:
            return 0.22
        if line_height_ratio < 0.016 and line_word_count >= 9:
            return 0.16
        if line_height_ratio < 0.02 and line_word_count >= 12:
            return 0.12
        return 0.0

    @staticmethod
    def _truncation_penalty(text: str) -> float:
        cleaned = text.strip()
        if "..." in cleaned or "…" in cleaned:
            return 0.25
        if cleaned.endswith("-"):
            return 0.12
        return 0.0

    @staticmethod
    def _gibberish_penalty(text: str) -> float:
        cleaned = text.strip()
        if not cleaned:
            return 0.4

        penalty = 0.0
        symbols = sum(1 for ch in cleaned if not (ch.isalnum() or ch.isspace() or ch in ".,!?-–—“”\"'"))
        symbol_ratio = symbols / max(1, len(cleaned))
        if symbol_ratio > 0.06:
            penalty += min(0.35, (symbol_ratio - 0.06) * 2.5)

        tokens = [token for token in re.split(r"\s+", cleaned) if token]
        if tokens:
            single_char_ratio = sum(1 for token in tokens if len(token) <= 1) / len(tokens)
            if single_char_ratio > 0.2:
                penalty += 0.2

            no_vowel_tokens = 0
            for token in tokens:
                letters_only = re.sub(r"[^a-zA-ZäöüÄÖÜß]", "", token)
                if len(letters_only) >= 3 and not re.search(r"[aeiouyäöüAEIOUYÄÖÜ]", letters_only):
                    no_vowel_tokens += 1
            if (no_vowel_tokens / len(tokens)) > 0.34:
                penalty += 0.18

        if re.search(r"[|=@#/\\]", cleaned):
            penalty += 0.15

        return min(0.6, penalty)
