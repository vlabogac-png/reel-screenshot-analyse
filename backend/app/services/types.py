from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class FrameSample:
    timestamp_sec: float
    path: Path


@dataclass
class OCRCandidate:
    text: str
    confidence: float
    timestamp_sec: float
    bbox_area_ratio: float
    contrast: float
    frame_path: Path
    x_center_norm: float = 0.5
    x_start_norm: float = 0.25
    x_end_norm: float = 0.75
    y_center_norm: float = 0.5
    line_height_ratio: float = 0.02
    block_line_count: int = 1
    block_word_count: int = 1
    line_word_count: int = 1


@dataclass
class HookSelection:
    text: str
    timestamp_sec: float
    confidence: float
    frame_path: Path | None
    score: float
