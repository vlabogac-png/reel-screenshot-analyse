from __future__ import annotations

import httpx

from app.config import settings
from app.services.errors import PipelineError, TransientPipelineError


class MetaClient:
    def resolve_video_url(self, instagram_url: str, user_access_token: str | None) -> str:
        if not user_access_token:
            raise PipelineError("FAILED_UNAUTHORIZED_SOURCE", "Meta access token fehlt")

        app_token = settings.meta_app_access_token or user_access_token

        try:
            with httpx.Client(timeout=30.0) as client:
                oembed_resp = client.get(
                    f"{settings.meta_graph_api_base}/instagram_oembed",
                    params={"url": instagram_url, "access_token": app_token},
                )

                if oembed_resp.status_code in {429, 500, 502, 503, 504}:
                    raise TransientPipelineError("FAILED_META_RATE_LIMIT", "Meta API temporär nicht verfügbar")
                if oembed_resp.status_code in {401, 403}:
                    raise PipelineError("FAILED_UNAUTHORIZED_SOURCE", "Instagram URL nicht autorisiert")
                if oembed_resp.status_code >= 400:
                    raise PipelineError("FAILED_SOURCE_UNRESOLVED", f"Meta oEmbed Fehler {oembed_resp.status_code}")

                payload = oembed_resp.json()
                if "video_url" in payload:
                    return payload["video_url"]

                media_id = payload.get("media_id")
                if not media_id:
                    raise PipelineError("FAILED_SOURCE_UNRESOLVED", "Keine media_id aus Meta oEmbed erhalten")

                media_resp = client.get(
                    f"{settings.meta_graph_api_base}/{media_id}",
                    params={"fields": "media_type,media_url,video_url", "access_token": user_access_token},
                )
                if media_resp.status_code in {429, 500, 502, 503, 504}:
                    raise TransientPipelineError("FAILED_META_RATE_LIMIT", "Meta Media Endpoint temporär nicht verfügbar")
                if media_resp.status_code in {401, 403}:
                    raise PipelineError("FAILED_UNAUTHORIZED_SOURCE", "Media-Zugriff nicht erlaubt")
                if media_resp.status_code >= 400:
                    raise PipelineError("FAILED_SOURCE_UNRESOLVED", f"Meta Media Fehler {media_resp.status_code}")

                media_payload = media_resp.json()
                media_type = media_payload.get("media_type", "")
                if media_type not in {"VIDEO", "REELS"}:
                    raise PipelineError("FAILED_UNSUPPORTED_MEDIA", "URL zeigt nicht auf ein Video")

                video_url = media_payload.get("video_url") or media_payload.get("media_url")
                if not video_url:
                    raise PipelineError("FAILED_SOURCE_UNRESOLVED", "Kein video_url Feld verfügbar")

                return video_url
        except httpx.TimeoutException as exc:
            raise TransientPipelineError("FAILED_META_TIMEOUT", "Timeout beim Meta API Zugriff") from exc
        except httpx.HTTPError as exc:
            raise TransientPipelineError("FAILED_META_NETWORK", "Netzwerkfehler beim Meta API Zugriff") from exc
