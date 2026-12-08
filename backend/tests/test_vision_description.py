from __future__ import annotations

from app.services.vision_description import VisionDescriber


def test_parse_hook_output_from_json() -> None:
    payload = '{"hook_text":"5 Dinge, die dich krank machen"}'
    parsed = VisionDescriber._parse_hook_output(payload)
    assert parsed == "5 Dinge, die dich krank machen"


def test_parse_hook_output_none_marker() -> None:
    payload = '{"hook_text":"NONE"}'
    parsed = VisionDescriber._parse_hook_output(payload)
    assert parsed is None


def test_parse_hook_output_from_plain_text_prefix() -> None:
    payload = "hook_text: 5 Dinge, die dir beigebracht wurden"
    parsed = VisionDescriber._parse_hook_output(payload)
    assert parsed == "5 Dinge, die dir beigebracht wurden"


def test_parse_hook_output_from_hook_label() -> None:
    payload = "Hook: 5 Dinge, die dich tatsächlich krank machen"
    parsed = VisionDescriber._parse_hook_output(payload)
    assert parsed == "5 Dinge, die dich tatsächlich krank machen"


def test_parse_hook_output_from_json_code_block() -> None:
    payload = """```json
{"hook_text":"5 Dinge, die dich tatsächlich krank machen"}
```"""
    parsed = VisionDescriber._parse_hook_output(payload)
    assert parsed == "5 Dinge, die dich tatsächlich krank machen"
