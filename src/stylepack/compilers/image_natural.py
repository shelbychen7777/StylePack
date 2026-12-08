"""Universal natural-language image prompt compiler (supports partial packs, overlays & custom direction)."""

from __future__ import annotations

from typing import Literal, Optional, Sequence

from stylepack.compilers.dimensions import (
    compose_stacked_clauses,
    derive_smart_negatives,
    resolve_active_dimensions,
)
from stylepack.schema.ir import IntensityLevel, StyleIR


def compile_natural_prompt(
    style: StyleIR,
    subject: str = "{subject}",
    intensity: IntensityLevel = "balanced",
    lang: Literal["en", "zh"] = "en",
    include_dimensions: Optional[Sequence[str]] = None,
    exclude_dimensions: Optional[Sequence[str]] = None,
    overlay_styles: Sequence[StyleIR] = (),
    custom_direction: Optional[str] = None,
) -> str:
    """Compile a front-loaded natural-language prompt supporting partial packs, overlays, and custom overrides."""
    active = resolve_active_dimensions(include_dimensions, exclude_dimensions)
    clauses = compose_stacked_clauses(style, overlay_styles=overlay_styles, lang=lang)
    negatives = derive_smart_negatives(style, active, lang=lang, overlay_styles=overlay_styles)
    neg_str = ", ".join(negatives[:7])
    invariants = ", ".join(style.visual_dna.constraints.positive_invariants[:3])
    custom_clean = custom_direction.strip(" .。") if custom_direction and custom_direction.strip() else ""

    if lang == "zh":
        parts = [f"主体画面：{subject}。"]
        if intensity == "subtle":
            if "color_light" in active and clauses["color_light"]:
                parts.append(f"整体柔和融入该风格的色彩与光影氛围：{clauses['color_light']}。")
            if "medium" in active and clauses["medium"]:
                parts.append(f"保持主体自然结构，轻度带有{clauses['medium']}的气质。")
            if "line_form" in active and clauses["line_form"] and not clauses["medium"]:
                parts.append(f"线条与形体特征：{clauses['line_form']}。")
            if "composition_detail" in active and clauses["composition_detail"] and not clauses["medium"]:
                parts.append(f"构图与留白特征：{clauses['composition_detail']}。")
            if custom_clean:
                parts.append(f"自定义补充方向：{custom_clean}。")
        else:
            prefix = "强烈采用" if intensity == "strong" else "视觉媒介与着色："
            if "medium" in active and clauses["medium"]:
                parts.append(f"{prefix}{clauses['medium']}。")
            if "line_form" in active and clauses["line_form"]:
                parts.append(f"线条与形体语言：{clauses['line_form']}。")
            if "color_light" in active and clauses["color_light"]:
                parts.append(f"色彩与光影：{clauses['color_light']}。")
            if "texture" in active and clauses["texture"]:
                parts.append(f"材质与肌理：{clauses['texture']}。")
            if "composition_detail" in active and clauses["composition_detail"]:
                parts.append(f"构图与细节留白：{clauses['composition_detail']}。")
            if custom_clean:
                parts.append(f"用户自定义方向：{custom_clean}。")
            if intensity == "strong" and invariants and include_dimensions is None and not exclude_dimensions:
                parts.append(f"核心风格不变量：{invariants}。")
            if neg_str:
                avoid_lbl = "严格避免：" if intensity == "strong" else "避免出现："
                parts.append(f"{avoid_lbl}{neg_str}。")
        return " ".join(p.strip() for p in parts if p.strip())

    # Default: English front-loaded priority order
    if intensity == "subtle":
        parts = [f"{subject}."]
        if "color_light" in active and clauses["color_light"]:
            parts.append(f"Subtly styled with {clauses['color_light']}.")
        if "medium" in active and clauses["medium"]:
            parts.append(
                f"Gentle aesthetic influence of {clauses['medium']}, keeping the subject's natural structure intact."
            )
        if "line_form" in active and clauses["line_form"] and (
            include_dimensions is not None or style.meta.pack_kind == "partial"
        ):
            parts.append(f"Line & form cue: {clauses['line_form']}.")
        if "texture" in active and clauses["texture"] and (
            include_dimensions is not None or style.meta.pack_kind == "partial"
        ):
            parts.append(f"Light surface craft: {clauses['texture']}.")
        if "composition_detail" in active and clauses["composition_detail"] and style.meta.pack_kind == "partial":
            parts.append(f"Composition cue: {clauses['composition_detail']}.")
        if custom_clean:
            parts.append(f"Additional custom direction: {custom_clean}.")
        return " ".join(p.strip() for p in parts if p.strip())

    lead_verb = "rendered strongly in the style of" if intensity == "strong" else "rendered in"
    parts = []
    if "medium" in active and clauses["medium"]:
        parts.append(f"{subject}, {lead_verb} {clauses['medium']}.")
    else:
        parts.append(f"{subject}.")

    if "line_form" in active and clauses["line_form"]:
        parts.append(f"Line & form grammar: {clauses['line_form']}.")
    if "color_light" in active and clauses["color_light"]:
        parts.append(f"Lighting & palette: {clauses['color_light']}.")
    if "texture" in active and clauses["texture"]:
        parts.append(f"Texture & substrate: {clauses['texture']}.")
    if "composition_detail" in active and clauses["composition_detail"]:
        parts.append(f"Composition & detail economy: {clauses['composition_detail']}.")
    if custom_clean:
        parts.append(f"Custom direction: {custom_clean}.")
    if intensity == "strong" and invariants and include_dimensions is None and not exclude_dimensions:
        parts.append(f"Key stylistic invariants: {invariants}.")
    if neg_str:
        avoid_lbl = "Strictly avoid:" if intensity == "strong" else "Avoid:"
        parts.append(f"{avoid_lbl} {neg_str}.")

    return " ".join(p.strip() for p in parts if p.strip())


def compile_natural_template_md(style: StyleIR) -> str:
    """Pre-compile targets/image/natural.md covering subtle, balanced, and strong presets."""
    subtle = compile_natural_prompt(style, subject="{subject}", intensity="subtle", lang="en")
    balanced = compile_natural_prompt(style, subject="{subject}", intensity="balanced", lang="en")
    strong = compile_natural_prompt(style, subject="{subject}", intensity="strong", lang="en")
    kind_note = (
        f" · Partial Pack (`{', '.join(style.meta.extracted_dimensions)}`)"
        if style.meta.pack_kind == "partial"
        else ""
    )

    return f"""# Natural-Language Image Prompt Templates ({style.meta.id}{kind_note})

> Recommended for **Gemini Image / Imagen**, **GPT Image**, and **Flux**. Replace `{{subject}}` with your target subject.

## Balanced (Default)

```text
{balanced}
```

## Subtle (Light Transfer)

```text
{subtle}
```

## Strong (Full Intensity Transfer)

```text
{strong}
```
"""
