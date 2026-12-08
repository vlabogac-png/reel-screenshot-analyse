from __future__ import annotations

from pathlib import Path

import httpx

from app.services.errors import PipelineError, TransientPipelineError


class VideoDownloader:
    def download(self, source_url: str, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)

        try:
            with httpx.Client(timeout=60.0, follow_redirects=True) as client:
                with client.stream("GET", source_url) as response:
                    if response.status_code in {429, 500, 502, 503, 504}:
                        raise TransientPipelineError("FAILED_VIDEO_DOWNLOAD_RETRY", "Videoquelle ist temporär nicht verfügbar")
                    if response.status_code >= 400:
                        raise PipelineError(
                            "FAILED_VIDEO_DOWNLOAD",
                            f"Video Download fehlgeschlagen mit Status {response.status_code}",
                        )

                    with destination.open("wb") as file:
                        for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                            if chunk:
                                file.write(chunk)

            if destination.stat().st_size == 0:
                raise PipelineError("FAILED_VIDEO_DOWNLOAD", "Leere Videodatei heruntergeladen")

            return destination
        except httpx.TimeoutException as exc:
            raise TransientPipelineError("FAILED_VIDEO_TIMEOUT", "Timeout beim Video-Download") from exc
        except httpx.HTTPError as exc:
            raise TransientPipelineError("FAILED_VIDEO_NETWORK", "Netzwerkfehler beim Video-Download") from exc
