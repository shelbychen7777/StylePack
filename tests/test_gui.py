"""Offscreen PySide6 GUI tests covering Studio startup, live accent/polarity WCAG tuning, leakage linter, and verify tab."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PySide6 = pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from stylepack.core.pipeline import StylePackPipeline  # noqa: E402
from stylepack.gui.main_window import StylePackStudioWindow  # noqa: E402
from stylepack.gui.theme import STUDIO_QSS  # noqa: E402
from stylepack.registry.store import StyleRegistry  # noqa: E402


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    app.setStyleSheet(STUDIO_QSS)
    return app


def test_studio_window_loads_and_tunes_live(
    qapp: QApplication,
    neon_dark_image: Path,
    neon_dark_image_2: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    global_root = tmp_path / "global_styles"
    project_dir = tmp_path / "workspace"
    reg = StyleRegistry(global_root=global_root, project_dir=project_dir)
    pipe = StylePackPipeline(registry=reg)

    prep = pipe.prepare_host_extraction([neon_dark_image])
    pipe.build_from_draft(draft=sample_neon_draft, cv_telemetry=prep["cv_telemetry"], scope="local")

    win = StylePackStudioWindow(
        global_root=global_root,
        project_dir=project_dir,
        config_path=tmp_path / "gui_config.json",
    )
    win.show()
    qapp.processEvents()
    assert win.style_list.count() == 1
    assert win._selected_id == "neon-rain-analog"
    assert win.refine_tab._draft_style is not None

    # 1. Interactive Polarity Toggle -> live WCAG recalc & preview update
    win.refine_tab._on_polarity_clicked("light")
    assert win.refine_tab._draft_style.design_projection.theme_polarity == "light"
    assert win.refine_tab._draft_style.design_projection.wcag_report.passes_aa is True
    assert "--sp-bg:" in win.refine_tab.live_preview.css_view.toPlainText()

    # 2. Interactive Accent Swatch Click -> live accent override
    win.refine_tab._on_accent_selected("#00D4C8")
    assert win.refine_tab._accent_override == "#00D4C8"
    assert win.refine_tab._draft_style.design_projection.wcag_report.passes_aa is True

    # 3. Live Subject Leakage Traffic-Light Guardrail
    win.refine_tab.core_en.setPlainText("35mm cinema photo of nocturnal cats")
    assert win.refine_tab.lint_badge.objectName() == "BadgeError"
    assert win.refine_tab.lint_detail.isVisible() is True

    # Fix leak -> green pass badge returns
    win.refine_tab.core_en.setPlainText("35mm anamorphic cinema still photography")
    assert win.refine_tab.lint_badge.objectName() == "BadgePass"

    # 4. Fork variant directly from GUI
    win.refine_tab._persist_changes(as_variant="neon-gui-light")
    assert win.style_list.count() == 2

    # 5. Prompt Playground & Verify Tab
    win.verify_tab.subject_edit.setText("a glass compass on marble")
    win.verify_tab.dialect_combo.setCurrentText("midjourney")
    win.verify_tab._set_intensity("strong")
    prompt_txt = win.verify_tab.prompt_out.toPlainText()
    assert "a glass compass on marble" in prompt_txt and "--stylize 600" in prompt_txt

    # Drag/load test image triggers live OKLAB DeltaE readout
    win.verify_tab.test_canvas.set_image(neon_dark_image_2)
    win.verify_tab._on_test_image_loaded(str(neon_dark_image_2))
    assert "ΔE_OK:" in win.verify_tab.delta_e_lbl.text()

    win.close()


def test_partial_colorless_pack_clears_stale_ppt_and_ui_preview(
    qapp: QApplication,
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Switching from a full color pack to a colorless partial pack must refresh both UI & PPT slides."""
    from stylepack.schema.ir import LineEdgeDNA, PromptSeeds, SemanticDraft, StyleConstraints, VisualDNA

    global_root = tmp_path / "global_styles"
    project_dir = tmp_path / "workspace"
    reg = StyleRegistry(global_root=global_root, project_dir=project_dir)
    pipe = StylePackPipeline(registry=reg)

    # 1) Full color pack
    prep_full = pipe.prepare_host_extraction([neon_dark_image])
    full_style, full_dir, _ = pipe.build_from_draft(
        draft=sample_neon_draft, cv_telemetry=prep_full["cv_telemetry"], scope="local"
    )

    # 2) Colorless partial pack (line_only)
    prep_part = pipe.prepare_host_extraction([neon_dark_image], preset="line_only")
    part_draft = SemanticDraft(
        id="pure-ink-line-only",
        name="纯线条手绘专项",
        summary="仅提取粗细变化的墨线轮廓，完全不锁色彩。",
        visual_dna=VisualDNA(
            line_and_edge=LineEdgeDNA(
                outline_presence="crisp hand-inked dark outlines",
                line_weight_behavior="dynamic tapered G-pen weight",
                edge_treatment="hard graphic ink cut",
            ),
            constraints=StyleConstraints(
                positive_invariants=["tapered G-pen outer ink lines"],
                negative_avoid=["lineless 3D CGI"],
                stripped_subjects=["cat"],
            ),
        ),
        prompt_seeds=PromptSeeds(
            line_edge_en="tapered variable-weight G-pen ink outlines, crisp graphic edges",
            negative_en="lineless 3D render, airbrush blur",
        ),
    )
    part_style, part_dir, _ = pipe.build_from_draft(
        draft=part_draft, cv_telemetry=prep_part["cv_telemetry"], preset="line_only", scope="local"
    )

    win = StylePackStudioWindow(
        global_root=global_root,
        project_dir=project_dir,
        config_path=tmp_path / "gui_config.json",
    )
    win.show()

    # Load full color pack first -> PPT slide reflects full pack
    win.refine_tab.load_style(full_style, full_dir, "local")
    qapp.processEvents()
    lp = win.refine_tab.live_preview
    assert full_style.meta.name in lp.ppt_title.text()
    assert full_style.meta.id.upper() in lp.ppt_footer.text()

    # Switch to colorless partial pack -> PPT slide & Web UI must clear ALL stale full-pack state
    win.refine_tab.load_style(part_style, part_dir, "local")
    qapp.processEvents()
    assert part_style.meta.name in lp.ppt_title.text()
    assert full_style.meta.name not in lp.ppt_title.text()
    assert "PURE-INK-LINE-ONLY" in lp.ppt_footer.text()
    assert full_style.meta.id.upper() not in lp.ppt_footer.text()
    assert lp.ppt_stat_big.text() == "1 / 8"
    assert "线条边缘" in lp.wcag_detail.text()
    assert "tapered G-pen outer ink lines" in lp.ppt_left_b.text()

    win.close()


def test_verify_tab_lightbox_zoom_and_image_download(
    qapp: QApplication,
    neon_dark_image: Path,
    neon_dark_image_2: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Verify tab supports click-to-zoom lightbox (zoom in/out/1:1/fit) and full-res image download."""
    from PIL import Image
    from stylepack.gui.widgets.image_lightbox import save_image_copy

    global_root = tmp_path / "global_styles"
    project_dir = tmp_path / "workspace"
    reg = StyleRegistry(global_root=global_root, project_dir=project_dir)
    pipe = StylePackPipeline(registry=reg)
    prep = pipe.prepare_host_extraction([neon_dark_image])
    pipe.build_from_draft(draft=sample_neon_draft, cv_telemetry=prep["cv_telemetry"], scope="local")

    win = StylePackStudioWindow(
        global_root=global_root,
        project_dir=project_dir,
        config_path=tmp_path / "gui_config.json",
    )
    win.show()
    qapp.processEvents()

    tc = win.verify_tab.test_canvas
    assert tc.download_btn is not None
    assert tc.zoom_btn.isEnabled() is False
    assert tc.download_btn.isEnabled() is False

    # Load test image -> actions enable & lightbox opens with zoom controls
    tc.set_image(neon_dark_image_2)
    qapp.processEvents()
    assert tc.zoom_btn.isEnabled() is True
    assert tc.download_btn.isEnabled() is True
    assert tc.img_lbl._clickable is True

    dlg = tc.create_lightbox()
    assert dlg is not None
    dlg.show()
    qapp.processEvents()

    dlg.reset_actual_size()
    assert abs(dlg.current_zoom_ratio() - 1.0) < 1e-3
    assert dlg.zoom_lbl.text() == "100%"

    dlg.zoom_in()
    assert dlg.current_zoom_ratio() > 1.15
    dlg.zoom_out()
    assert abs(dlg.current_zoom_ratio() - 1.0) < 0.05
    dlg.fit_to_window()
    dlg.close()

    # Download PNG copy directly from canvas + JPEG conversion helper
    out_png = tmp_path / "downloads" / "saved_test.png"
    saved_png = tc.download_current_image(dest_path=out_png)
    assert saved_png == out_png and out_png.is_file()
    with Image.open(out_png) as im_p, Image.open(neon_dark_image_2) as im_src:
        assert im_p.size == im_src.size

    out_jpg = tmp_path / "downloads" / "saved_test.jpg"
    save_image_copy(neon_dark_image_2, out_jpg)
    assert out_jpg.is_file()
    with Image.open(out_jpg) as im_j:
        assert im_j.format == "JPEG"

    win.close()


def test_sidebar_delete_style_and_clear_scope(
    qapp: QApplication,
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Sidebar supports deleting a single style pack and clearing a scope safely."""
    global_root = tmp_path / "global_styles"
    project_dir = tmp_path / "workspace"
    reg = StyleRegistry(global_root=global_root, project_dir=project_dir)
    pipe = StylePackPipeline(registry=reg)

    prep = pipe.prepare_host_extraction([neon_dark_image])
    d1 = dict(sample_neon_draft, id="pack-alpha", name="风格甲")
    d2 = dict(sample_neon_draft, id="pack-beta", name="风格乙")
    d3 = dict(sample_neon_draft, id="pack-gamma", name="风格丙")
    pipe.build_from_draft(draft=d1, cv_telemetry=prep["cv_telemetry"], scope="local")
    pipe.build_from_draft(draft=d2, cv_telemetry=prep["cv_telemetry"], scope="local")
    pipe.build_from_draft(draft=d3, cv_telemetry=prep["cv_telemetry"], scope="local")

    # Put an unrelated file inside .styles/ to verify clear_scope never deletes non-pack files
    unrelated = reg.local_root / "README_KEEP.txt"
    unrelated.write_text("keep me", encoding="utf-8")

    win = StylePackStudioWindow(
        global_root=global_root,
        project_dir=project_dir,
        config_path=tmp_path / "gui_config.json",
    )
    win.show()
    qapp.processEvents()
    assert win.style_list.count() == 3
    assert win.delete_btn.isEnabled() is True

    # 1) Delete a single style pack
    assert win.delete_style_entry("pack-alpha", "local", confirm=False) is True
    qapp.processEvents()
    assert win.style_list.count() == 2
    assert not (reg.local_root / "pack-alpha").exists()
    assert win._selected_id in {"pack-beta", "pack-gamma"}
    assert win.delete_btn.isEnabled() is True

    # 2) Clear remaining local scope -> list empties, panels reset, unrelated file preserved
    removed = win.clear_library_scope("local", confirm=False)
    qapp.processEvents()
    assert removed == 2
    assert win.style_list.count() == 0
    assert win._selected_id is None
    assert win.delete_btn.isEnabled() is False
    assert win.refine_tab._draft_style is None
    assert unrelated.is_file()

    win.close()
