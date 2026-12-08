"""SD / SDXL positive + negative prompt dialect compiler (supports partial packs, overlays & custom direction)."""

from __future__ import annotations

import json
from typing import Any, Literal, Optional, Sequence

from stylepack.compilers.dimensions import (
    compose_stacked_clauses,
    derive_smart_negatives,
    resolve_active_dimensions,
)
from stylepack.schema.ir import IntensityLevel, StyleIR


def _split_clauses(text: str) -> list[str]:
    return [c.strip(" .。") for c in text.replace(";", ",").split(",") if c.strip(" .。")]


def compile_sdxl_prompt(
    style: StyleIR,
    subject: str = "{subject}",
    intensity: IntensityLevel = "balanced",
    lang: Literal["en", "zh"] = "en",
    include_dimensions: Optional[Sequence[str]] = None,
    exclude_dimensions: Optional[Sequence[str]] = None,
    overlay_styles: Sequence[StyleIR] = (),
    custom_direction: Optional[str] = None,
) -> dict[str, Any]:
    """Compile SD/SDXL structured positive + negative prompt with front-loaded intensity weighting."""
    active = resolve_active_dimensions(include_dimensions, exclude_dimensions)
    clauses_map = compose_stacked_clauses(style, overlay_styles=overlay_styles, lang=lang)
    neg_parts = derive_smart_negatives(style, active, lang=lang, overlay_styles=overlay_styles)

    pos_parts: list[str] = [subject.strip()]
    if intensity == "subtle":
        added = False
        if "color_light" in active and clauses_map["color_light"]:
            pos_parts.extend(_split_clauses(clauses_map["color_light"])[:2])
            added = True
        if "medium" in active and clauses_map["medium"]:
            pos_parts.append(f"({clauses_map['medium']}:0.8)")
            added = True
        if not added:
            for dim in active:
                if clauses_map[dim]:
                    pos_parts.append(f"({clauses_map[dim]}:0.85)")
        cfg_hint = 5.5
    elif intensity == "strong":
        weights = {
            "medium": 1.25,
            "line_form": 1.22,
            "color_light": 1.2,
            "texture": 1.18,
            "composition_detail": 1.12,
        }
        for dim in active:
            if clauses_map[dim]:
                pos_parts.append(f"({clauses_map[dim]}:{weights[dim]})")
        if include_dimensions is None and not exclude_dimensions:
            for inv in style.visual_dna.constraints.positive_invariants[:2]:
                pos_parts.append(f"({inv}:1.15)")
        cfg_hint = 7.5
    else:
        for dim in active:
            if clauses_map[dim]:
                pos_parts.append(clauses_map[dim])
        cfg_hint = 6.5

    if custom_direction and custom_direction.strip():
        pos_parts.append(custom_direction.strip(" ,.;。"))

    return {
        "dialect": "sdxl",
        "style_id": style.meta.id,
        "overlay_style_ids": [ov.meta.id for ov in overlay_styles],
        "intensity": intensity,
        "active_dimensions": list(active),
        "cfg_scale_hint": cfg_hint,
        "positive": ", ".join(p for p in pos_parts if p),
        "negative": ", ".join(neg_parts),
    }


def dump_sdxl_json(style: StyleIR) -> str:
    payload = {
        "style_id": style.meta.id,
        "presets": {
            "subtle": compile_sdxl_prompt(style, subject="{subject}", intensity="subtle", lang="en"),
            "balanced": compile_sdxl_prompt(style, subject="{subject}", intensity="balanced", lang="en"),
            "strong": compile_sdxl_prompt(style, subject="{subject}", intensity="strong", lang="en"),
        },
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
