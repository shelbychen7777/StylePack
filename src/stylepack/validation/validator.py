"""Static three-gate StyleIR validator (Schema + Subject/Dimension Leakage + CV-Semantic Consistency)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from stylepack.schema.ir import StyleIR
from stylepack.validation.leakage import find_subject_leaks

HEX_CODE_RE = re.compile(r"#[0-9A-Fa-f]{6}\b")
CHROMATIC_COLOR_EN_RE = re.compile(
    r"\b(red|crimson|vermilion|scarlet|orange|amber|tangerine|yellow|ochre|gold|golden|"
    r"green|olive|emerald|sage|teal|cyan|turquoise|blue|indigo|cobalt|navy|purple|violet|"
    r"magenta|pink|coral|peach|pastel|neon|rainbow)\b",
    re.IGNORECASE,
)
CHROMATIC_COLOR_ZH_WORDS = (
    "红色", "朱红", "橘色", "橙色", "琥珀", "黄色", "金黄", "橄榄绿", "绿色",
    "青色", "蓝色", "靛蓝", "紫色", "洋红", "粉色", "霓虹色", "暖橘", "冷蓝",
)

BRIGHT_CLAIMS = ("high-key", "bright daylight", "sunlit white", "airy white", "overexposed bright", "明亮日光", "高调白底")
DARK_CLAIMS = ("low-key", "pitch black", "noir shadow", "midnight dark", "deep dark shadow", "暗调", "黑夜暗影")
VIVID_CLAIMS = ("neon", "hyper-saturated", "vivid rainbow", "electric fluorescent", "霓虹", "高饱和荧光")
MONO_CLAIMS = ("monochrome", "black and white", "grayscale", "greyscale", "achromatic", "纯黑白", "无彩色")


@dataclass
class ValidationResult:
    passed: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _check_unselected_color_contamination(style: StyleIR) -> tuple[list[str], list[str]]:
    """When color_value was NOT selected for extraction, detect stray #HEX codes or chromatic color bleed."""
    if "color_value" in style.meta.extracted_dimensions:
        return [], []

    errors: list[str] = []
    warnings: list[str] = []

    fields_to_scan: list[tuple[str, str]] = []
    for seed_name in (
        "core_style_en",
        "line_edge_en",
        "form_stylization_en",
        "form_line_en",
        "color_value_en",
        "lighting_optics_en",
        "lighting_color_en",
        "texture_medium_en",
        "detail_shading_en",
        "composition_en",
        "core_style_zh",
        "line_edge_zh",
        "form_stylization_zh",
        "form_line_zh",
        "texture_medium_zh",
        "detail_shading_zh",
        "composition_zh",
    ):
        val = getattr(style.prompt_seeds, seed_name, None)
        if val:
            fields_to_scan.append((f"prompt_seeds.{seed_name}", val))

    for idx, inv in enumerate(style.visual_dna.constraints.positive_invariants):
        fields_to_scan.append((f"visual_dna.constraints.positive_invariants[{idx}]", inv))

    for fpath, text in fields_to_scan:
        hex_hits = HEX_CODE_RE.findall(text)
        if hex_hits:
            errors.append(
                f"Color contamination in {fpath}: color_value was excluded, but found HEX code(s) {hex_hits}"
            )
        en_hits = CHROMATIC_COLOR_EN_RE.findall(text)
        zh_hits = [w for w in CHROMATIC_COLOR_ZH_WORDS if w in text]
        if en_hits or zh_hits:
            found = list(dict.fromkeys([h.lower() for h in en_hits] + zh_hits))
            warnings.append(
                f"Color contamination hint in {fpath}: color_value was excluded, "
                f"but found chromatic term(s) {found} — remove them to keep this pack 100% color-agnostic."
            )

    return errors, warnings


def _check_cv_semantic_consistency(style: StyleIR) -> list[str]:
    warnings: list[str] = []
    tone = style.cv_telemetry.tone_profile
    sat = style.cv_telemetry.saturation_stats
    tex = style.cv_telemetry.texture_metrics
    has_color = "color_value" in style.meta.extracted_dimensions and not style.cv_telemetry.color_masked

    parts = [
        style.meta.summary,
        style.visual_dna.color_system.contrast_character if style.visual_dna.color_system else "",
        style.visual_dna.color_system.palette_notes if style.visual_dna.color_system else "",
        style.visual_dna.lighting.source_type if style.visual_dna.lighting else "",
        style.visual_dna.lighting.shadow_quality if style.visual_dna.lighting else "",
        style.visual_dna.medium_and_texture.surface_grain if style.visual_dna.medium_and_texture else "",
        style.prompt_seeds.core_style_en or "",
        style.prompt_seeds.lighting_color_en or "",
        style.prompt_seeds.color_value_en or "",
        style.prompt_seeds.lighting_optics_en or "",
        style.prompt_seeds.texture_medium_en or "",
    ]
    corpus = " ".join(p for p in parts if p).lower()

    if has_color:
        if tone.median_luminance < 0.25 and any(k in corpus for k in BRIGHT_CLAIMS):
            warnings.append(
                f"CV-Semantic mismatch: CV median luminance is low-key ({tone.median_luminance:.2f}), "
                "but semantic description claims bright/high-key illumination."
            )

        if tone.median_luminance > 0.72 and any(k in corpus for k in DARK_CLAIMS):
            warnings.append(
                f"CV-Semantic mismatch: CV median luminance is high-key ({tone.median_luminance:.2f}), "
                "but semantic description claims dark/low-key shadows."
            )

        if sat.p90 < 0.14 and any(k in corpus for k in VIVID_CLAIMS):
            warnings.append(
                f"CV-Semantic mismatch: CV saturation p90 is achromatic/muted ({sat.p90:.2f}), "
                "but semantic description claims vivid/neon colors."
            )

        if sat.mean > 0.52 and any(k in corpus for k in MONO_CLAIMS):
            warnings.append(
                f"CV-Semantic mismatch: CV mean saturation is high ({sat.mean:.2f}), "
                "but semantic description claims monochrome/grayscale."
            )

        if tone.contrast_p95_p05 > 0.75 and ("flat low-contrast" in corpus or "very low contrast" in corpus):
            warnings.append(
                f"CV-Semantic mismatch: CV contrast p95-p05 is high ({tone.contrast_p95_p05:.2f}), "
                "but semantic description claims flat/low contrast."
            )

    if tex.high_freq_grain < 0.08 and ("heavy film grain" in corpus or "coarse gritty noise" in corpus):
        warnings.append(
            f"CV-Semantic mismatch: CV high-frequency grain is very clean ({tex.high_freq_grain:.2f}), "
            "but semantic description claims heavy grain."
        )

    # v1.1 CraftMetrics consistency gates
    craft = style.cv_telemetry.craft_metrics
    if craft is not None:
        line_corpus = " ".join(
            [
                style.prompt_seeds.line_edge_en or "",
                style.prompt_seeds.form_line_en or "",
                style.visual_dna.line_and_edge.outline_presence if style.visual_dna.line_and_edge else "",
                style.visual_dna.medium_and_texture.brushwork_or_linework if style.visual_dna.medium_and_texture else "",
                (style.visual_dna.medium_and_texture.shading_paradigm or "") if style.visual_dna.medium_and_texture else "",
            ]
        ).lower()
        if craft.dark_outline_ratio >= 0.08 and any(
            k in line_corpus for k in ("lineless", "no outlines", "without outlines", "无轮廓线")
        ):
            warnings.append(
                f"CV-Semantic mismatch: CV dark_outline_ratio is strong ({craft.dark_outline_ratio:.2f}), "
                "but semantic description claims lineless/no outlines."
            )
        if craft.dark_outline_ratio <= 0.025 and any(
            k in line_corpus for k in ("heavy black ink outlines", "thick black outlines", "bold ink contours", "粗黑墨线勾边")
        ):
            warnings.append(
                f"CV-Semantic mismatch: CV dark_outline_ratio is near-zero ({craft.dark_outline_ratio:.2f}), "
                "but semantic description claims heavy black ink outlines."
            )
        if craft.flat_region_ratio >= 0.68 and any(
            k in corpus for k in ("heavy impasto", "thick oil brushstrokes", "coarse palette knife", "厚重油画堆砌")
        ):
            warnings.append(
                f"CV-Semantic mismatch: CV flat_region_ratio is very flat ({craft.flat_region_ratio:.2f}), "
                "but semantic description claims heavy impasto brushwork."
            )

    # Check palette ratio sanity (only when color palette was extracted)
    if has_color and style.cv_telemetry.palette:
        total_ratio = sum(s.ratio for s in style.cv_telemetry.palette)
        if not (0.90 <= total_ratio <= 1.10):
            warnings.append(f"CV palette ratios sum to {total_ratio:.2f} (expected ~1.00).")

    return warnings


def validate_style_ir(style: StyleIR, strict_leakage: bool = True) -> ValidationResult:
    """Run all static validation gates (Schema, Subject Leakage, Dimension Contamination, CV Consistency)."""
    errors: list[str] = []
    warnings: list[str] = []

    # Gate 1: Re-validate Pydantic model invariants
    try:
        StyleIR.model_validate(style.model_dump())
    except Exception as exc:  # pragma: no cover
        errors.append(f"Schema validation failed: {exc}")

    # Gate 2: Subject Leakage Linter
    leaks = find_subject_leaks(style)
    for leak in leaks:
        msg = (
            f"Subject leakage in {leak.field_path}: matched '{leak.matched_term}' "
            f"from stripped_subjects['{leak.stripped_subject}']"
        )
        if leak.severity == "error" and strict_leakage:
            errors.append(msg)
        else:
            warnings.append(msg)

    # Gate 2B: Unselected-Dimension Contamination Guard (e.g. HEX/color bleed when color_value excluded)
    dim_errs, dim_warns = _check_unselected_color_contamination(style)
    if strict_leakage:
        errors.extend(dim_errs)
    else:
        warnings.extend(dim_errs)
    warnings.extend(dim_warns)

    # Gate 3: CV-Semantic Consistency
    warnings.extend(_check_cv_semantic_consistency(style))

    # Sanity check WCAG compliance recorded in design_projection (when present)
    if style.design_projection is not None and not style.design_projection.wcag_report.passes_aa:
        warnings.append(
            "Design projection did not meet WCAG AA contrast on all primary/secondary text tokens."
        )

    return ValidationResult(
        passed=len(errors) == 0,
        errors=errors,
        warnings=warnings,
    )
