"""Export JSON Schemas for StyleIR and SemanticDraft (used by Host Agents and BYOK structured outputs)."""

from __future__ import annotations

import json
from typing import Any

from stylepack.schema.ir import SemanticDraft, StyleIR


def get_semantic_draft_json_schema() -> dict[str, Any]:
    """Return JSON Schema for Stage 2 VLM output (SemanticDraft)."""
    return SemanticDraft.model_json_schema()


def get_style_ir_json_schema() -> dict[str, Any]:
    """Return JSON Schema for canonical StyleIR (style.json)."""
    return StyleIR.model_json_schema()


def dumps_schema(schema: dict[str, Any]) -> str:
    return json.dumps(schema, ensure_ascii=False, indent=2)
