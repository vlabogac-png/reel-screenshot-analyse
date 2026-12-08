from __future__ import annotations

import io

from PIL import Image, ImageDraw

from app.services.hook_scoring import HookScorer
from app.services.ocr import OCRService
from app.services.types import HookSelection, OCRCandidate
from app.services.vision_description import VisionDescriber


def _make_image_bytes(text: str = "TEST HOOK") -> bytes:
    image = Image.new("RGB", (1080, 1920), color=(245, 245, 245))
    drawer = ImageDraw.Draw(image)
    drawer.text((80, 220), text, fill=(0, 0, 0))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


def _post_analysis(client, payload: bytes):
    return client.post(
        "/api/v1/analyses",
        data={"language": "de", "output_mode": "hook_and_description"},
        files={"image_file": ("hook.jpg", payload, "image/jpeg")},
        headers={"x-user-id": "tester-1"},
    )


def _get_result(client, analysis_id: str):
    return client.get(f"/api/v1/analyses/{analysis_id}/result", headers={"x-user-id": "tester-1"})


def test_prefers_openai_hook_and_skips_ocr(monkeypatch, client):
    def fake_extract_hook(self, image_path, language="de"):
        _ = image_path
        _ = language
        return "Das ist eine valide visuelle Überschrift"

    def fake_describe(self, image_path, language="de", criteria_text=None):
        _ = image_path
        _ = language
        _ = criteria_text
        return "Beschreibung"

    def ocr_should_not_run(self, image_path):
        _ = image_path
        raise AssertionError("OCR should not run when OpenAI hook is valid")

    monkeypatch.setattr(VisionDescriber, "extract_hook_text", fake_extract_hook)
    monkeypatch.setattr(VisionDescriber, "describe_image", fake_describe)
    monkeypatch.setattr(OCRService, "extract_from_image", ocr_should_not_run)

    create_response = _post_analysis(client, _make_image_bytes())
    assert create_response.status_code == 202
    analysis_id = create_response.json()["analysis_id"]

    result_response = _get_result(client, analysis_id)
    assert result_response.status_code == 200
    result = result_response.json()
    assert result["hook"]["text"] == "Das ist eine valide visuelle Überschrift"
    assert result["hook"]["source"] == "openai_vision"


def test_falls_back_to_ocr_when_openai_hook_is_invalid(monkeypatch, client):
    def fake_extract_hook(self, image_path, language="de"):
        _ = image_path
        _ = language
        return "Audio nicht verfügbar Folgen"

    def fake_describe(self, image_path, language="de", criteria_text=None):
        _ = image_path
        _ = language
        _ = criteria_text
        return "Beschreibung"

    def fake_ocr(self, image_path):
        _ = image_path
        return [
            OCRCandidate(
                text="Fallback Hook aus OCR",
                confidence=0.8,
                timestamp_sec=0.0,
                bbox_area_ratio=0.12,
                contrast=0.8,
                frame_path=image_path,
                x_center_norm=0.5,
                x_start_norm=0.2,
                x_end_norm=0.8,
                y_center_norm=0.45,
                line_height_ratio=0.03,
                block_line_count=2,
                block_word_count=8,
                line_word_count=4,
            )
        ]

    def fake_choose(self, candidates):
        _ = self
        if not candidates:
            return None
        candidate = candidates[0]
        return HookSelection(
            text=candidate.text,
            timestamp_sec=0.0,
            confidence=0.79,
            frame_path=candidate.frame_path,
            score=0.79,
        )

    monkeypatch.setattr(VisionDescriber, "extract_hook_text", fake_extract_hook)
    monkeypatch.setattr(VisionDescriber, "describe_image", fake_describe)
    monkeypatch.setattr(OCRService, "extract_from_image", fake_ocr)
    monkeypatch.setattr(HookScorer, "choose", fake_choose)

    create_response = _post_analysis(client, _make_image_bytes())
    assert create_response.status_code == 202
    analysis_id = create_response.json()["analysis_id"]

    result_response = _get_result(client, analysis_id)
    assert result_response.status_code == 200
    result = result_response.json()
    assert result["hook"]["text"] == "Fallback Hook aus OCR"
    assert result["hook"]["source"] == "ocr_fallback"


def test_sets_hook_source_none_when_both_extractors_fail(monkeypatch, client):
    def fake_extract_hook(self, image_path, language="de"):
        _ = image_path
        _ = language
        return None

    def fake_describe(self, image_path, language="de", criteria_text=None):
        _ = image_path
        _ = language
        _ = criteria_text
        return "Beschreibung"

    def fake_ocr(self, image_path):
        _ = image_path
        return []

    def fake_choose(self, candidates):
        _ = self
        _ = candidates
        return None

    monkeypatch.setattr(VisionDescriber, "extract_hook_text", fake_extract_hook)
    monkeypatch.setattr(VisionDescriber, "describe_image", fake_describe)
    monkeypatch.setattr(OCRService, "extract_from_image", fake_ocr)
    monkeypatch.setattr(HookScorer, "choose", fake_choose)

    create_response = _post_analysis(client, _make_image_bytes("no hook"))
    assert create_response.status_code == 202
    analysis_id = create_response.json()["analysis_id"]

    result_response = _get_result(client, analysis_id)
    assert result_response.status_code == 200
    result = result_response.json()
    assert result["hook"]["text"] is None
    assert result["hook"]["source"] == "none"
