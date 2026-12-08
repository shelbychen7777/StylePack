"""Tests for static 3-gate validator: Schema, Subject Leakage Linter, and CV-Semantic Consistency."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from stylepack.compilers.design_tokens import build_design_projection
from stylepack.cv.analyzer import analyze_images
from stylepack.schema.ir import SemanticDraft, StyleIR, StyleMeta
from stylepack.validation.validator import validate_style_ir


def _make_ir(image_path: Path, draft_dict: dict[str, Any]) -> StyleIR:
    cv = analyze_images([image_path])
    draft = SemanticDraft.model_validate(draft_dict)
    dp = build_design_projection(cv=cv, visual_dna=draft.visual_dna, hints=draft.design_hints)
    meta = StyleMeta(
        id=draft.id or "test-style",
        name=draft.name,
        summary=draft.summary,
        language=draft.language,
        tags=draft.tags,
        suitable_for=draft.suitable_for,
        sources=cv.sources,
    )
    return StyleIR(
        meta=meta,
        cv_telemetry=cv,
        visual_dna=draft.visual_dna,
        prompt_seeds=draft.prompt_seeds,
        design_projection=dp,
    )


def test_clean_style_passes_all_gates(neon_dark_image: Path, sample_neon_draft: dict[str, Any]) -> None:
    ir = _make_ir(neon_dark_image, sample_neon_draft)
    res = validate_style_ir(ir, strict_leakage=True)
    assert res.passed is True
    assert res.errors == []
    assert res.warnings == []


def test_english_plural_subject_leak_is_blocked(neon_dark_image: Path, sample_neon_draft: dict[str, Any]) -> None:
    leaky = copy.deepcopy(sample_neon_draft)
    # "cat" is in stripped_subjects -> "cats" in prompt_seeds must be caught!
    leaky["prompt_seeds"]["core_style_en"] = "35mm cinema photo featuring moody nocturnal cats in neon light"
    ir = _make_ir(neon_dark_image, leaky)
    res = validate_style_ir(ir, strict_leakage=True)
    assert res.passed is False
    assert any("cat" in err.lower() and "prompt_seeds.core_style_en" in err for err in res.errors)


def test_cjk_subject_leak_is_blocked(neon_dark_image: Path, sample_neon_draft: dict[str, Any]) -> None:
    leaky = copy.deepcopy(sample_neon_draft)
    leaky["prompt_seeds"]["core_style_zh"] = "雨夜中一只猫的胶片质感电影画面"
    ir = _make_ir(neon_dark_image, leaky)
    res = validate_style_ir(ir, strict_leakage=True)
    assert res.passed is False
    assert any("猫" in err for err in res.errors)


def test_non_strict_leakage_downgrades_to_warning(neon_dark_image: Path, sample_neon_draft: dict[str, Any]) -> None:
    leaky = copy.deepcopy(sample_neon_draft)
    leaky["prompt_seeds"]["composition_en"] = "narrow alleyway perspective with cinematic bokeh"
    ir = _make_ir(neon_dark_image, leaky)
    res = validate_style_ir(ir, strict_leakage=False)
    assert res.passed is True
    assert any("alleyway" in w for w in res.warnings)


def test_cv_semantic_mismatch_warnings(
    neon_dark_image: Path,
    grayscale_image: Path,
    sample_neon_draft: dict[str, Any],
) -> None:
    # Claiming bright daylight high-key on a low-key dark image
    bad_tone = copy.deepcopy(sample_neon_draft)
    bad_tone["prompt_seeds"]["lighting_color_en"] = "bright daylight high-key sunlit white glow"
    ir_tone = _make_ir(neon_dark_image, bad_tone)
    res_tone = validate_style_ir(ir_tone)
    assert any("median luminance is low-key" in w for w in res_tone.warnings)

    # Claiming neon on a pure grayscale image
    ir_gray = _make_ir(grayscale_image, sample_neon_draft)
    res_gray = validate_style_ir(ir_gray)
    assert any("achromatic/muted" in w for w in res_gray.warnings)


def test_multiword_subject_modifiers_do_not_false_positive(
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
) -> None:
    d = copy.deepcopy(sample_neon_draft)
    d["visual_dna"]["constraints"]["stripped_subjects"].extend(["orange jumpsuit", "hand seal"])
    d["prompt_seeds"]["core_style_en"] = "hand-inked 35mm neo-noir aesthetic"
    d["prompt_seeds"]["lighting_color_en"] = "midnight-indigo shadows with burnt-orange highlights"
    ir_ok = _make_ir(neon_dark_image, d)
    assert validate_style_ir(ir_ok, strict_leakage=True).passed is True

    # Actual head noun ("jumpsuit") or full phrase ("hand seal") MUST still be blocked
    d["prompt_seeds"]["core_style_en"] = "character wearing a glowing jumpsuit"
    ir_bad = _make_ir(neon_dark_image, d)
    res_bad = validate_style_ir(ir_bad, strict_leakage=True)
    assert res_bad.passed is False
    assert any("jumpsuit" in e for e in res_bad.errors)
