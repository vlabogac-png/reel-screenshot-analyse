from __future__ import annotations

from pathlib import Path

from app.services.hook_scoring import HookScorer, TextNormalizer
from app.services.types import OCRCandidate


class DummyNormalizer(TextNormalizer):
    def __init__(self) -> None:
        super().__init__()

    def normalize(self, value: str) -> str:
        return value.lower().strip()


def test_hook_scoring_prefers_readable_and_persistent_text() -> None:
    scorer = HookScorer(normalizer=DummyNormalizer())

    candidates = [
        OCRCandidate(
            text="STOP SCROLLING: 3 KI-TRICKS",
            confidence=0.95,
            timestamp_sec=0.0,
            bbox_area_ratio=0.22,
            contrast=0.9,
            frame_path=Path("/tmp/a.jpg"),
            x_center_norm=0.5,
            x_start_norm=0.2,
            x_end_norm=0.8,
            y_center_norm=0.42,
            line_height_ratio=0.03,
        ),
        OCRCandidate(
            text="STOP SCROLLING: 3 KI-TRICKS",
            confidence=0.92,
            timestamp_sec=0.0,
            bbox_area_ratio=0.21,
            contrast=0.9,
            frame_path=Path("/tmp/a.jpg"),
            x_center_norm=0.5,
            x_start_norm=0.2,
            x_end_norm=0.8,
            y_center_norm=0.42,
            line_height_ratio=0.03,
        ),
        OCRCandidate(
            text="Hi",
            confidence=0.96,
            timestamp_sec=0.0,
            bbox_area_ratio=0.03,
            contrast=0.84,
            frame_path=Path("/tmp/b.jpg"),
            x_center_norm=0.5,
            x_start_norm=0.45,
            x_end_norm=0.55,
            y_center_norm=0.48,
            line_height_ratio=0.02,
        ),
    ]

    selection = scorer.choose(candidates)
    assert selection is not None
    assert selection.text == "STOP SCROLLING: 3 KI-TRICKS"
    assert selection.timestamp_sec == 0.0
    assert selection.confidence >= 0.4


def test_hook_scoring_penalizes_ui_meta_text() -> None:
    scorer = HookScorer(normalizer=DummyNormalizer())

    candidates = [
        OCRCandidate(
            text="Audio nicht verfügbar Folgen",
            confidence=0.96,
            timestamp_sec=0.0,
            bbox_area_ratio=0.2,
            contrast=0.85,
            frame_path=Path("/tmp/meta.jpg"),
            x_center_norm=0.7,
            x_start_norm=0.55,
            x_end_norm=0.88,
            y_center_norm=0.1,
            line_height_ratio=0.012,
            block_line_count=1,
            block_word_count=3,
            line_word_count=3,
        ),
        OCRCandidate(
            text="Du schläfst 8 Stunden. Manchmal sogar 9 oder 10.",
            confidence=0.71,
            timestamp_sec=0.0,
            bbox_area_ratio=0.11,
            contrast=0.78,
            frame_path=Path("/tmp/hook.jpg"),
            x_center_norm=0.5,
            x_start_norm=0.18,
            x_end_norm=0.82,
            y_center_norm=0.55,
            line_height_ratio=0.026,
            block_line_count=2,
            block_word_count=14,
            line_word_count=9,
        ),
    ]

    selection = scorer.choose(candidates)
    assert selection is not None
    assert selection.text == "Du schläfst 8 Stunden. Manchmal sogar 9 oder 10."


def test_hook_scoring_penalizes_dense_caption_block() -> None:
    scorer = HookScorer(normalizer=DummyNormalizer())

    candidates = [
        OCRCandidate(
            text="5 gesunde Dinge, die heimlich deinen Körper belasten.",
            confidence=0.86,
            timestamp_sec=0.0,
            bbox_area_ratio=0.18,
            contrast=0.8,
            frame_path=Path("/tmp/caption.jpg"),
            x_center_norm=0.45,
            x_start_norm=0.04,
            x_end_norm=0.98,
            y_center_norm=0.68,
            line_height_ratio=0.012,
            block_line_count=10,
            block_word_count=72,
            line_word_count=9,
        ),
        OCRCandidate(
            text="5 Dinge, die dir beigebracht wurden, „gesund“ zu sein, die dich tatsächlich krank machen",
            confidence=0.72,
            timestamp_sec=0.0,
            bbox_area_ratio=0.09,
            contrast=0.77,
            frame_path=Path("/tmp/hook.jpg"),
            x_center_norm=0.5,
            x_start_norm=0.16,
            x_end_norm=0.84,
            y_center_norm=0.35,
            line_height_ratio=0.03,
            block_line_count=3,
            block_word_count=20,
            line_word_count=16,
        ),
    ]

    selection = scorer.choose(candidates)
    assert selection is not None
    assert "beigebracht wurden" in selection.text


def test_hook_scoring_prefers_overlay_zone_over_top_text() -> None:
    scorer = HookScorer(normalizer=DummyNormalizer())

    candidates = [
        OCRCandidate(
            text="Diese Zeile wirkt stark aber sitzt ganz oben im UI",
            confidence=0.92,
            timestamp_sec=0.0,
            bbox_area_ratio=0.11,
            contrast=0.84,
            frame_path=Path("/tmp/top.jpg"),
            x_center_norm=0.5,
            x_start_norm=0.18,
            x_end_norm=0.82,
            y_center_norm=0.08,
            line_height_ratio=0.026,
            block_line_count=1,
            block_word_count=10,
            line_word_count=10,
        ),
        OCRCandidate(
            text="5 Dinge, die dir beigebracht wurden, gesund zu sein, machen dich krank",
            confidence=0.74,
            timestamp_sec=0.0,
            bbox_area_ratio=0.09,
            contrast=0.79,
            frame_path=Path("/tmp/hook.jpg"),
            x_center_norm=0.5,
            x_start_norm=0.15,
            x_end_norm=0.85,
            y_center_norm=0.58,
            line_height_ratio=0.03,
            block_line_count=3,
            block_word_count=22,
            line_word_count=14,
        ),
    ]

    selection = scorer.choose(candidates)
    assert selection is not None
    assert "beigebracht wurden" in selection.text


def test_hook_scoring_penalizes_truncated_caption_preview() -> None:
    scorer = HookScorer(normalizer=DummyNormalizer())

    candidates = [
        OCRCandidate(
            text="5, „gesunde“ Dinge, die heimlich deinen Körper schwächen ...",
            confidence=0.9,
            timestamp_sec=0.0,
            bbox_area_ratio=0.15,
            contrast=0.83,
            frame_path=Path("/tmp/caption_preview.jpg"),
            x_center_norm=0.5,
            x_start_norm=0.02,
            x_end_norm=0.99,
            y_center_norm=0.62,
            line_height_ratio=0.013,
            block_line_count=2,
            block_word_count=15,
            line_word_count=10,
        ),
        OCRCandidate(
            text="5 Dinge, die dir beigebracht wurden, „gesund“ zu sein, die dich tatsächlich krank machen",
            confidence=0.72,
            timestamp_sec=0.0,
            bbox_area_ratio=0.1,
            contrast=0.78,
            frame_path=Path("/tmp/hook.jpg"),
            x_center_norm=0.5,
            x_start_norm=0.16,
            x_end_norm=0.84,
            y_center_norm=0.56,
            line_height_ratio=0.029,
            block_line_count=3,
            block_word_count=24,
            line_word_count=16,
        ),
    ]

    selection = scorer.choose(candidates)
    assert selection is not None
    assert "beigebracht wurden" in selection.text


def test_hook_scoring_penalizes_gibberish_overlay_text() -> None:
    scorer = HookScorer(normalizer=DummyNormalizer())

    candidates = [
        OCRCandidate(
            text="Dinge, die dir! chi ‘i ran ichen sel =e",
            confidence=0.9,
            timestamp_sec=0.0,
            bbox_area_ratio=0.12,
            contrast=0.8,
            frame_path=Path("/tmp/gibberish.jpg"),
            x_center_norm=0.5,
            x_start_norm=0.15,
            x_end_norm=0.85,
            y_center_norm=0.48,
            line_height_ratio=0.05,
            block_line_count=4,
            block_word_count=18,
            line_word_count=9,
        ),
        OCRCandidate(
            text="5 Dinge, die dir beigebracht wurden",
            confidence=0.78,
            timestamp_sec=0.0,
            bbox_area_ratio=0.1,
            contrast=0.79,
            frame_path=Path("/tmp/clean.jpg"),
            x_center_norm=0.5,
            x_start_norm=0.16,
            x_end_norm=0.84,
            y_center_norm=0.47,
            line_height_ratio=0.032,
            block_line_count=3,
            block_word_count=14,
            line_word_count=6,
        ),
    ]

    selection = scorer.choose(candidates)
    assert selection is not None
    assert "beigebracht wurden" in selection.text
