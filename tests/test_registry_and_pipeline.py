"""Integration tests for dual-scope registry, pipeline, refine, archive, verify, and mocked BYOK providers."""

from __future__ import annotations

import base64
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image

from stylepack.core.pipeline import StylePackPipeline
from stylepack.providers.gemini import GeminiVLMProvider
from stylepack.providers.openai_compat import OpenAICompatVLMProvider
from stylepack.registry.archive import export_style_pack, import_style_pack
from stylepack.registry.store import StyleRegistry


def _make_pipeline(tmp_path: Path) -> StylePackPipeline:
    reg = StyleRegistry(
        global_root=tmp_path / "global_styles",
        local_root=tmp_path / "project" / ".styles",
    )
    return StylePackPipeline(registry=reg)


def test_host_agent_collaborative_flow_and_files(
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    pipe = _make_pipeline(tmp_path)
    prep = pipe.prepare_host_extraction([neon_dark_image], intent_hints="突出色彩光影")
    assert "cv_telemetry" in prep
    assert "extraction_rubric" in prep
    assert "semantic_draft_schema" in prep

    style, pack_dir, val = pipe.build_from_draft(
        draft=sample_neon_draft,
        cv_telemetry=prep["cv_telemetry"],
        scope="global",
        keep_refs=False,
    )
    assert val.passed is True
    assert (pack_dir / "style.json").is_file()
    assert (pack_dir / "STYLE.md").is_file()
    assert (pack_dir / "swatch.png").is_file()
    assert (pack_dir / "targets" / "image" / "natural.md").is_file()
    assert (pack_dir / "targets" / "image" / "midjourney.txt").is_file()
    assert (pack_dir / "targets" / "image" / "sdxl.json").is_file()
    assert (pack_dir / "targets" / "design" / "tokens.json").is_file()
    assert (pack_dir / "targets" / "design" / "tokens.css").is_file()
    assert (pack_dir / "targets" / "design" / "design-brief.md").is_file()
    # By default refs/ MUST NOT exist
    assert not (pack_dir / "refs").exists()
    assert (pipe.registry.global_root / "index.json").is_file()


def test_dual_scope_override_and_search(
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    pipe = _make_pipeline(tmp_path)
    cv = pipe.prepare_host_extraction([neon_dark_image])["cv_telemetry"]

    pipe.build_from_draft(draft=sample_neon_draft, cv_telemetry=cv, scope="global")
    local_draft = dict(sample_neon_draft)
    local_draft["name"] = "项目定制霓虹风"
    pipe.build_from_draft(draft=local_draft, cv_telemetry=cv, scope="local")

    # Project-local must override global when scope='all'
    loaded, _, scope_found = pipe.registry.load_style("neon-rain-analog", scope="all")
    assert scope_found == "local"
    assert loaded.meta.name == "项目定制霓虹风"

    # Search works for both Chinese and English keywords
    assert len(pipe.registry.search_styles("胶片")) == 1
    assert len(pipe.registry.search_styles("neo-noir")) == 1
    assert len(pipe.registry.search_styles("nonexistent-xyz")) == 0


def test_refine_inplace_and_variant_fork(
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    pipe = _make_pipeline(tmp_path)
    cv = pipe.prepare_host_extraction([neon_dark_image])["cv_telemetry"]
    pipe.build_from_draft(draft=sample_neon_draft, cv_telemetry=cv, scope="local")

    # In-place parametric refine bumps version 1 -> 2
    v2, _, _ = pipe.refine(
        "neon-rain-analog",
        overrides={"tags+": "refined-tag", "visual_dna.medium_and_texture.surface_grain": "ultra fine"},
    )
    assert v2.meta.version == 2
    assert v2.meta.parent_id is None
    assert "refined-tag" in v2.meta.tags

    # Fork light variant records parent_id and recalculates WCAG for light theme
    light, light_dir, _ = pipe.refine(
        "neon-rain-analog",
        polarity="light",
        overrides={"name": "雨夜霓虹浅色版"},
        as_variant="neon-rain-light",
    )
    assert light.meta.id == "neon-rain-light"
    assert light.meta.parent_id == "neon-rain-analog"
    assert light.meta.version == 1
    assert light.design_projection.theme_polarity == "light"
    assert light.design_projection.wcag_report.passes_aa is True
    assert (light_dir / "targets" / "design" / "tokens.css").is_file()


def test_keep_refs_and_export_strips_refs_by_default(
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    pipe = _make_pipeline(tmp_path)
    cv = pipe.prepare_host_extraction([neon_dark_image])["cv_telemetry"]
    style, pack_dir, _ = pipe.build_from_draft(
        draft=sample_neon_draft,
        cv_telemetry=cv,
        scope="local",
        keep_refs=True,
        ref_image_paths=[neon_dark_image],
    )
    assert (pack_dir / "refs" / "ref_01.png").is_file()
    assert (pack_dir / "refs" / ".gitignore").is_file()
    assert style.meta.sources[0].ref_path == "refs/ref_01.png"

    # Default export strips refs/
    zip_clean = export_style_pack(pack_dir, tmp_path / "clean.stylepack.zip", include_refs=False)
    with zipfile.ZipFile(zip_clean, "r") as zf:
        names = zf.namelist()
        assert "style.json" in names
        assert not any(n.startswith("refs/") for n in names)

    # Export with include_refs=True retains refs/
    zip_with_refs = export_style_pack(pack_dir, tmp_path / "full.stylepack.zip", include_refs=True)
    with zipfile.ZipFile(zip_with_refs, "r") as zf:
        assert any(n.startswith("refs/ref_01.png") for n in zf.namelist())

    # Import into fresh global scope
    imported, imp_dir = import_style_pack(zip_clean, pipe.registry, scope="global")
    assert imported.meta.id == "neon-rain-analog"
    assert not (imp_dir / "refs").exists()


def test_roundtrip_verify_scaffold_and_evaluation(
    neon_dark_image: Path,
    neon_dark_image_2: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
) -> None:
    pipe = _make_pipeline(tmp_path)
    cv = pipe.prepare_host_extraction([neon_dark_image])["cv_telemetry"]
    pipe.build_from_draft(draft=sample_neon_draft, cv_telemetry=cv, scope="local")

    # 1. Scaffold mode (no test image yet)
    scaf = pipe.verify("neon-rain-analog")
    assert scaf["status"] == "needs_test_image"
    assert scaf["neutral_subject"]
    assert "cat" not in scaf["neutral_subject"].lower()
    assert "judge_rubric" in scaf

    # 2. Evaluate with test image + Host-Agent vlm_scores
    res = pipe.verify(
        "neon-rain-analog",
        test_image_path=neon_dark_image_2,
        vlm_scores={
            "palette_fidelity": 0.91,
            "lighting_atmosphere": 0.88,
            "medium_texture": 0.86,
            "subject_isolation": 1.0,
            "notes": "Strong color and grain transfer with zero source subject leakage.",
            "suggested_patches": [],
        },
    )
    assert res["status"] == "completed"
    assert res["report"]["passed"] is True
    assert res["report"]["delta_e_ok"] is not None
    assert Path(res["report_path"]).is_file()

    # Score is persisted into style.json & index.json
    reloaded, _, _ = pipe.registry.load_style("neon-rain-analog")
    assert reloaded.meta.verification.roundtrip is not None
    assert reloaded.meta.verification.roundtrip.passed is True


def test_byok_providers_mocked_http(
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draft_json_text = json.dumps(sample_neon_draft, ensure_ascii=False)

    # Mock Gemini REST response
    def gemini_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == "fake-gemini-key"
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": draft_json_text}]}}]},
        )

    orig_client = httpx.Client

    def mock_gemini_client(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = httpx.MockTransport(gemini_handler)
        return orig_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", mock_gemini_client)

    pipe = _make_pipeline(tmp_path)
    g_provider = GeminiVLMProvider(api_key="fake-gemini-key", model="gemini-2.5-flash")
    style_g, _, _ = pipe.extract_autonomous([neon_dark_image], provider=g_provider, scope="global")
    assert style_g.meta.extraction.mode == "byok"
    assert style_g.meta.extraction.provider == "gemini"

    # Mock OpenAI-compatible REST response
    def openai_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("authorization") == "Bearer fake-oa-key"
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": f"```json\n{draft_json_text}\n```"}}]},
        )

    def mock_openai_client(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = httpx.MockTransport(openai_handler)
        return orig_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", mock_openai_client)
    oa_provider = OpenAICompatVLMProvider(
        api_key="fake-oa-key", base_url="https://mock.local/v1", model="gpt-4o-mini"
    )
    style_oa, _, _ = pipe.extract_autonomous(
        [neon_dark_image],
        provider=oa_provider,
        style_id="neon-openai-copy",
        scope="local",
    )
    assert style_oa.meta.id == "neon-openai-copy"
    assert style_oa.meta.extraction.provider == "openai-compat"


def test_rubric_template_normalization_and_auto_repair(
    neon_dark_image: Path,
    sample_neon_draft: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from stylepack.cv.analyzer import analyze_images
    from stylepack.providers.base import build_extraction_rubric, normalize_semantic_draft_dict

    cv = analyze_images([neon_dark_image])
    rubric = build_extraction_rubric(cv=cv, language="zh-CN")
    for required_key in (
        '"harmony"',
        '"temperature"',
        '"contrast_character"',
        '"lighting"',
        '"medium_and_texture"',
        '"composition_and_geometry"',
        '"atmosphere_and_semantics"',
        '"stripped_subjects"',
        '"prompt_seeds"',
    ):
        assert required_key in rubric

    # Alias normalization recovers wrapped dicts, renamed sections, and suitable_for aliases
    aliased = {
        "SemanticDraft": {
            "name": sample_neon_draft["name"],
            "summary": sample_neon_draft["summary"],
            "suitable_for": ["ui", "illustration"],
            "visual_dna": {
                "color_system": sample_neon_draft["visual_dna"]["color_system"],
                "lighting_and_atmosphere": sample_neon_draft["visual_dna"]["lighting"],
                "medium": sample_neon_draft["visual_dna"]["medium_and_texture"],
                "composition": sample_neon_draft["visual_dna"]["composition_and_geometry"],
                "atmosphere": sample_neon_draft["visual_dna"]["atmosphere_and_semantics"],
                "constraints": sample_neon_draft["visual_dna"]["constraints"],
            },
            "prompt_seeds": sample_neon_draft["prompt_seeds"],
            "design_hints": {"preferred_polarity": "dark mode"},
        }
    }
    norm = normalize_semantic_draft_dict(aliased)
    assert norm["suitable_for"] == ["web_ui", "image_gen"]
    assert norm["design_hints"]["preferred_polarity"] == "dark"
    assert "lighting" in norm["visual_dna"] and "medium_and_texture" in norm["visual_dna"]

    # Automatic 1-retry schema self-repair when attempt #1 returns mismatched keys
    calls = {"count": 0}
    bad_first_reply = json.dumps(
        {
            "name": "破损草稿",
            "summary": "缺少嵌套字段",
            "visual_dna": {
                "color_system": {"palette": [{"role": "dominant"}], "palette_notes": "经典补色对比"},
                "constraints": {"positive_invariants": ["high contrast"], "stripped_subjects": ["cat"]},
            },
            "prompt_seeds": sample_neon_draft["prompt_seeds"],
        },
        ensure_ascii=False,
    )
    good_second_reply = json.dumps(sample_neon_draft, ensure_ascii=False)

    def repair_handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        body_text = bad_first_reply if calls["count"] == 1 else good_second_reply
        if calls["count"] == 2:
            req_text = request.content.decode("utf-8")
            assert "visual_dna.color_system.harmony" in req_text or "Pydantic validation errors" in req_text
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": body_text}]}}]},
        )

    orig_client = httpx.Client

    def mock_client(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = httpx.MockTransport(repair_handler)
        return orig_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", mock_client)
    pipe = _make_pipeline(tmp_path)
    g_provider = GeminiVLMProvider(api_key="fake-key", model="gemini-2.5-flash")
    style, _, val = pipe.extract_autonomous([neon_dark_image], provider=g_provider, scope="local")
    assert calls["count"] == 2
    assert val.passed is True
    assert style.meta.id == "neon-rain-analog"


def test_registry_sanitizes_windows_batch_trailing_quote(tmp_path: Path) -> None:
    dirty_project = f'{tmp_path / "MyProject"}"'
    reg = StyleRegistry(project_dir=dirty_project)
    assert '"' not in str(reg.local_root)
    assert reg.local_root == (tmp_path / "MyProject").resolve() / ".styles"


def test_gemini_list_models_and_image_error_handling(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from stylepack.providers.gemini import GeminiImageGenProvider, list_gemini_models

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "models/gemini-2.5-flash"},
                        {"name": "models/gemini-3.1-flash-image"},
                    ]
                },
            )
        if ":predict" in request.url.path:
            img_buf = io.BytesIO()
            Image.new("RGB", (32, 32), (20, 40, 80)).save(img_buf, format="PNG")
            b64 = base64.b64encode(img_buf.getvalue()).decode("ascii")
            return httpx.Response(200, json={"predictions": [{"bytesBase64Encoded": b64}]})
        return httpx.Response(
            404,
            json={"error": {"message": "models/gemini-3.8-flash-image is not found"}},
        )

    orig_client = httpx.Client

    def mock_client(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = httpx.MockTransport(handler)
        return orig_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", mock_client)

    models = list_gemini_models(api_key="fake-key")
    assert "gemini-3.1-flash-image" in models
    assert "gemini-2.5-flash" in models

    # Leading models/ prefix is stripped cleanly
    p_ok = GeminiImageGenProvider(api_key="fake-key", model="models/imagen-3.0-generate-002")
    assert p_ok.model_name == "imagen-3.0-generate-002"
    saved = p_ok.generate_image("test teapot", tmp_path / "out.png")
    assert saved.is_file()

    # Friendly error message on 404
    p_bad = GeminiImageGenProvider(api_key="fake-key", model="gemini-3.8-flash-image")
    with pytest.raises(RuntimeError, match="拉取可用模型"):
        p_bad.generate_image("test teapot", tmp_path / "fail.png")
