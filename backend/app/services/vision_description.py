from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path
from typing import Any

from openai import OpenAI
from PIL import Image, ImageEnhance

from app.config import settings


class VisionDescriber:
    def __init__(self) -> None:
        self._client = OpenAI(api_key=settings.openai_api_key) if settings.openai_api_key else None

    def describe_image(self, image_path: Path, language: str = "de", criteria_text: str | None = None) -> str:
        if settings.mock_external_services or self._client is None:
            if language == "en":
                return "The image shows a short-form social post layout with a bold headline hook and creator-style composition."
            return "Das Bild zeigt ein Short-Form-Post-Layout mit einer klaren Headline-Hook und typischer Creator-Komposition."

        if criteria_text and criteria_text.strip():
            prompt = (
                f"{criteria_text.strip()}\n\n"
                f"Antwortsprache: {language}.\n"
                "Liefere nur die angefragten Punkte im geforderten Format."
            )
        else:
            prompt = (
                "Describe this image in 1-2 concise sentences. "
                "Focus on visible context, style, and what is happening. "
                f"Answer in language: {language}."
            )

        try:
            output = self._generate_vision_text(
                model=settings.openai_vision_model,
                prompt=prompt,
                image_data_urls=[self._to_jpeg_data_url(image_path)],
                max_tokens=180,
            )
            if output:
                return output
            if language == "de":
                return "Keine zuverlässige Beschreibung verfügbar."
            return "No reliable description available."
        except Exception:
            if language == "de":
                return "Beschreibung konnte nicht zuverlässig erzeugt werden."
            return "Description could not be reliably generated."

    def extract_hook_text(self, image_path: Path, language: str = "de") -> str | None:
        if settings.mock_external_services or self._client is None:
            return None

        language_hint = "German" if language == "de" else "English"
        prompt = (
            "Extract only the main visual hook/headline text that is written AS OVERLAY text on top of the video frame.\n"
            "You will receive multiple images: the full screenshot and a few crops focusing on the video content area.\n"
            "\n"
            "Rules:\n"
            "- Return the hook text exactly as visible (copy it; do NOT paraphrase, translate, or shorten).\n"
            "- Ignore any caption blocks, form fields, UI labels, metadata (likes/comments/account/date), status bar text, "
            "and right-side icon labels/counters.\n"
            "- If multiple overlay texts exist, return the most prominent headline/hook.\n"
            f"- The text language is likely {language_hint}.\n"
            "- If no overlay hook text is visible, return NONE.\n"
            "\n"
            "Return JSON only with key `hook_text`.\n"
            'Response format: {"hook_text":"..."}'
        )

        image_data_urls = self._to_hook_data_urls(image_path)

        for model_name in self._hook_models():
            try:
                output = self._generate_vision_text(
                    model=model_name,
                    prompt=prompt,
                    image_data_urls=image_data_urls,
                    max_tokens=140,
                )
                if not output:
                    continue

                parsed = self._parse_hook_output(output)
                if parsed:
                    return parsed
            except Exception:
                continue

        return None

    @staticmethod
    def _parse_hook_output(output_text: str) -> str | None:
        text = output_text.strip().strip("`")
        if text.lower().startswith("json"):
            text = text[4:].strip()
        json_payload = VisionDescriber._extract_json_object(text)

        candidate: str | None = None
        if json_payload is not None:
            try:
                parsed = json.loads(json_payload)
                value = parsed.get("hook_text")
                if isinstance(value, str):
                    candidate = value
            except Exception:
                candidate = None

        if candidate is None:
            candidate = text
            if candidate.lower().startswith("hook_text"):
                _, _, tail = candidate.partition(":")
                candidate = tail

        cleaned = VisionDescriber._strip_leading_label(candidate)
        cleaned = cleaned.strip().strip('"').strip("'")
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned or cleaned.upper() == "NONE":
            return None
        return cleaned if len(cleaned) >= 4 else None

    @staticmethod
    def _extract_json_object(text: str) -> str | None:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return None
        return text[start : end + 1]

    @staticmethod
    def _strip_leading_label(value: str) -> str:
        cleaned = value.strip()
        cleaned = re.sub(r"^(hook_text)\s*[:\-]\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"^(visuelle\s+)?hook\s*[:\-]\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"^headline\s*[:\-]\s*", "", cleaned, flags=re.IGNORECASE)
        return cleaned.strip()

    @staticmethod
    def _hook_models() -> list[str]:
        models: list[str] = []
        for model in (settings.openai_hook_model, settings.openai_vision_model):
            if model and model not in models:
                models.append(model)
        return models

    def _to_hook_data_urls(self, image_path: Path) -> list[str]:
        image = Image.open(image_path)
        if image.mode not in {"RGB", "L"}:
            image = image.convert("RGB")
        elif image.mode == "L":
            image = image.convert("RGB")

        width, height = image.size
        right_ratio = max(0.05, min(0.4, settings.ocr_exclude_right_ratio))
        top_ratio = max(0.0, min(0.25, settings.ocr_exclude_top_ratio))
        bottom_ratio = max(0.05, min(0.49, settings.ocr_exclude_bottom_ratio))

        left = int(width * 0.02)
        right = int(width * (1.0 - right_ratio))
        top = int(height * top_ratio)
        bottom = int(height * (1.0 - bottom_ratio))

        if right <= left + 20 or bottom <= top + 20:
            focus = image
        else:
            focus = image.crop((left, top, right, bottom))

        # Extra crop biased towards the lower part of the video where hooks often appear.
        lower_top = int(height * 0.36)
        lower_bottom = int(height * 0.93)
        if lower_bottom <= lower_top + 20:
            lower = focus
        else:
            lower = image.crop((left, lower_top, right, lower_bottom))

        prepared_focus = self._prepare_hook_crop(focus)
        prepared_lower = self._prepare_hook_crop(lower)

        urls: list[str] = [self._image_to_png_data_url(image)]
        urls.append(self._image_to_png_data_url(prepared_focus))
        urls.append(self._image_to_png_data_url(prepared_lower))

        # Dedupe identical encodings (can happen for tiny images / invalid crops).
        deduped: list[str] = []
        seen: set[str] = set()
        for url in urls:
            if url in seen:
                continue
            seen.add(url)
            deduped.append(url)
        return deduped

    @staticmethod
    def _prepare_hook_crop(image: Image.Image) -> Image.Image:
        # Hook text overlays are often small; mild enhancement helps Vision read it.
        if image.mode not in {"RGB", "L"}:
            image = image.convert("RGB")
        elif image.mode == "L":
            image = image.convert("RGB")

        image = ImageEnhance.Contrast(image).enhance(1.2)
        image = ImageEnhance.Sharpness(image).enhance(1.15)
        return image

    @staticmethod
    def _image_to_png_data_url(image: Image.Image) -> str:
        if image.mode not in {"RGB", "L"}:
            image = image.convert("RGB")
        elif image.mode == "L":
            image = image.convert("RGB")

        buffer = io.BytesIO()
        image.save(buffer, format="PNG", compress_level=6)
        encoded = base64.b64encode(buffer.getvalue()).decode("utf-8")
        return f"data:image/png;base64,{encoded}"

    @staticmethod
    def _image_to_jpeg_data_url(image: Image.Image) -> str:
        if image.mode not in {"RGB", "L"}:
            image = image.convert("RGB")
        elif image.mode == "L":
            image = image.convert("RGB")

        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=90)
        encoded = base64.b64encode(buffer.getvalue()).decode("utf-8")
        return f"data:image/jpeg;base64,{encoded}"

    def _to_jpeg_data_url(self, image_path: Path) -> str:
        image = Image.open(image_path)
        return self._image_to_jpeg_data_url(image)

    def _generate_vision_text(
        self,
        model: str,
        prompt: str,
        image_data_urls: list[str],
        max_tokens: int,
    ) -> str:
        if self._client is None:
            return ""

        # Prefer the Responses API when available, but keep compatibility with older OpenAI SDKs.
        if hasattr(self._client, "responses"):
            content: list[dict[str, Any]] = [{"type": "input_text", "text": prompt}]
            content.extend({"type": "input_image", "image_url": url} for url in image_data_urls)
            response = self._client.responses.create(
                model=model,
                input=[{"role": "user", "content": content}],
                max_output_tokens=max_tokens,
            )
            return (getattr(response, "output_text", "") or "").strip()

        chat_content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        chat_content.extend({"type": "image_url", "image_url": {"url": url}} for url in image_data_urls)
        response = self._client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": chat_content}],
            max_tokens=max_tokens,
        )
        if not response.choices:
            return ""

        message_content = response.choices[0].message.content
        if isinstance(message_content, str):
            return message_content.strip()
        if isinstance(message_content, list):
            text_parts: list[str] = []
            for item in message_content:
                if isinstance(item, dict) and item.get("type") == "text":
                    value = item.get("text")
                    if isinstance(value, str) and value.strip():
                        text_parts.append(value.strip())
            return " ".join(text_parts).strip()
        return ""
