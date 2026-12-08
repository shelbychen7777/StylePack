"""OpenAI-compatible REST adapters (OpenAI, OpenRouter, Qwen/DeepSeek/Doubao, Ollama, vLLM)."""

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

DEFAULT_OPENAI_BASE = "https://api.openai.com/v1"


def list_openai_compat_models(
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    timeout: float = 20.0,
) -> list[str]:
    """Fetch available model IDs from an OpenAI-compatible / Ollama endpoint."""
    base = (
        base_url
        or os.environ.get("STYLEPACK_OPENAI_BASE_URL")
        or os.environ.get("OPENAI_BASE_URL")
        or DEFAULT_OPENAI_BASE
    ).rstrip("/")
    key = (
        api_key
        or os.environ.get("STYLEPACK_OPENAI_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or ("ollama" if "localhost" in base or "127.0.0.1" in base else "")
    )
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    with httpx.Client(timeout=timeout) as client:
        resp = client.get(f"{base}/models", headers=headers)
        resp.raise_for_status()
        data = resp.json()
    ids = [str(item.get("id", "")).strip() for item in (data.get("data") or []) if item.get("id")]
    return sorted(dict.fromkeys(ids))


class OpenAICompatVLMProvider(BaseVLMProvider):
    provider_name = "openai-compat"

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: str = "gpt-4o-mini",
        timeout: float = 90.0,
    ) -> None:
        self.base_url = (
            base_url
            or os.environ.get("STYLEPACK_OPENAI_BASE_URL")
            or os.environ.get("OPENAI_BASE_URL")
            or DEFAULT_OPENAI_BASE
        ).rstrip("/")
        # Local servers like Ollama accept dummy/empty keys
        self.api_key = (
            api_key
            or os.environ.get("STYLEPACK_OPENAI_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
            or ("ollama" if "localhost" in self.base_url or "127.0.0.1" in self.base_url else "")
        )
        if not self.api_key:
            raise ValueError(
                "OpenAI-compatible API key is required (set OPENAI_API_KEY or STYLEPACK_OPENAI_API_KEY)."
            )
        self.model_name = model
        self.timeout = timeout

    def _chat_json(
        self,
        prompt: str,
        image_paths: Sequence[str | Path] = (),
        grayscale: bool = False,
    ) -> dict[str, Any]:
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for p in image_paths:
            b64, mime = encode_image_base64(p, grayscale=grayscale)
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{b64}"},
                }
            )

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        payload: dict[str, Any] = {
            "model": self.model_name,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": "You are a precise visual style extraction engine. Always respond with valid JSON only.",
                },
                {"role": "user", "content": content},
            ],
        }

        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(url, json=payload, headers=headers)
            # Graceful fallback if a local OpenAI-compatible server rejects response_format
            if resp.status_code == 400 and "response_format" in resp.text:
                payload.pop("response_format", None)
                resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"OpenAI-compatible endpoint returned no choices: {data}")
        msg_content = choices[0].get("message", {}).get("content", "")
        if isinstance(msg_content, list):
            text = "".join(str(chunk.get("text", "")) for chunk in msg_content if isinstance(chunk, dict))
        else:
            text = str(msg_content)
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
        raw = self._chat_json(prompt=prompt, image_paths=image_paths, grayscale=use_grayscale)
        return validate_or_repair_semantic_draft(
            raw,
            repair_fn=lambda repair_prompt: self._chat_json(prompt=repair_prompt),
            selected_dimensions=pillars,
        )

    def refine_semantic_draft(
        self,
        style: StyleIR,
        instruction: str,
    ) -> SemanticDraft:
        prompt = build_refine_rubric(style=style, instruction=instruction)
        raw = self._chat_json(prompt=prompt)
        return validate_or_repair_semantic_draft(
            raw,
            repair_fn=lambda repair_prompt: self._chat_json(prompt=repair_prompt),
            selected_dimensions=style.meta.extracted_dimensions,
        )

    def judge_roundtrip(
        self,
        reference_images: Sequence[str | Path],
        test_image: str | Path,
        judge_prompt: str,
    ) -> dict[str, Any]:
        all_imgs = list(reference_images) + [test_image]
        return self._chat_json(prompt=judge_prompt, image_paths=all_imgs)


class OpenAICompatImageGenProvider(BaseImageGenProvider):
    provider_name = "openai-compat"

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: str = "gpt-image-1",
        timeout: float = 120.0,
    ) -> None:
        self.base_url = (
            base_url
            or os.environ.get("STYLEPACK_OPENAI_BASE_URL")
            or os.environ.get("OPENAI_BASE_URL")
            or DEFAULT_OPENAI_BASE
        ).rstrip("/")
        self.api_key = (
            api_key
            or os.environ.get("STYLEPACK_OPENAI_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
            or ""
        )
        if not self.api_key:
            raise ValueError("OpenAI-compatible API key is required for image generation.")
        self.model_name = model
        self.timeout = timeout

    def generate_image(
        self,
        prompt: str,
        output_path: str | Path,
        aspect_ratio: Optional[str] = None,
    ) -> Path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        url = f"{self.base_url}/images/generations"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        payload: dict[str, Any] = {
            "model": self.model_name,
            "prompt": prompt,
            "n": 1,
            "size": "1024x1024",
        }
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

            items = data.get("data") or []
            if not items:
                raise RuntimeError(f"Image generation response empty: {data}")
            first = items[0]
            if first.get("b64_json"):
                out.write_bytes(base64.b64decode(first["b64_json"]))
                return out
            if first.get("url"):
                img_resp = client.get(first["url"])
                img_resp.raise_for_status()
                out.write_bytes(img_resp.content)
                return out

        raise RuntimeError(f"Unsupported image generation payload: {data}")
