"""Opt-in Round-Trip Style Verification (neutral subject selection, CV fidelity, and VLM rubric)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Optional

from stylepack.cv.analyzer import analyze_images
from stylepack.cv.color_math import palette_distance
from stylepack.schema.ir import CVTelemetry, RoundTripVerification, StyleIR, utc_now

NEUTRAL_TEST_SUBJECTS: list[str] = [
    "a minimalist ceramic teapot beside an open blank notebook on a plain table",
    "a solitary stone lighthouse overlooking calm coastal cliffs at dusk",
    "a vintage brass compass resting on a folded geometric map",
    "a glass greenhouse with potted ferns and terracotta pots in quiet symmetry",
    "a single wooden rowboat moored beside a still pier",
    "an architectural concrete staircase curving under skylight",
]


def select_neutral_subject(stripped_subjects: list[str]) -> str:
    """Pick a neutral test subject guaranteed orthogonal to stripped source subjects."""
    stripped_blob = " ".join(stripped_subjects).lower()
    stripped_words = {w.strip(" ,.;:!?") for w in stripped_blob.split() if len(w.strip(" ,.;:!?")) >= 3}

    for candidate in NEUTRAL_TEST_SUBJECTS:
        cand_words = {w.strip(" ,.;:!?") for w in candidate.lower().split() if len(w.strip(" ,.;:!?")) >= 3}
        if not (cand_words & stripped_words):
            return candidate
    return NEUTRAL_TEST_SUBJECTS[0]


def compute_cv_palette_fidelity(
    orig_cv: CVTelemetry,
    test_image_path: str | Path,
) -> tuple[float, float, CVTelemetry]:
    """Compare source CV palette & tone against generated test image deterministically.

    Returns (cv_palette_score in [0,1], delta_e_ok, test_cv).
    """
    test_cv = analyze_images([test_image_path])
    orig_pairs = [(sw.hex, sw.ratio) for sw in orig_cv.palette]
    test_pairs = [(sw.hex, sw.ratio) for sw in test_cv.palette]
    d_ok = palette_distance(orig_pairs, test_pairs)

    # Smooth exponential score: DeltaE_OK <= 0.08 -> >= 0.75, >= 0.25 -> ~0.35
    palette_sim = math.exp(-d_ok * 3.6)
    lum_diff = abs(orig_cv.tone_profile.median_luminance - test_cv.tone_profile.median_luminance)
    lum_sim = max(0.0, 1.0 - lum_diff * 1.4)

    score = max(0.0, min(1.0, 0.72 * palette_sim + 0.28 * lum_sim))
    return round(score, 4), round(d_ok, 4), test_cv


def compute_cv_craft_deltas(
    orig_cv: CVTelemetry,
    test_cv: CVTelemetry,
) -> Optional[dict[str, float]]:
    """Compare v1.1 objective CV craft metrics between source and Round-Trip test image."""
    om = orig_cv.craft_metrics
    tm = test_cv.craft_metrics
    if om is None or tm is None:
        return None
    return {
        "flat_region_diff": round(abs(om.flat_region_ratio - tm.flat_region_ratio), 4),
        "dark_outline_diff": round(abs(om.dark_outline_ratio - tm.dark_outline_ratio), 4),
        "detail_concentration_diff": round(abs(om.detail_concentration - tm.detail_concentration), 4),
        "margin_openness_diff": round(abs(om.margin_openness - tm.margin_openness), 4),
    }


def active_verify_criteria(style: StyleIR) -> list[str]:
    """Return adaptive Round-Trip scoring criteria corresponding ONLY to extracted_dimensions."""
    ext = set(style.meta.extracted_dimensions)
    criteria: list[str] = []
    if "color_value" in ext:
        criteria.append("palette_fidelity")
    if "lighting_optics" in ext:
        criteria.append("lighting_atmosphere")
    if "medium_shading" in ext or "texture_substrate" in ext:
        criteria.append("medium_texture")
    if "line_edge" in ext or "form_stylization" in ext:
        criteria.append("form_and_line_fidelity")
    if "composition_motifs" in ext or "detail_economy" in ext:
        criteria.append("composition_detail_fidelity")
    criteria.append("subject_isolation")
    return criteria


def build_roundtrip_judge_prompt(
    style: StyleIR,
    neutral_subject: str,
    cv_delta_e: Optional[float] = None,
    cv_palette_score: Optional[float] = None,
    craft_deltas: Optional[dict[str, float]] = None,
) -> str:
    """Build adaptive structured rubric prompt judging ONLY the style pillars extracted in this pack."""
    stripped = ", ".join(style.visual_dna.constraints.stripped_subjects) or "(none)"
    invariants = "; ".join(style.visual_dna.constraints.positive_invariants)
    criteria = active_verify_criteria(style)
    has_color = "palette_fidelity" in criteria

    cv_parts: list[str] = []
    if has_color and cv_delta_e is not None and cv_palette_score is not None:
        cv_parts.append(
            f"Objective CV palette distance DeltaE_OK = {cv_delta_e:.4f} (heuristic palette fidelity = {cv_palette_score:.2f})."
        )
    elif not has_color:
        cv_parts.append(
            "NOTE: `color_value` was INTENTIONALLY EXCLUDED from this partial Style Pack. "
            "Do NOT score or penalize color palette choices — evaluate ONLY the extracted craft dimensions!"
        )
    if craft_deltas:
        cv_parts.append(
            f"Craft metric diffs: flat_region_diff={craft_deltas['flat_region_diff']:.3f}, "
            f"dark_outline_diff={craft_deltas['dark_outline_diff']:.3f}, "
            f"detail_concentration_diff={craft_deltas['detail_concentration_diff']:.3f}, "
            f"margin_openness_diff={craft_deltas['margin_openness_diff']:.3f}."
        )
    cv_hint = " ".join(cv_parts) or "No CV delta pre-computed."

    json_lines: list[str] = []
    descriptions = {
        "palette_fidelity": "<float 0.0-1.0>",
        "lighting_atmosphere": "<float 0.0-1.0>",
        "medium_texture": "<float 0.0-1.0>",
        "form_and_line_fidelity": "<float 0.0-1.0, evaluating outline/edge grammar and/or form stylization>",
        "composition_detail_fidelity": "<float 0.0-1.0, evaluating framing rhythm and detail/negative-space economy>",
        "subject_isolation": "<float 0.0-1.0, where 1.0 means zero leakage of stripped source subjects>",
    }
    for c in criteria:
        json_lines.append(f'  "{c}": {descriptions[c]},')
    json_lines.append('  "notes": "<concise diagnostic explanation>",')
    json_lines.append('  "suggested_patches": ["<actionable refinement instruction if any score < 0.80>"]')
    json_schema_block = "{\n" + "\n".join(json_lines) + "\n}"

    return f"""You are a strict visual style verification judge for StylePack.
Evaluate how faithfully the generated test image transfers the extracted visual style of '{style.meta.name}' ({style.meta.id}, kind={style.meta.pack_kind}, pillars={style.meta.extracted_dimensions}) onto the unrelated neutral subject:
  Neutral test subject: "{neutral_subject}"

Key style invariants expected:
  {invariants}

Stripped source subjects that MUST NOT leak into the test image:
  {stripped}

{cv_hint}

Return ONLY a valid JSON object with exact keys:
{json_schema_block}
"""


def finalize_roundtrip_report(
    neutral_subject: str,
    scores: dict[str, Any],
    test_image_path: Optional[str] = None,
    delta_e_ok: Optional[float] = None,
    craft_deltas: Optional[dict[str, float]] = None,
    evaluated_dimensions: Optional[list[str]] = None,
    threshold: float = 0.80,
) -> RoundTripVerification:
    def _opt_score(key: str) -> Optional[float]:
        raw = scores.get(key)
        if raw is None:
            return None
        return round(float(max(0.0, min(1.0, raw))), 4)

    p_fid = _opt_score("palette_fidelity")
    l_atm = _opt_score("lighting_atmosphere")
    m_tex = _opt_score("medium_texture")
    fl_fid = _opt_score("form_and_line_fidelity")
    cd_fid = _opt_score("composition_detail_fidelity")
    s_iso = round(float(max(0.0, min(1.0, scores.get("subject_isolation", 1.0)))), 4)

    # Dynamic weight normalization across whichever dimensions were actually evaluated!
    base_weights = {
        "palette_fidelity": 0.24,
        "lighting_atmosphere": 0.18,
        "medium_texture": 0.20,
        "form_and_line_fidelity": 0.22,
        "composition_detail_fidelity": 0.16,
    }
    present_craft = {
        k: v
        for k, v in (
            ("palette_fidelity", p_fid),
            ("lighting_atmosphere", l_atm),
            ("medium_texture", m_tex),
            ("form_and_line_fidelity", fl_fid),
            ("composition_detail_fidelity", cd_fid),
        )
        if v is not None
    }

    if present_craft:
        iso_weight = 0.20 if len(present_craft) <= 2 else 0.15
        craft_budget = 1.0 - iso_weight
        w_sum = sum(base_weights[k] for k in present_craft)
        overall_val = iso_weight * s_iso + sum(
            craft_budget * (base_weights[k] / w_sum) * v for k, v in present_craft.items()
        )
    else:
        overall_val = s_iso

    overall = round(overall_val, 4)
    passed = overall >= threshold and s_iso >= 0.75
    eval_dims = evaluated_dimensions or (list(present_craft.keys()) + ["subject_isolation"])

    return RoundTripVerification(
        neutral_subject=neutral_subject,
        test_image_path=test_image_path,
        palette_fidelity=p_fid,
        lighting_atmosphere=l_atm,
        medium_texture=m_tex,
        form_and_line_fidelity=fl_fid,
        composition_detail_fidelity=cd_fid,
        subject_isolation=s_iso,
        overall_score=overall,
        passed=passed,
        delta_e_ok=delta_e_ok,
        craft_deltas=craft_deltas,
        evaluated_dimensions=eval_dims,
        notes=str(scores.get("notes", "")),
        suggested_patches=[str(x) for x in scores.get("suggested_patches", []) if str(x).strip()],
        verified_at=utc_now(),
    )


def save_verify_report(pack_dir: Path, report: RoundTripVerification) -> Path:
    verify_dir = pack_dir / "verify"
    verify_dir.mkdir(parents=True, exist_ok=True)
    out = verify_dir / "report.json"
    out.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return out
