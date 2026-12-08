"""End-to-end tests for the Typer CLI and stdio MCP Server tools & resources."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from stylepack.cli.main import app
from stylepack.mcp_server.server import create_mcp_server


def test_cli_full_workflow(
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STYLEPACK_HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()

    # version & schema
    res_ver = runner.invoke(app, ["version"])
    assert res_ver.exit_code == 0 and "stylepack" in res_ver.stdout

    res_schema = runner.invoke(app, ["schema", "--kind", "draft"])
    assert res_schema.exit_code == 0
    assert "prompt_seeds" in res_schema.stdout

    # cv
    cv_out = tmp_path / "cv_bundle.json"
    res_cv = runner.invoke(app, ["cv", str(neon_dark_image), "--rubric", "-o", str(cv_out)])
    assert res_cv.exit_code == 0
    assert cv_out.is_file()

    # build
    draft_path = tmp_path / "draft.json"
    draft_path.write_text(json.dumps(sample_neon_draft, ensure_ascii=False), encoding="utf-8")
    res_build = runner.invoke(
        app, ["build", str(draft_path), "--cv", str(cv_out), "--scope", "local"]
    )
    assert res_build.exit_code == 0, res_build.stdout

    # list & search
    res_list = runner.invoke(app, ["list", "--json"])
    assert res_list.exit_code == 0
    listed = json.loads(res_list.stdout)
    assert len(listed) == 1 and listed[0]["id"] == "neon-rain-analog"

    res_search = runner.invoke(app, ["search", "霓虹", "--json"])
    assert res_search.exit_code == 0
    assert len(json.loads(res_search.stdout)) == 1

    # show css & apply
    res_css = runner.invoke(app, ["show", "neon-rain-analog", "--format", "css"])
    assert res_css.exit_code == 0 and "--sp-bg:" in res_css.stdout

    res_apply = runner.invoke(
        app,
        ["apply", "neon-rain-analog", "--subject", "a brass compass", "--target", "midjourney", "--ar", "16:9"],
    )
    assert res_apply.exit_code == 0
    assert "a brass compass" in res_apply.stdout and "--ar 16:9" in res_apply.stdout

    # refine fork
    res_ref = runner.invoke(
        app,
        ["refine", "neon-rain-analog", "--polarity", "light", "--as-variant", "neon-light"],
    )
    assert res_ref.exit_code == 0

    # verify scaffold
    res_ver_scaf = runner.invoke(app, ["verify", "neon-rain-analog", "--json"])
    assert res_ver_scaf.exit_code == 0
    assert json.loads(res_ver_scaf.stdout)["status"] == "needs_test_image"

    # export & import
    zip_out = tmp_path / "exported.stylepack.zip"
    res_exp = runner.invoke(app, ["export", "neon-rain-analog", "-o", str(zip_out)])
    assert res_exp.exit_code == 0 and zip_out.is_file()

    res_imp = runner.invoke(app, ["import", str(zip_out), "--scope", "global", "--overwrite"])
    assert res_imp.exit_code == 0


def test_mcp_server_tools_and_resources(
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    server = create_mcp_server(
        global_root=tmp_path / "mcp_global",
        project_dir=tmp_path / "mcp_proj",
    )
    handlers = server._stylepack_handlers

    # Stage 1: cv_analyze_images
    prep = handlers["cv_analyze_images"]([str(neon_dark_image)], intent_hints="focus on color")
    assert "cv_telemetry" in prep and "semantic_draft_schema" in prep

    # Stage 3: save_style_pack
    saved = handlers["save_style_pack"](
        semantic_draft=sample_neon_draft,
        cv_telemetry=prep["cv_telemetry"],
        scope="local",
    )
    assert saved["style_id"] == "neon-rain-analog"
    assert saved["validation"]["passed"] is True
    assert saved["wcag_report"]["passes_aa"] is True

    # search & get
    found = handlers["search_styles"](query="胶片")
    assert found["count"] == 1

    got = handlers["get_style"](style_id="neon-rain-analog", include_targets=True)
    assert "--sp-bg:" in got["tokens_css"]

    # apply for image & design
    applied_img = handlers["apply_style"](
        style_id="neon-rain-analog",
        subject="a glass lighthouse",
        target="natural",
        intensity="strong",
    )
    assert "a glass lighthouse" in applied_img["prompt"]

    applied_ui = handlers["apply_style"](
        style_id="neon-rain-analog",
        subject="SaaS analytics dashboard",
        target="design",
    )
    assert "--sp-accent:" in applied_ui["tokens_css"]

    # refine
    refined = handlers["refine_style"](
        style_id="neon-rain-analog",
        polarity="light",
        as_variant="neon-mcp-light",
    )
    assert refined["parent_id"] == "neon-rain-analog"
    assert refined["theme_polarity"] == "light"

    # verify scaffold
    ver = handlers["verify_style"](style_id="neon-rain-analog")
    assert ver["status"] == "needs_test_image"

    # Resources
    idx_json = json.loads(handlers["resource_index"]())
    assert len(idx_json["styles"]) == 2
    assert "neon-rain-analog" in handlers["resource_style_json"]("neon-rain-analog")
    assert "雨夜霓虹胶片风" in handlers["resource_style_md"]("neon-rain-analog")
    assert "--sp-bg:" in handlers["resource_tokens_css"]("neon-rain-analog")
    assert "WCAG" in handlers["resource_design_brief"]("neon-rain-analog")
