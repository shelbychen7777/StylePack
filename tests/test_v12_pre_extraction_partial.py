"""Comprehensive tests for v1.2 Pre-Extraction 8-Pillar Selection, Grayscale Masking, Partial Packs, Overlays & Adaptive Verify."""

from __future__ import annotations

import base64
import io
import json
import os
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from PIL import Image
from typer.testing import CliRunner

from stylepack.cli.main import app
from stylepack.core.pipeline import StylePackPipeline
from stylepack.cv.analyzer import analyze_images
from stylepack.mcp_server.server import create_mcp_server
from stylepack.providers.base import build_extraction_rubric, encode_image_base64
from stylepack.providers.gemini import GeminiVLMProvider
from stylepack.registry.store import StyleRegistry


@pytest.fixture()
def line_only_draft() -> dict[str, Any]:
    """Pure line_edge partial SemanticDraft with zero color mentions."""
    return {
        "id": "pure-gpen-linework",
        "name": "纯 G 笔手绘墨线风",
        "language": "zh-CN",
        "summary": "专注锋利顿挫的 G 笔轮廓线与方向性排线语法，不含任何原图色彩绑定。",
        "tags": ["纯线条", "墨线", "G笔", "linework-only", "ink-contours"],
        "suitable_for": ["image_gen", "poster"],
        "visual_dna": {
            "line_and_edge": {
                "outline_presence": "crisp hand-inked dip-pen black outlines",
                "line_weight_behavior": "expressive tapered thick-to-thin contour strokes",
                "edge_treatment": "sharp graphic ink boundaries",
                "hatching_or_contour_craft": "tight directional cross-hatching along volume folds",
            },
            "constraints": {
                "positive_invariants": [
                    "expressive tapered G-pen contour line weight",
                    "crisp directional cross-hatching",
                ],
                "negative_avoid": ["lineless soft blur", "fuzzy airbrush edges"],
                "stripped_subjects": ["cat", "scroll", "ninja"],
            },
        },
        "prompt_seeds": {
            "line_edge_en": "expressive hand-inked G-pen contours with dynamic tapered line weight and tight directional cross-hatching",
            "line_edge_zh": "锋利顿挫的 G 笔手绘墨线与紧致方向性排线",
            "negative_en": "lineless blur, fuzzy soft edges",
        },
    }


@pytest.fixture()
def color_only_draft() -> dict[str, Any]:
    """Pure color_value partial SemanticDraft for complementary stacking."""
    return {
        "id": "cyber-teal-palette",
        "name": "赛博青洋红纯色板",
        "language": "zh-CN",
        "summary": "深靛蓝基底配高饱和青色与洋红焦点色系。",
        "tags": ["纯配色", "霓虹色板", "color-only"],
        "suitable_for": ["image_gen", "web_ui", "ppt"],
        "visual_dna": {
            "color_system": {
                "harmony": "split-complementary cyan and magenta on midnight indigo",
                "temperature": "cool dark base with vibrant neon accents",
                "contrast_character": "deep indigo shadows against luminous accents",
                "palette_notes": "深蓝黑基底配青/洋红点缀。",
            },
            "constraints": {
                "positive_invariants": ["midnight-indigo base with cyan (#00D4C8) and magenta (#FF3E7F) accents"],
                "negative_avoid": ["washed-out beige"],
                "stripped_subjects": ["alleyway"],
            },
        },
        "prompt_seeds": {
            "color_value_en": "midnight-indigo base (#0B101B) accented with luminous cyan (#00D4C8) and magenta (#FF3E7F)",
            "negative_en": "washed-out beige, muddy brown",
        },
    }


def test_grayscale_masking_and_color_contamination_linter(
    neon_dark_image: Path,
    line_only_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    # 1. CV with include_color=False masks palette & chromatic tints completely
    cv = analyze_images([neon_dark_image], include_color=False)
    assert cv.color_masked is True
    assert cv.palette == []
    assert cv.craft_metrics is not None
    assert cv.craft_metrics.shadow_tint == "masked"
    assert cv.craft_metrics.highlight_tint == "masked"

    # 2. encode_image_base64(..., grayscale=True) outputs physically achromatic pixels (R==G==B)
    b64, _ = encode_image_base64(neon_dark_image, grayscale=True)
    decoded = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
    arr = np.asarray(decoded, dtype=np.int16)
    # JPEG compression can introduce +/-1 rounding, max channel diff stays near 0
    assert int(np.max(np.abs(arr[..., 0] - arr[..., 1]))) <= 2
    assert int(np.max(np.abs(arr[..., 1] - arr[..., 2]))) <= 2

    # 3. Rubric hides palette and injects CRITICAL COLOR BAN
    rubric = build_extraction_rubric(cv, selected_dimensions=["line_edge"])
    assert "CRITICAL COLOR BAN" in rubric
    assert '"line_edge_en"' in rubric
    assert '"color_value_en"' not in rubric

    # 4. Building a clean line-only partial pack skips tokens.css and renders monochrome swatch.png
    reg = StyleRegistry(global_root=tmp_path / "g", local_root=tmp_path / "l")
    pipe = StylePackPipeline(registry=reg)
    style, pack_dir, val = pipe.build_from_draft(
        draft=line_only_draft,
        cv_telemetry=cv,
        selected_dimensions=["line_edge"],
        scope="local",
    )
    assert val.passed is True
    assert style.meta.pack_kind == "partial"
    assert style.meta.extracted_dimensions == ["line_edge"]
    assert style.design_projection is None
    assert (pack_dir / "swatch.png").is_file()
    assert not (pack_dir / "targets" / "design" / "tokens.css").exists()

    # 5. Color contamination gate blocks stray #HEX codes in a color-excluded pack!
    bad_hex_draft = json.loads(json.dumps(line_only_draft))
    bad_hex_draft["prompt_seeds"]["line_edge_en"] = "crisp G-pen ink lines over #FF3E7F accent"
    with pytest.raises(ValueError, match="Color contamination"):
        pipe.build_from_draft(
            draft=bad_hex_draft,
            cv_telemetry=cv,
            selected_dimensions=["line_edge"],
            scope="local",
        )

    # Chromatic word in line-only pack triggers clear contamination warning
    warn_color_draft = json.loads(json.dumps(line_only_draft))
    warn_color_draft["id"] = "line-warn-test"
    warn_color_draft["prompt_seeds"]["line_edge_en"] = "crisp tapered ink lines with vibrant orange glow"
    _, _, val_w = pipe.build_from_draft(
        draft=warn_color_draft,
        cv_telemetry=cv,
        selected_dimensions=["line_edge"],
        scope="local",
    )
    assert val_w.passed is True
    assert any("Color contamination hint" in w for w in val_w.warnings)


def test_byok_line_only_sends_grayscale_and_strips_extra_branches(
    neon_dark_image: Path,
    line_only_draft: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Even if a chatty VLM tries to return color_system & color_value_en, normalizer strips them!
    chatty_reply = json.loads(json.dumps(line_only_draft))
    chatty_reply["visual_dna"]["color_system"] = {
        "harmony": "neon",
        "temperature": "cool",
        "contrast_character": "high",
        "palette_notes": "should be stripped",
    }
    chatty_reply["prompt_seeds"]["color_value_en"] = "cyan #00D4C8 and magenta #FF3E7F"

    seen_gray = {"ok": False}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        img_b64 = body["contents"][0]["parts"][0]["inlineData"]["data"]
        im = Image.open(io.BytesIO(base64.b64decode(img_b64))).convert("RGB")
        arr = np.asarray(im, dtype=np.int16)
        assert int(np.max(np.abs(arr[..., 0] - arr[..., 2]))) <= 2
        seen_gray["ok"] = True
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(chatty_reply, ensure_ascii=False)}]}}]},
        )

    orig_client = httpx.Client

    def mock_client(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = httpx.MockTransport(handler)
        return orig_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", mock_client)

    reg = StyleRegistry(global_root=tmp_path / "g", local_root=tmp_path / "l")
    pipe = StylePackPipeline(registry=reg)
    provider = GeminiVLMProvider(api_key="fake-key", model="gemini-2.5-flash")
    style, _, val = pipe.extract_autonomous(
        [neon_dark_image],
        provider=provider,
        preset="line_only",
        scope="local",
    )
    assert seen_gray["ok"] is True
    assert val.passed is True
    assert style.visual_dna.color_system is None
    assert style.prompt_seeds.color_value_en is None
    assert style.design_projection is None


def test_overlay_stacking_custom_direction_and_adaptive_verify(
    neon_dark_image: Path,
    neon_dark_image_2: Path,
    line_only_draft: dict[str, Any],
    color_only_draft: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STYLEPACK_HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)

    reg = StyleRegistry(global_root=tmp_path / "home" / "styles", project_dir=tmp_path)
    pipe = StylePackPipeline(registry=reg)

    # Build pure line pack + pure color pack
    cv_line = analyze_images([neon_dark_image], include_color=False)
    cv_color = analyze_images([neon_dark_image], include_color=True)
    pipe.build_from_draft(draft=line_only_draft, cv_telemetry=cv_line, preset="line_only", scope="local")
    pipe.build_from_draft(draft=color_only_draft, cv_telemetry=cv_color, selected_dimensions=["color_value"], scope="local")

    # 1. Pure line pack + custom user color direction (active user control!)
    res_custom = pipe.apply(
        "pure-gpen-linework",
        subject="a ceramic teapot",
        custom_direction="Morandi muted sage and warm cream palette, soft morning light",
    )
    assert "G-pen contours" in res_custom["prompt"]
    assert "Morandi muted sage" in res_custom["prompt"]
    assert "#00D4C8" not in res_custom["prompt"]

    # 2. Orthogonal Lego stacking: Line Pack + Overlay Color Pack!
    res_stack = pipe.apply(
        "pure-gpen-linework",
        subject="a ceramic teapot",
        overlay_style_ids=["cyber-teal-palette"],
    )
    assert "G-pen contours" in res_stack["prompt"]
    assert "#00D4C8" in res_stack["prompt"]
    assert res_stack["overlay_style_ids"] == ["cyber-teal-palette"]

    # 3. Adaptive Round-Trip Verify on line-only pack: skips palette_fidelity & DeltaE_OK!
    rt = pipe.verify(
        "pure-gpen-linework",
        test_image_path=neon_dark_image_2,
        vlm_scores={
            "form_and_line_fidelity": 0.92,
            "subject_isolation": 1.0,
            "notes": "Clean linework transfer regardless of colors.",
        },
        scope="local",
    )
    rep = rt["report"]
    assert rep["passed"] is True
    assert rep["palette_fidelity"] is None
    assert rep["delta_e_ok"] is None
    assert rep["form_and_line_fidelity"] == 0.92
    assert rep["overall_score"] >= 0.90

    # 4. CLI & MCP overlay + custom direction
    runner = CliRunner()
    cli_res = runner.invoke(
        app,
        [
            "apply",
            "pure-gpen-linework",
            "--subject",
            "a lantern",
            "--overlay",
            "cyber-teal-palette",
            "--custom",
            "gentle mist",
        ],
    )
    assert cli_res.exit_code == 0
    assert "G-pen contours" in cli_res.stdout
    assert "#00D4C8" in cli_res.stdout
    assert "gentle mist" in cli_res.stdout

    mcp = create_mcp_server(global_root=tmp_path / "home" / "styles", project_dir=tmp_path)
    mcp_res = mcp._stylepack_handlers["apply_style"](
        style_id="pure-gpen-linework",
        subject="a lantern",
        overlay_style_ids=["cyber-teal-palette"],
        custom_direction="gentle mist",
    )
    assert "#00D4C8" in mcp_res["prompt"] and "gentle mist" in mcp_res["prompt"]

    # 5. Studio UI: ExtractTab preset 'line_only' + VerifyTab overlay & custom direction (offscreen Qt)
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

    # Preset line_only switches ExtractTab to grayscale mode
    win.extract_tab._apply_preset("line_only")
    assert win.extract_tab.selected_pillars() == ["line_edge"]
    assert "灰度防串味" in win.extract_tab.color_mode_badge.text()

    # Select line-only pack -> RefineTab & LivePreview handle design_projection=None gracefully
    win._load_selected_entry("pure-gpen-linework", "local")
    assert "无色彩专项包" in win.refine_tab.live_preview.wcag_badge.text()

    # VerifyTab custom direction & overlay combo update live prompt
    win.verify_tab.custom_edit.setText("pastel lavender wash")
    idx_ov = win.verify_tab.overlay_combo.findData("cyber-teal-palette")
    assert idx_ov >= 0
    win.verify_tab.overlay_combo.setCurrentIndex(idx_ov)
    live_p = win.verify_tab.prompt_out.toPlainText()
    assert "G-pen contours" in live_p
    assert "#00D4C8" in live_p
    assert "pastel lavender wash" in live_p
    win.close()
