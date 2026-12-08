"""Google Gemini native REST API adapters for VLM extraction/judging and image generation."""

from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import Any, Optional, Sequence

import httpx

from stylepack.providers.base import (
    BaseImageGenProvider,
    BaseVLMProvider,
    build_extraction_rubric,
    build_refine_rubric,
    encode_image_base64,
    extract_json_object,
    validate_or_repair_semantic_draft,
)
from stylepack.schema.ir import CVTelemetry, PillarKey, SemanticDraft, StyleIR, resolve_selected_pillars

DEFAULT_GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


def _normalize_gemini_model(model: str) -> str:
    cleaned = model.strip()
    if cleaned.startswith("models/"):
        cleaned = cleaned[len("models/") :]
    return cleaned


def _raise_for_gemini_error(resp: httpx.Response, model: str) -> None:
    if not resp.is_error:
        return
    detail = ""
    try:
        err = resp.json().get("error", {})
        if isinstance(err, dict) and err.get("message"):
            detail = str(err["message"])
    except Exception:
        detail = resp.text[:300]
    hint = (
        "（请在「模型配置」点击「拉取可用模型」查看当前 API Key 实际可用的模型 ID）"
        if resp.status_code == 404
        else ""
    )
    raise RuntimeError(
        f"Gemini API HTTP {resp.status_code} (model={model}): {detail or resp.reason_phrase}{hint}"
    )


def list_gemini_models(
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    timeout: float = 20.0,
) -> list[str]:
    """Fetch available Gemini model IDs for the configured API key."""
    key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise ValueError("请先填写 Gemini API Key（或设置 GEMINI_API_KEY 环境变量）。")
    base = (base_url or os.environ.get("GEMINI_BASE_URL") or DEFAULT_GEMINI_BASE).rstrip("/")
    url = f"{base}/models"
    headers = {"x-goog-api-key": key}
    models: list[str] = []
    with httpx.Client(timeout=timeout) as client:
        resp = client.get(url, params={"pageSize": 200}, headers=headers)
        _raise_for_gemini_error(resp, "list_models")
        data = resp.json()
    for item in data.get("models") or []:
        raw_name = str(item.get("name", ""))
        if raw_name:
            models.append(_normalize_gemini_model(raw_name))
    return sorted(dict.fromkeys(models))


class GeminiVLMProvider(BaseVLMProvider):
    provider_name = "gemini"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "gemini-2.5-flash",
        base_url: Optional[str] = None,
        timeout: float = 90.0,
    ) -> None:
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not self.api_key:
            raise ValueError("Gemini API key is required (set GEMINI_API_KEY or GOOGLE_API_KEY).")
        self.model_name = _normalize_gemini_model(model)
        self.base_url = (base_url or os.environ.get("GEMINI_BASE_URL") or DEFAULT_GEMINI_BASE).rstrip("/")
        self.timeout = timeout

    def _generate_json(
        self,
        prompt: str,
        image_paths: Sequence[str | Path] = (),
        grayscale: bool = False,
    ) -> dict[str, Any]:
        parts: list[dict[str, Any]] = []
        for p in image_paths:
            b64, mime = encode_image_base64(p, grayscale=grayscale)
            parts.append({"inlineData": {"mimeType": mime, "data": b64}})
        parts.append({"text": prompt})

        url = f"{self.base_url}/models/{self.model_name}:generateContent"
        payload = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(url, json=payload, headers=headers)
            _raise_for_gemini_error(resp, self.model_name)
            data = resp.json()

        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError(f"Gemini returned no candidates: {data}")
        resp_parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(str(part.get("text", "")) for part in resp_parts)
        return extract_json_object(text)

    def extract_semantic_draft(
        self,
        image_paths: Sequence[str | Path],
        cv: CVTelemetry,
        intent_hints: Optional[str] = None,
        language: str = "zh-CN",
        selected_dimensions: Optional[Sequence[PillarKey]] = None,
    ) -> SemanticDraft:
        pillars = resolve_selected_pillars(selected_dimensions)
        use_grayscale = "color_value" not in pillars
        prompt = build_extraction_rubric(
            cv=cv,
            intent_hints=intent_hints,
            language=language,
            selected_dimensions=pillars,
        )
        raw = self._generate_json(prompt=prompt, image_paths=image_paths, grayscale=use_grayscale)
        return validate_or_repair_semantic_draft(
            raw,
            repair_fn=lambda repair_prompt: self._generate_json(prompt=repair_prompt),
            selected_dimensions=pillars,
        )

    def refine_semantic_draft(
        self,
        style: StyleIR,
        instruction: str,
    ) -> SemanticDraft:
        prompt = build_refine_rubric(style=style, instruction=instruction)
        raw = self._generate_json(prompt=prompt)
        return validate_or_repair_semantic_draft(
            raw,
            repair_fn=lambda repair_prompt: self._generate_json(prompt=repair_prompt),
            selected_dimensions=style.meta.extracted_dimensions,
        )

    def judge_roundtrip(
        self,
        reference_images: Sequence[str | Path],
        test_image: str | Path,
        judge_prompt: str,
    ) -> dict[str, Any]:
        all_imgs = list(reference_images) + [test_image]
        return self._generate_json(prompt=judge_prompt, image_paths=all_imgs)


class GeminiImageGenProvider(BaseImageGenProvider):
    provider_name = "gemini"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "gemini-3.1-flash-image",
        base_url: Optional[str] = None,
        timeout: float = 120.0,
    ) -> None:
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not self.api_key:
            raise ValueError("Gemini API key is required for Gemini image generation.")
        self.model_name = _normalize_gemini_model(model)
        self.base_url = (base_url or os.environ.get("GEMINI_BASE_URL") or DEFAULT_GEMINI_BASE).rstrip("/")
        self.timeout = timeout

    def generate_image(
        self,
        prompt: str,
        output_path: str | Path,
        aspect_ratio: Optional[str] = None,
    ) -> Path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

        # Support legacy/proxy Imagen :predict endpoints if user selects an imagen-* model
        if self.model_name.lower().startswith("imagen"):
            url = f"{self.base_url}/models/{self.model_name}:predict"
            params: dict[str, Any] = {"sampleCount": 1}
            if aspect_ratio:
                params["aspectRatio"] = aspect_ratio
            payload = {"instances": [{"prompt": prompt}], "parameters": params}
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(url, json=payload, headers=headers)
                _raise_for_gemini_error(resp, self.model_name)
                data = resp.json()
            for pred in data.get("predictions") or []:
                b64 = pred.get("bytesBase64Encoded")
                if b64:
                    out.write_bytes(base64.b64decode(b64))
                    return out
            raise RuntimeError(f"Imagen response contained no image bytes: {data}")

        # Standard Gemini native multimodal image generation (:generateContent)
        url = f"{self.base_url}/models/{self.model_name}:generateContent"
        gen_cfg: dict[str, Any] = {"responseModalities": ["TEXT", "IMAGE"]}
        if aspect_ratio:
            gen_cfg["imageConfig"] = {"aspectRatio": aspect_ratio}

        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": gen_cfg,
        }
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(url, json=payload, headers=headers)
            _raise_for_gemini_error(resp, self.model_name)
            data = resp.json()

        for cand in data.get("candidates") or []:
            for part in cand.get("content", {}).get("parts") or []:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    raw_bytes = base64.b64decode(inline["data"])
                    out.write_bytes(raw_bytes)
                    return out

        raise RuntimeError(f"Gemini image generation response contained no image bytes: {data}")
