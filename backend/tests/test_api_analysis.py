from __future__ import annotations

import io

import pytest
from PIL import Image, ImageDraw

from app.config import settings
from app.services.pipeline import DEFAULT_VISUAL_CRITERIA_PROMPT


def _make_image_bytes(fmt: str = "JPEG", text: str | None = "STOP SCROLLING") -> bytes:
    image = Image.new("RGB", (1080, 1920), color=(245, 245, 245))
    if text:
        drawer = ImageDraw.Draw(image)
        drawer.text((80, 220), text, fill=(0, 0, 0))
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def _post_analysis(client, *, filename: str, content_type: str, payload: bytes, criteria_text: str | None = None):
    data = {
        "language": "de",
        "output_mode": "hook_and_description",
    }
    if criteria_text:
        data["criteria_text"] = criteria_text

    return client.post(
        "/api/v1/analyses",
        data=data,
        files={"image_file": (filename, payload, content_type)},
        headers={"x-user-id": "tester-1"},
    )


def test_analysis_flow_done_with_jpg(client):
    create_response = _post_analysis(
        client,
        filename="hook.jpg",
        content_type="image/jpeg",
        payload=_make_image_bytes("JPEG", text="STOP SCROLLING: 3 KI-TRICKS"),
        criteria_text="Focus on CTA and visual hierarchy",
    )
    assert create_response.status_code == 202

    analysis_id = create_response.json()["analysis_id"]

    status_response = client.get(f"/api/v1/analyses/{analysis_id}", headers={"x-user-id": "tester-1"})
    assert status_response.status_code == 200
    assert status_response.json()["status"] == "done"

    result_response = client.get(f"/api/v1/analyses/{analysis_id}/result", headers={"x-user-id": "tester-1"})
    assert result_response.status_code == 200
    result = result_response.json()

    assert result["source"]["filename"] == "hook.jpg"
    assert result["source"]["mime_type"] in {"image/jpeg", "image/heic", "image/heif", "image/png"}
    assert result["source"]["image_url"] is not None
    assert result["hook"]["frame_url"] == result["source"]["image_url"]
    assert result["hook"]["source"] in {"openai_vision", "ocr_fallback", "none"}
    assert result["description"]["short"]
    assert result["description"]["criteria_text_used"] == "Focus on CTA and visual hierarchy"


def test_analysis_flow_done_with_png(client):
    create_response = _post_analysis(
        client,
        filename="hook.png",
        content_type="image/png",
        payload=_make_image_bytes("PNG", text="FIRST LINE HOOK"),
    )
    assert create_response.status_code == 202

    analysis_id = create_response.json()["analysis_id"]
    result_response = client.get(f"/api/v1/analyses/{analysis_id}/result", headers={"x-user-id": "tester-1"})
    assert result_response.status_code == 200
    result = result_response.json()
    assert result["description"]["criteria_text_used"] == DEFAULT_VISUAL_CRITERIA_PROMPT


def test_analysis_flow_no_text_result(client):
    create_response = _post_analysis(
        client,
        filename="no-text.jpg",
        content_type="image/jpeg",
        payload=_make_image_bytes("JPEG", text=None),
    )

    analysis_id = create_response.json()["analysis_id"]
    result_response = client.get(f"/api/v1/analyses/{analysis_id}/result", headers={"x-user-id": "tester-1"})
    assert result_response.status_code == 200

    result = result_response.json()
    assert result["hook"]["text"] is None
    assert result["hook"]["source"] == "none"
    assert result["description"]["short"]


def test_reject_unsupported_type(client):
    response = _post_analysis(
        client,
        filename="document.pdf",
        content_type="application/pdf",
        payload=b"%PDF-1.4",
    )
    assert response.status_code == 415


def test_reject_too_large_file(client):
    payload = b"0" * (settings.max_upload_bytes + 1)
    response = _post_analysis(
        client,
        filename="big.jpg",
        content_type="image/jpeg",
        payload=payload,
    )
    assert response.status_code == 413


def test_retry_after_done(client):
    create_response = _post_analysis(
        client,
        filename="hook.jpg",
        content_type="image/jpeg",
        payload=_make_image_bytes("JPEG", text="HOOK"),
    )
    analysis_id = create_response.json()["analysis_id"]

    retry_response = client.post(f"/api/v1/analyses/{analysis_id}/retry", headers={"x-user-id": "tester-1"})
    assert retry_response.status_code == 200
    assert retry_response.json()["status"] == "queued"


def test_meta_integration_endpoint_is_gone(client):
    meta_response = client.post("/api/v1/integrations/meta/connect")
    assert meta_response.status_code == 410


def test_google_sheets_integration_endpoint_is_gone(client):
    sheets_response = client.post("/api/v1/integrations/google-sheets/connect")
    assert sheets_response.status_code == 410


def test_analysis_flow_done_with_heic(client):
    pillow_heif = pytest.importorskip("pillow_heif")
    pillow_heif.register_heif_opener()

    try:
        payload = _make_image_bytes("HEIF", text="HEIC HOOK")
    except Exception:
        pytest.skip("HEIC encoder not available in this environment")

    create_response = _post_analysis(
        client,
        filename="hook.heic",
        content_type="image/heic",
        payload=payload,
    )
    assert create_response.status_code == 202

    analysis_id = create_response.json()["analysis_id"]
    result_response = client.get(f"/api/v1/analyses/{analysis_id}/result", headers={"x-user-id": "tester-1"})
    assert result_response.status_code == 200
