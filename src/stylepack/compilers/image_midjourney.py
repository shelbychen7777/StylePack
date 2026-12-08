"""Midjourney prompt dialect compiler (supports partial packs, overlays & custom direction)."""

from __future__ import annotations

import re
from typing import Literal, Optional, Sequence

from stylepack.compilers.dimensions import (
    compose_stacked_clauses,
    derive_smart_negatives,
    resolve_active_dimensions,
)
from stylepack.schema.ir import IntensityLevel, StyleIR


def _clean_mj_clause(text: str) -> str:
    cleaned = re.sub(r"--[a-zA-Z0-9_-]+", "", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.;。")
    return cleaned


def compile_midjourney_prompt(
    style: StyleIR,
    subject: str = "{subject}",
    intensity: IntensityLevel = "balanced",
    aspect_ratio: Optional[str] = None,
    lang: Literal["en", "zh"] = "en",
    include_dimensions: Optional[Sequence[str]] = None,
    exclude_dimensions: Optional[Sequence[str]] = None,
    overlay_styles: Sequence[StyleIR] = (),
    custom_direction: Optional[str] = None,
) -> str:
    """Compile a concise front-loaded Midjourney prompt with --stylize, --no, and optional --ar flags."""
    active = resolve_active_dimensions(include_dimensions, exclude_dimensions)
    clauses_map = compose_stacked_clauses(style, overlay_styles=overlay_styles, lang=lang)
    negatives = derive_smart_negatives(style, active, lang=lang, overlay_styles=overlay_styles)

    clauses = [subject.strip()]
    if intensity == "subtle":
        added = False
        for dim in ("color_light", "medium"):
            if dim in active and clauses_map[dim]:
                clauses.append(_clean_mj_clause(clauses_map[dim]))
                added = True
        if not added:
            for dim in active:
                if clauses_map[dim]:
                    clauses.append(_clean_mj_clause(clauses_map[dim]))
        stylize = 100
    else:
        for dim in active:
            if clauses_map[dim]:
                clauses.append(_clean_mj_clause(clauses_map[dim]))
        if intensity == "strong" and include_dimensions is None and not exclude_dimensions:
            for inv in style.visual_dna.constraints.positive_invariants[:2]:
                c = _clean_mj_clause(inv)
                if c:
                    clauses.append(c)
        stylize = 600 if intensity == "strong" else 250

    if custom_direction and custom_direction.strip():
        clauses.append(_clean_mj_clause(custom_direction))

    prompt_body = ", ".join(c for c in clauses if c)
    flags = [f"--stylize {stylize}"]
    if aspect_ratio:
        flags.append(f"--ar {aspect_ratio}")
    if negatives:
        neg_clean = ", ".join(_clean_mj_clause(n) for n in negatives[:6] if _clean_mj_clause(n))
        if neg_clean:
            flags.append(f"--no {neg_clean}")

    return f"{prompt_body} {' '.join(flags)}"
