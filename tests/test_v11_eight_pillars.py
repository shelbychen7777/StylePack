"""Tests for StylePack v1.1: 8-pillar Style IR, CV CraftMetrics, 5-module selective compilation & Studio toggles."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image
from typer.testing import CliRunner

from stylepack.cli.main import app
from stylepack.compilers.dimensions import derive_smart_negatives, resolve_active_dimensions
from stylepack.compilers.image_midjourney import compile_midjourney_prompt
from stylepack.compilers.image_natural import compile_natural_prompt
from stylepack.compilers.image_sdxl import compile_sdxl_prompt
from stylepack.core.pipeline import StylePackPipeline
from stylepack.cv.analyzer import analyze_images
from stylepack.mcp_server.server import create_mcp_server
from stylepack.registry.store import StyleRegistry
from stylepack.schema.ir import StyleIR
from stylepack.validation.validator import validate_style_ir


@pytest.fixture()
def inked_manga_synthetic(tmp_path: Path) -> Path:
    """Synthetic flat-colored illustration with crisp black ink outlines and wide open warm paper margins."""
    h, w = 240, 240
    img = np.zeros((h, w, 3), dtype=np.uint8)
    # Warm off-white paper canvas
    img[:, :] = [236, 234, 220]
    # Centered cel-shaded graphic shapes with crisp dark ink outlines
    for y0, y1, x0, x1, fill in [
        (55, 130, 60, 145, [115, 110, 72]),
        (95, 185, 105, 185, [215, 96, 36]),
    ]:
        img[y0:y1, x0:x1] = fill
        # 4px black ink border
        img[y0 : y0 + 4, x0:x1] = [18, 18, 16]
        img[y1 - 4 : y1, x0:x1] = [18, 18, 16]
        img[y0:y1, x0 : x0 + 4] = [18, 18, 16]
        img[y0:y1, x1 - 4 : x1] = [18, 18, 16]
        # Internal hatching lines
        for hy in range(y0 + 12, y1 - 8, 10):
            img[hy : hy + 2, x0 + 8 : x0 + 36] = [20, 20, 18]
    p = tmp_path / "inked_manga.png"
    Image.fromarray(img, mode="RGB").save(p)
    return p


@pytest.fixture()
def warm_hi_cool_shadow_img(tmp_path: Path) -> Path:
    """Synthetic image with deep cool-indigo shadows and warm-cream highlights."""
    h, w = 160, 160
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:80, :] = [18, 26, 68]  # cool indigo shadow
    img[80:, :] = [248, 238, 206]  # warm cream highlight
    p = tmp_path / "tint_test.png"
    Image.fromarray(img, mode="RGB").save(p)
    return p


@pytest.fixture()
def v11_full_draft(sample_neon_draft: dict[str, Any]) -> dict[str, Any]:
    d = copy.deepcopy(sample_neon_draft)
    d["id"] = "v11-ink-artbook"
    d["visual_dna"]["medium_and_texture"]["primary_medium"] = "Japanese manga ink and alcohol marker illustration"
    d["visual_dna"]["medium_and_texture"]["shading_paradigm"] = "hard-edge cel two-tone with transparent marker washes"
    d["visual_dna"]["form_and_stylization"] = {
        "abstraction_level": "expressive semi-stylized shonen graphic",
        "proportion_character": "dynamic foreshortened energetic silhouettes",
        "silhouette_and_anatomy": "crisp angular folds",
        "distortion_or_exaggeration": "dramatic wide-angle foreshortening",
    }
    d["visual_dna"]["line_and_edge"] = {
        "outline_presence": "crisp hand-inked black G-pen outlines",
        "line_weight_behavior": "dynamic tapered thick-to-thin strokes",
        "edge_treatment": "hard crisp ink boundaries",
        "hatching_or_contour_craft": "tight directional cross-hatching",
    }
    d["visual_dna"]["detail_economy"] = {
        "density_distribution": "intricate focal clusters against clean open cream margins",
        "focal_vs_simplified_contrast": "dense hatching at focal joints vs broad flat washes",
        "negative_space_role": "generous warm paper breathing margins",
        "surface_clutter_tolerance": "low clean editorial restraint",
    }
    d["visual_dna"]["constraints"]["negative_avoid"] = []
    d["prompt_seeds"]["form_line_en"] = "crisp hand-inked G-pen black outlines with tapered weight, angular graphic silhouettes"
    d["prompt_seeds"]["detail_shading_en"] = "hard-edge cel marker washes, intricate focal clusters balanced by clean open paper negative space"
    d["prompt_seeds"]["negative_en"] = "blurry low-res"
    return d


def test_cv_craft_metrics_flat_outline_and_tints(
    pastel_light_image: Path,
    inked_manga_synthetic: Path,
    warm_hi_cool_shadow_img: Path,
) -> None:
    cv_flat = analyze_images([pastel_light_image])
    assert cv_flat.craft_metrics is not None
    assert cv_flat.craft_metrics.flat_region_ratio > 0.70
    assert cv_flat.craft_metrics.dark_outline_ratio < 0.02

    cv_ink = analyze_images([inked_manga_synthetic])
    assert cv_ink.craft_metrics is not None
    assert cv_ink.craft_metrics.dark_outline_ratio > 0.08
    assert cv_ink.craft_metrics.margin_openness > 0.85
    assert cv_ink.craft_metrics.detail_concentration > 0.30

    cv_tint = analyze_images([warm_hi_cool_shadow_img])
    assert cv_tint.craft_metrics is not None
    assert cv_tint.craft_metrics.shadow_tint == "cool-indigo"
    assert cv_tint.craft_metrics.highlight_tint == "warm-cream"


def test_v11_selective_dimensions_and_smart_negatives(
    inked_manga_synthetic: Path,
    v11_full_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    reg = StyleRegistry(global_root=tmp_path / "g", local_root=tmp_path / "l")
    pipe = StylePackPipeline(registry=reg)
    cv = analyze_images([inked_manga_synthetic])

    style, pack_dir, val = pipe.build_from_draft(draft=v11_full_draft, cv_telemetry=cv, scope="local")
    assert val.passed is True
    assert "线条与边缘语法" in (pack_dir / "STYLE.md").read_text(encoding="utf-8")
    assert "平涂色块占比" in (pack_dir / "STYLE.md").read_text(encoding="utf-8")

    # Full 5-module natural prompt front-loads medium & line_form before composition
    p_full = compile_natural_prompt(style, subject="a ceramic vase", intensity="balanced")
    assert "Line & form grammar:" in p_full
    assert p_full.index("Line & form grammar:") < p_full.index("Lighting & palette:")
    # Auto-derived anti-AI-slop negatives for cel/marker + clean margins
    negs = derive_smart_negatives(style, resolve_active_dimensions(), lang="en")
    assert any("3D CGI" in n for n in negs)
    assert any("clutter" in n.lower() for n in negs)

    # Selective transfer: exclude line_form and composition_detail
    p_color_only = compile_natural_prompt(
        style,
        subject="a ceramic vase",
        exclude_dimensions=["line_form", "composition_detail"],
    )
    assert "Line & form grammar:" not in p_color_only
    assert "Composition & detail economy:" not in p_color_only
    assert "Lighting & palette:" in p_color_only

    # Midjourney & SDXL honor include_dimensions
    mj = compile_midjourney_prompt(style, subject="a ceramic vase", include_dimensions=["color_light", "texture"])
    assert "G-pen" not in mj
    sdxl = compile_sdxl_prompt(style, subject="a ceramic vase", include_dimensions=["medium", "line_form"])
    assert sdxl["active_dimensions"] == ["medium", "line_form"]
    assert "G-pen" in sdxl["positive"]


def test_v11_leakage_and_craft_consistency_validation(
    inked_manga_synthetic: Path,
    v11_full_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    reg = StyleRegistry(global_root=tmp_path / "g", local_root=tmp_path / "l")
    pipe = StylePackPipeline(registry=reg)
    cv = analyze_images([inked_manga_synthetic])

    # Subject leak in new form_line_en field MUST be blocked
    leaky = copy.deepcopy(v11_full_draft)
    leaky["prompt_seeds"]["form_line_en"] = "tapered G-pen outlines framing energetic cats"
    with pytest.raises(ValueError, match="form_line_en"):
        pipe.build_from_draft(draft=leaky, cv_telemetry=cv, scope="local")

    # Claiming lineless on a strongly dark-outlined image triggers Gate 3 warning
    contradict = copy.deepcopy(v11_full_draft)
    contradict["visual_dna"]["line_and_edge"]["outline_presence"] = "completely lineless soft edges"
    style_c, _, val_c = pipe.build_from_draft(draft=contradict, cv_telemetry=cv, scope="local")
    assert val_c.passed is True
    assert any("dark_outline_ratio" in w for w in val_c.warnings)
    assert style_c.meta.verification.static_warnings


def test_v10_backward_compatibility_and_5dim_verify(
    neon_dark_image: Path,
    neon_dark_image_2: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    reg = StyleRegistry(global_root=tmp_path / "g", local_root=tmp_path / "l")
    pipe = StylePackPipeline(registry=reg)
    cv = analyze_images([neon_dark_image])

    # Simulate legacy v1.0 CV telemetry without craft_metrics
    legacy_cv_dict = cv.model_dump(mode="json")
    legacy_cv_dict.pop("craft_metrics", None)
    style, _, val = pipe.build_from_draft(draft=sample_neon_draft, cv_telemetry=legacy_cv_dict, scope="local")
    assert val.passed is True
    assert style.cv_telemetry.craft_metrics is None
    assert style.visual_dna.form_and_stylization is None
    res = pipe.apply(style.meta.id, "a teapot", exclude_dimensions=["composition_detail"])
    assert "a teapot" in res["prompt"]

    # Upgraded 5-dim Round-Trip verification with craft_deltas
    style2, _, _ = pipe.build_from_draft(
        draft=sample_neon_draft,
        cv_telemetry=cv,
        style_id="neon-v11-rt",
        scope="local",
    )
    rt = pipe.verify(
        style2.meta.id,
        test_image_path=neon_dark_image_2,
        vlm_scores={
            "palette_fidelity": 0.90,
            "lighting_atmosphere": 0.88,
            "medium_texture": 0.86,
            "form_and_line_fidelity": 0.92,
            "subject_isolation": 1.0,
            "notes": "5-dim verified",
        },
        scope="local",
    )
    assert rt["report"]["form_and_line_fidelity"] == 0.92
    assert rt["report"]["craft_deltas"] is not None
    assert "flat_region_diff" in rt["report"]["craft_deltas"]


def test_cli_mcp_and_studio_dimension_toggles(
    inked_manga_synthetic: Path,
    v11_full_draft: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STYLEPACK_HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)

    reg = StyleRegistry(global_root=tmp_path / "home" / "styles", project_dir=tmp_path)
    pipe = StylePackPipeline(registry=reg)
    cv = analyze_images([inked_manga_synthetic])
    pipe.build_from_draft(draft=v11_full_draft, cv_telemetry=cv, scope="local")

    # CLI --exclude
    runner = CliRunner()
    res = runner.invoke(
        app,
        ["apply", "v11-ink-artbook", "--subject", "a bridge", "--exclude", "line_form,composition_detail"],
    )
    assert res.exit_code == 0
    assert "Line & form grammar:" not in res.stdout

    # MCP apply_style exclude_dimensions
    mcp = create_mcp_server(global_root=tmp_path / "home" / "styles", project_dir=tmp_path)
    out = mcp._stylepack_handlers["apply_style"](
        style_id="v11-ink-artbook",
        subject="a bridge",
        exclude_dimensions=["line_form"],
    )
    assert "line_form" not in out["active_dimensions"]
    assert "Line & form grammar:" not in out["prompt"]

    # Studio VerifyTab 5-module toggle pills (offscreen Qt)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from stylepack.gui.main_window import StylePackStudioWindow

    qapp = QApplication.instance() or QApplication([])
    win = StylePackStudioWindow(
        global_root=tmp_path / "home" / "styles",
        project_dir=tmp_path,
        config_path=tmp_path / "gui_config.json",
    )
    win.show()
    qapp.processEvents()
    assert "Line & form grammar:" in win.verify_tab.prompt_out.toPlainText()
    win.verify_tab.dim_buttons["line_form"].setChecked(False)
    win.verify_tab._on_dim_toggled("line_form")
    assert "Line & form grammar:" not in win.verify_tab.prompt_out.toPlainText()
    win.close()
