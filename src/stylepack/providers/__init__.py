"""BYOK VLM and Image-Generation providers (Gemini native + OpenAI-compatible)."""

from .base import (
    BaseImageGenProvider,
    BaseVLMProvider,
    build_extraction_rubric,
    build_refine_rubric,
    encode_image_base64,
    extract_json_object,
    normalize_semantic_draft_dict,
    resolve_image_provider_from_env,
    resolve_vlm_provider_from_env,
    validate_or_repair_semantic_draft,
)
from .gemini import GeminiImageGenProvider, GeminiVLMProvider
from .openai_compat import OpenAICompatImageGenProvider, OpenAICompatVLMProvider

__all__ = [
    "BaseImageGenProvider",
    "BaseVLMProvider",
    "GeminiImageGenProvider",
    "GeminiVLMProvider",
    "OpenAICompatImageGenProvider",
    "OpenAICompatVLMProvider",
    "build_extraction_rubric",
    "build_refine_rubric",
    "encode_image_base64",
    "extract_json_object",
    "resolve_image_provider_from_env",
    "resolve_vlm_provider_from_env",
]
