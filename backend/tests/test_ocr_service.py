from __future__ import annotations

import sys
from types import SimpleNamespace

from PIL import Image

from app.config import settings
from app.services.ocr import OCRService


def _mock_tesseract_data(*, include_caption: bool) -> dict[str, list[object]]:
    text = ["5 Dinge, die dich krank machen"]
    conf = ["91"]
    block_num = [1]
    par_num = [1]
    line_num = [1]
    left = [100]
    top = [350]
    width = [500]
    height = [60]

    if include_caption:
        text.append("caption preview mit ...")
        conf.append("90")
        block_num.append(2)
        par_num.append(1)
        line_num.append(1)
        left.append(40)
        top.append(860)
        width.append(920)
        height.append(32)

    return {
        "text": text,
        "conf": conf,
        "block_num": block_num,
        "par_num": par_num,
        "line_num": line_num,
        "left": left,
        "top": top,
        "width": width,
        "height": height,
    }


def _install_fake_pytesseract(monkeypatch) -> None:
    def _image_to_data(image, output_type, config=None):
        _ = output_type
        _ = config
        include_caption = image.height >= 900 and image.width <= 1000
        return _mock_tesseract_data(include_caption=include_caption)

    fake = SimpleNamespace(
        image_to_data=_image_to_data,
        Output=SimpleNamespace(DICT=object()),
    )
    monkeypatch.setitem(sys.modules, "pytesseract", fake)


def test_ocr_excludes_bottom_quarter(monkeypatch, tmp_path) -> None:
    _install_fake_pytesseract(monkeypatch)
    monkeypatch.setattr(settings, "ocr_exclude_bottom_ratio", 0.25, raising=False)

    image_path = tmp_path / "sample.png"
    Image.new("RGB", (1000, 1000), (240, 240, 240)).save(image_path)

    candidates = OCRService().extract_from_image(image_path)
    texts = [c.text for c in candidates]

    assert any("krank machen" in t for t in texts)
    assert not any("caption preview" in t for t in texts)


def test_ocr_can_include_bottom_when_disabled(monkeypatch, tmp_path) -> None:
    _install_fake_pytesseract(monkeypatch)
    monkeypatch.setattr(settings, "ocr_exclude_bottom_ratio", 0.0, raising=False)

    image_path = tmp_path / "sample.png"
    Image.new("RGB", (1000, 1000), (240, 240, 240)).save(image_path)

    candidates = OCRService().extract_from_image(image_path)
    texts = [c.text for c in candidates]

    assert any("krank machen" in t for t in texts)
    assert any("caption preview" in t for t in texts)
