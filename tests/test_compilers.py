"""Tests for image dialect compilers, W3C Design Tokens, STYLE.md, and swatch card rendering."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image

from stylepack.compilers.design_brief import compile_design_brief
from stylepack.compilers.design_tokens import (
    build_design_projection,
    compile_tokens_css,
    compile_tokens_json,
)
from stylepack.compilers.image_midjourney import compile_midjourney_prompt
from stylepack.compilers.image_natural import compile_natural_prompt, compile_natural_template_md
from stylepack.compilers.image_sdxl import compile_sdxl_prompt
from stylepack.compilers.markdown_brief import compile_style_md
from stylepack.cv.analyzer import analyze_images
from stylepack.cv.swatch import render_swatch_card
from stylepack.schema.ir import SemanticDraft, StyleIR, StyleMeta


def _build_ir(img: Path, draft_dict: dict[str, Any]) -> StyleIR:
    cv = analyze_images([img])
    draft = SemanticDraft.model_validate(draft_dict)
    dp = build_design_projection(cv=cv, visual_dna=draft.visual_dna, hints=draft.design_hints)
    return StyleIR(
        meta=StyleMeta(
            id=draft.id or "neon-rain-analog",
            name=draft.name,
            summary=draft.summary,
            language=draft.language,
            tags=draft.tags,
            suitable_for=draft.suitable_for,
            sources=cv.sources,
        ),
        cv_telemetry=cv,
        visual_dna=draft.visual_dna,
        prompt_seeds=draft.prompt_seeds,
        design_projection=dp,
    )


def test_image_compilers_intensities_and_languages(
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
) -> None:
    ir = _build_ir(neon_dark_image, sample_neon_draft)
    subj = "a minimalist ceramic teapot on a wooden desk"

    nat_sub = compile_natural_prompt(ir, subject=subj, intensity="subtle", lang="en")
    nat_bal = compile_natural_prompt(ir, subject=subj, intensity="balanced", lang="en")
    nat_str = compile_natural_prompt(ir, subject=subj, intensity="strong", lang="en")
    nat_zh = compile_natural_prompt(ir, subject="木桌上的极简陶瓷茶壶", intensity="balanced", lang="zh")

    assert subj in nat_sub and subj in nat_bal and subj in nat_str
    assert len(nat_str) > len(nat_bal) > len(nat_sub)
    assert "35mm" in nat_zh and "木桌上的极简陶瓷茶壶" in nat_zh
    assert "{subject}" in compile_natural_template_md(ir)

    mj_bal = compile_midjourney_prompt(ir, subject=subj, intensity="balanced", aspect_ratio="16:9")
    mj_str = compile_midjourney_prompt(ir, subject=subj, intensity="strong")
    assert "--stylize 250" in mj_bal
    assert "--ar 16:9" in mj_bal
    assert "--no " in mj_bal
    assert "--stylize 600" in mj_str

    sdxl_bal = compile_sdxl_prompt(ir, subject=subj, intensity="balanced")
    sdxl_str = compile_sdxl_prompt(ir, subject=subj, intensity="strong")
    assert subj in sdxl_bal["positive"]
    assert "flat daylight" in sdxl_bal["negative"]
    assert ":1.25)" in sdxl_str["positive"]
    assert sdxl_str["cfg_scale_hint"] > sdxl_bal["cfg_scale_hint"]


def test_design_tokens_brief_style_md_and_swatch(
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    ir = _build_ir(neon_dark_image, sample_neon_draft)

    tokens = compile_tokens_json(ir)
    assert tokens["color"]["semantic"]["bg"]["$type"] == "color"
    assert tokens["$extensions"]["stylepack"]["wcag_report"]["passes_aa"] is True

    css = compile_tokens_css(ir)
    assert "--sp-bg:" in css
    assert "--sp-accent:" in css
    assert "--sp-palette-1:" in css

    brief = compile_design_brief(ir)
    assert "WCAG" in brief
    assert "--sp-text-primary" in brief

    style_md = compile_style_md(ir)
    assert "雨夜霓虹胶片风" in style_md
    assert "已剥离的源图主体" in style_md
    assert "`cat`" in style_md

    swatch_file = render_swatch_card(ir, tmp_path / "swatch.png")
    assert swatch_file.is_file()
    with Image.open(swatch_file) as im:
        assert im.size == (960, 540)
