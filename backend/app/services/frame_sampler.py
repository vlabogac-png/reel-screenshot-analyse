from __future__ import annotations

import subprocess
from pathlib import Path

from app.config import settings
from app.services.errors import PipelineError
from app.services.types import FrameSample


class FrameSampler:
    def sample(self, video_path: Path, output_dir: Path) -> list[FrameSample]:
        output_dir.mkdir(parents=True, exist_ok=True)

        frames: list[FrameSample] = []
        timestamp = settings.frame_sample_start
        index = 0

        while timestamp <= settings.frame_sample_end + 1e-6:
            frame_path = output_dir / f"frame_{index:03d}.jpg"
            command = [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                f"{timestamp:.2f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(frame_path),
            ]
            try:
                subprocess.run(command, check=True, capture_output=True, text=True)
            except FileNotFoundError as exc:
                raise PipelineError("FAILED_MISSING_FFMPEG", "ffmpeg ist nicht installiert") from exc
            except subprocess.CalledProcessError as exc:
                raise PipelineError("FAILED_FRAME_EXTRACTION", f"Frame-Extraktion fehlgeschlagen: {exc.stderr}") from exc

            if frame_path.exists() and frame_path.stat().st_size > 0:
                frames.append(FrameSample(timestamp_sec=round(timestamp, 2), path=frame_path))

            index += 1
            timestamp += settings.frame_sample_step

        if not frames:
            raise PipelineError("FAILED_FRAME_EXTRACTION", "Es konnten keine Frames extrahiert werden")

        return frames

    def select_keyframes(self, frames: list[FrameSample], max_frames: int = 6) -> list[FrameSample]:
        if len(frames) <= max_frames:
            return frames

        step = (len(frames) - 1) / float(max_frames - 1)
        result: list[FrameSample] = []
        for i in range(max_frames):
            index = round(i * step)
            result.append(frames[index])
        return result
