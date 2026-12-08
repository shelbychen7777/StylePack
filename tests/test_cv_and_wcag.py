"""Unit tests for OKLCH color math, deterministic CV analyzer, and WCAG Design Token projection."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from stylepack.compilers.design_tokens import build_design_projection
from stylepack.cv.analyzer import analyze_images, canonical_aspect_ratio
from stylepack.cv.color_math import (
    contrast_ratio,
    hex_to_oklch,
    oklch_to_hex,
    palette_distance,
    relative_luminance,
)
from stylepack.schema.ir import SemanticDraft


def test_oklch_roundtrip_and_gamut_clamping() -> None:
    for hx in ("#0B101B", "#00D4C8", "#FF3E7F", "#F4EFE6", "#FFFFFF", "#000000"):
        L, C, H = hex_to_oklch(hx)
        reconstructed = oklch_to_hex(L, C, H)
        L2, C2, H2 = hex_to_oklch(reconstructed)
        assert abs(L - L2) < 0.015
        assert abs(C - C2) < 0.015

    # Extreme out-of-gamut chroma must clamp cleanly to a valid #RRGGBB without crashing
    clamped = oklch_to_hex(0.75, 0.95, 145.0)
    assert len(clamped) == 7 and clamped.startswith("#")


def test_wcag_contrast_math() -> None:
    assert abs(contrast_ratio("#000000", "#FFFFFF") - 21.0) < 0.01
    assert abs(contrast_ratio("#FFFFFF", "#FFFFFF") - 1.0) < 0.001
    assert relative_luminance("#000000") == 0.0
    assert abs(relative_luminance("#FFFFFF") - 1.0) < 1e-6


def test_canonical_aspect_ratio() -> None:
    assert canonical_aspect_ratio(1920, 1080) == "16:9"
    assert canonical_aspect_ratio(1024, 1024) == "1:1"
    assert canonical_aspect_ratio(1080, 1920) == "9:16"
    assert canonical_aspect_ratio(1600, 1200) == "4:3"


def test_single_image_cv_neon_dark(neon_dark_image: Path) -> None:
    cv = analyze_images([neon_dark_image])
    assert cv.image_count == 1
    assert cv.dominant_aspect_ratio == "16:9"
    assert cv.tone_profile.key == "low-key"
    assert cv.tone_profile.median_luminance < 0.20
    assert cv.texture_metrics.high_freq_grain > 0.15
    assert len(cv.palette) >= 3
    # Area ratios should sum near 1.0
    assert abs(sum(sw.ratio for sw in cv.palette) - 1.0) < 0.03
    # Vivid cyan/magenta accents should be captured by chroma-weighted k-means++
    max_chroma = max(sw.chroma for sw in cv.palette)
    assert max_chroma > 0.12
    assert cv.multi_image_consistency is None


def test_single_image_cv_pastel_light(pastel_light_image: Path) -> None:
    cv = analyze_images([pastel_light_image])
    assert cv.dominant_aspect_ratio == "1:1"
    assert cv.tone_profile.key == "high-key"
    assert cv.tone_profile.median_luminance > 0.62
    assert "#F4EFE6" in {sw.hex for sw in cv.palette}
    assert cv.saturation_stats.profile in ("achromatic", "muted")
    assert cv.texture_metrics.high_freq_grain < 0.05


def test_multi_image_cv_consensus(neon_dark_image: Path, neon_dark_image_2: Path) -> None:
    cv = analyze_images([neon_dark_image, neon_dark_image_2])
    assert cv.image_count == 2
    assert len(cv.sources) == 2
    assert cv.multi_image_consistency is not None
    assert cv.multi_image_consistency.palette_stability > 0.5
    assert len(cv.multi_image_consistency.consistent_hexes) >= 2


def test_palette_distance_self_is_zero() -> None:
    pal = [("#0B101B", 0.6), ("#00D4C8", 0.25), ("#FF3E7F", 0.15)]
    assert palette_distance(pal, pal) < 1e-6
    far = [("#F8F6F0", 0.7), ("#D8C7B4", 0.3)]
    assert palette_distance(pal, far) > 0.25


@pytest.mark.parametrize("polarity", ["dark", "light", "high-contrast"])
def test_wcag_design_projection_guarantees_legibility(
    neon_dark_image: Path,
    pastel_light_image: Path,
    sample_neon_draft: dict[str, Any],
    polarity: str,
) -> None:
    draft = SemanticDraft.model_validate(sample_neon_draft)
    for img_path in (neon_dark_image, pastel_light_image):
        cv = analyze_images([img_path])
        dp = build_design_projection(
            cv=cv,
            visual_dna=draft.visual_dna,
            hints=draft.design_hints,
            polarity_override=polarity,  # type: ignore[arg-type]
        )
        sem = dp.semantic_colors
        assert dp.theme_polarity == polarity
        assert dp.wcag_report.passes_aa is True
        assert contrast_ratio(sem.text_primary, sem.bg) >= 7.0
        assert contrast_ratio(sem.text_secondary, sem.bg) >= 4.5
        assert contrast_ratio(sem.accent, sem.bg) >= 3.0
        assert contrast_ratio(sem.accent_on_accent, sem.accent) >= 4.5
