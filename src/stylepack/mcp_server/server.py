"""StylePack stdio MCP Server (compatible with mcp >= 2.0 MCPServer and mcp 1.x FastMCP)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Optional

from stylepack.compilers.design_brief import compile_design_brief
from stylepack.compilers.design_tokens import compile_tokens_css, compile_tokens_json
from stylepack.compilers.markdown_brief import compile_style_md
from stylepack.core.pipeline import StylePackPipeline
from stylepack.providers.base import (
    resolve_image_provider_from_env,
    resolve_vlm_provider_from_env,
)
from stylepack.registry.store import ScopeChoice, SearchScope, StyleRegistry
from stylepack.schema.ir import IntensityLevel, ThemePolarity

try:
    from mcp.server.mcpserver import MCPServer as _MCPServerClass
except ImportError:  # pragma: no cover - mcp 1.x fallback
    from mcp.server.fastmcp import FastMCP as _MCPServerClass  # type: ignore[no-redef]


MCP_INSTRUCTIONS = (
    "StylePack extracts transferable visual styles from 1..N images into structured Style Packs "
    "for image generation models (Gemini/GPT Image/Flux/Midjourney/SDXL) and UI/PPT/Poster design Agents. "
    "For zero-API-key extraction inside a multimodal Host Agent, call `cv_analyze_images` first, "
    "inspect the image(s) alongside the returned CV telemetry & rubric to build a SemanticDraft JSON "
    "(keeping stripped_subjects out of prompt_seeds), then call `save_style_pack`."
)


def create_mcp_server(
    global_root: Optional[str | Path] = None,
    project_dir: Optional[str | Path] = None,
) -> Any:
    """Create and configure a StylePack MCP Server instance with all tools and resources."""
    registry = StyleRegistry(global_root=global_root, project_dir=project_dir)
    pipeline = StylePackPipeline(registry=registry)

    mcp = _MCPServerClass(name="stylepack", instructions=MCP_INSTRUCTIONS)

    @mcp.tool(
        description=(
            "Stage 1 (Host-Agent Collaborative Mode): Run deterministic OKLCH CV analysis on 1..N "
            "reference images. Pass `selected_dimensions` (subset of 8 pillars) or `preset` "
            "(full/line_only/line_and_form/composition_only/color_and_light/texture_medium) to extract "
            "a focused partial Style Pack (color palette is masked automatically when color_value is excluded)."
        )
    )
    def cv_analyze_images(
        image_paths: list[str],
        intent_hints: Optional[str] = None,
        language: str = "zh-CN",
        selected_dimensions: Optional[list[str]] = None,
        preset: Optional[str] = None,
    ) -> dict[str, Any]:
        return pipeline.prepare_host_extraction(
            image_paths=image_paths,
            intent_hints=intent_hints,
            language=language,
            selected_dimensions=selected_dimensions,
            preset=preset,
        )

    @mcp.tool(
        description=(
            "Stage 3 (Host-Agent Collaborative Mode): Validate a Host-Agent-extracted SemanticDraft "
            "against CV telemetry, Subject Leakage Linter, and Unselected-Dimension Color Contamination guard, "
            "compile targets + swatch.png, and save to the Style Pack registry."
        )
    )
    def save_style_pack(
        semantic_draft: dict[str, Any],
        cv_telemetry: dict[str, Any],
        style_id: Optional[str] = None,
        name: Optional[str] = None,
        selected_dimensions: Optional[list[str]] = None,
        preset: Optional[str] = None,
        scope: ScopeChoice = "global",
        keep_refs: bool = False,
        ref_image_paths: Optional[list[str]] = None,
        intent_hints: Optional[str] = None,
        strict_leakage: bool = True,
        polarity_override: Optional[ThemePolarity] = None,
    ) -> dict[str, Any]:
        style, pack_dir, val = pipeline.build_from_draft(
            draft=semantic_draft,
            cv_telemetry=cv_telemetry,
            style_id=style_id,
            name=name,
            mode="host_agent",
            intent_hints=intent_hints,
            selected_dimensions=selected_dimensions,
            preset=preset,
            scope=scope,
            keep_refs=keep_refs,
            ref_image_paths=ref_image_paths,
            strict_leakage=strict_leakage,
            polarity_override=polarity_override,
        )
        return {
            "style_id": style.meta.id,
            "name": style.meta.name,
            "version": style.meta.version,
            "pack_kind": style.meta.pack_kind,
            "extracted_dimensions": style.meta.extracted_dimensions,
            "scope": scope,
            "pack_dir": str(pack_dir),
            "swatch_path": str(pack_dir / "swatch.png"),
            "theme_polarity": style.design_projection.theme_polarity if style.design_projection else None,
            "wcag_report": style.design_projection.wcag_report.model_dump(mode="json") if style.design_projection else None,
            "validation": {
                "passed": val.passed,
                "errors": val.errors,
                "warnings": val.warnings,
            },
        }

    @mcp.tool(
        description=(
            "Autonomous BYOK Extraction: Supports pre-extraction 8-pillar selection (`selected_dimensions` or `preset`). "
            "When `color_value` is excluded, images are desaturated to grayscale before VLM analysis to prevent color bleed."
        )
    )
    def extract_style(
        image_paths: list[str],
        name: Optional[str] = None,
        style_id: Optional[str] = None,
        intent_hints: Optional[str] = None,
        selected_dimensions: Optional[list[str]] = None,
        preset: Optional[str] = None,
        language: str = "zh-CN",
        provider: Optional[str] = None,
        model: Optional[str] = None,
        scope: ScopeChoice = "global",
        keep_refs: bool = False,
    ) -> dict[str, Any]:
        vlm = resolve_vlm_provider_from_env(provider=provider, model=model)
        style, pack_dir, val = pipeline.extract_autonomous(
            image_paths=image_paths,
            provider=vlm,
            style_id=style_id,
            name=name,
            intent_hints=intent_hints,
            selected_dimensions=selected_dimensions,
            preset=preset,
            language=language,
            scope=scope,
            keep_refs=keep_refs,
        )
        return {
            "style_id": style.meta.id,
            "name": style.meta.name,
            "version": style.meta.version,
            "pack_kind": style.meta.pack_kind,
            "extracted_dimensions": style.meta.extracted_dimensions,
            "provider": f"{vlm.provider_name}/{vlm.model_name}",
            "pack_dir": str(pack_dir),
            "warnings": val.warnings,
        }

    @mcp.tool(
        description=(
            "Search and filter saved Style Packs across project-local (./.styles) and global registries "
            "by Chinese/English keywords, tags, suitability (image_gen/web_ui/ppt/poster), or polarity."
        )
    )
    def search_styles(
        query: str = "",
        scope: SearchScope = "all",
        tag: Optional[str] = None,
        suitable_for: Optional[str] = None,
        polarity: Optional[str] = None,
    ) -> dict[str, Any]:
        entries = registry.search_styles(
            query=query,
            scope=scope,
            tag=tag,
            suitable_for=suitable_for,
            polarity=polarity,
        )
        return {
            "count": len(entries),
            "styles": [e.model_dump(mode="json") for e in entries],
        }

    @mcp.tool(
        description="Inspect a saved Style Pack by ID, returning its canonical Style IR and optional compiled targets."
    )
    def get_style(
        style_id: str,
        scope: SearchScope = "all",
        include_targets: bool = False,
    ) -> dict[str, Any]:
        style, pack_dir, found_scope = registry.load_style(style_id, scope=scope)
        res: dict[str, Any] = {
            "style_id": style.meta.id,
            "scope": found_scope,
            "pack_dir": str(pack_dir),
            "style": style.model_dump(mode="json"),
        }
        if include_targets:
            res["style_md"] = compile_style_md(style)
            res["tokens_css"] = compile_tokens_css(style)
            res["tokens_json"] = compile_tokens_json(style)
            res["design_brief"] = compile_design_brief(style)
        return res

    @mcp.tool(
        description=(
            "Dynamically apply a saved Style Pack onto a target subject or design task, compiling for "
            "'natural', 'midjourney', 'sdxl', 'design', or 'all'. Supports stacking complementary partial packs "
            "via `overlay_style_ids` (e.g. line-pack + color-pack) and injecting user-controlled `custom_direction`."
        )
    )
    def apply_style(
        style_id: str,
        subject: str,
        target: Literal["natural", "midjourney", "sdxl", "design", "all"] = "natural",
        intensity: IntensityLevel = "balanced",
        lang: Literal["en", "zh"] = "en",
        aspect_ratio: Optional[str] = None,
        include_dimensions: Optional[list[str]] = None,
        exclude_dimensions: Optional[list[str]] = None,
        overlay_style_ids: Optional[list[str]] = None,
        custom_direction: Optional[str] = None,
        scope: SearchScope = "all",
    ) -> dict[str, Any]:
        return pipeline.apply(
            style_id=style_id,
            subject=subject,
            target=target,
            intensity=intensity,
            lang=lang,
            aspect_ratio=aspect_ratio,
            include_dimensions=include_dimensions,
            exclude_dimensions=exclude_dimensions,
            overlay_style_ids=overlay_style_ids,
            custom_direction=custom_direction,
            scope=scope,
        )

    @mcp.tool(
        description=(
            "Refine an existing Style Pack via parametric overrides (dotted keys or polarity) and/or "
            "natural-language BYOK instruction. Pass `as_variant` to fork a child style with parent_id lineage."
        )
    )
    def refine_style(
        style_id: str,
        overrides: Optional[dict[str, str]] = None,
        instruction: Optional[str] = None,
        polarity: Optional[ThemePolarity] = None,
        as_variant: Optional[str] = None,
        provider: Optional[str] = None,
        scope: SearchScope = "all",
        target_scope: Optional[ScopeChoice] = None,
    ) -> dict[str, Any]:
        vlm = resolve_vlm_provider_from_env(provider=provider) if instruction else None
        updated, pack_dir, val = pipeline.refine(
            style_id=style_id,
            overrides=overrides,
            instruction=instruction,
            provider=vlm,
            polarity=polarity,
            as_variant=as_variant,
            scope=scope,
            target_scope=target_scope,
        )
        return {
            "style_id": updated.meta.id,
            "name": updated.meta.name,
            "version": updated.meta.version,
            "parent_id": updated.meta.parent_id,
            "pack_dir": str(pack_dir),
            "theme_polarity": updated.design_projection.theme_polarity if updated.design_projection else None,
            "wcag_report": updated.design_projection.wcag_report.model_dump(mode="json") if updated.design_projection else None,
            "warnings": val.warnings,
        }

    @mcp.tool(
        description=(
            "Run or scaffold opt-in Round-Trip Style Verification. Omit test_image_path (without an image_provider) "
            "to receive an orthogonal neutral subject + test prompt + judge rubric; pass test_image_path "
            "(and optional vlm_scores) to score CV OKLAB fidelity and save verify/report.json."
        )
    )
    def verify_style(
        style_id: str,
        test_image_path: Optional[str] = None,
        neutral_subject: Optional[str] = None,
        vlm_scores: Optional[dict[str, Any]] = None,
        target: Literal["natural", "midjourney", "sdxl"] = "natural",
        threshold: float = 0.80,
        provider: Optional[str] = None,
        image_provider: Optional[str] = None,
        scope: SearchScope = "all",
    ) -> dict[str, Any]:
        vlm = resolve_vlm_provider_from_env(provider=provider) if provider else None
        img_gen = resolve_image_provider_from_env(provider=image_provider) if image_provider else None
        return pipeline.verify(
            style_id=style_id,
            test_image_path=test_image_path,
            neutral_subject=neutral_subject,
            vlm_provider=vlm,
            image_provider=img_gen,
            vlm_scores=vlm_scores,
            target=target,
            threshold=threshold,
            scope=scope,
        )

    @mcp.resource(
        "stylepack://index",
        name="stylepack-index",
        description="Merged index.json of all project-local and global Style Packs",
        mime_type="application/json",
    )
    def resource_index() -> str:
        return registry.get_merged_index("all").model_dump_json(indent=2)

    @mcp.resource(
        "stylepack://styles/{style_id}/style.json",
        name="style-ir-json",
        description="Canonical Style IR JSON for a saved Style Pack",
        mime_type="application/json",
    )
    def resource_style_json(style_id: str) -> str:
        style, _, _ = registry.load_style(style_id, scope="all")
        return style.model_dump_json(indent=2)

    @mcp.resource(
        "stylepack://styles/{style_id}/STYLE.md",
        name="style-master-md",
        description="Human and Agent readable master STYLE.md brief",
        mime_type="text/markdown",
    )
    def resource_style_md(style_id: str) -> str:
        style, _, _ = registry.load_style(style_id, scope="all")
        return compile_style_md(style)

    @mcp.resource(
        "stylepack://styles/{style_id}/tokens.css",
        name="style-tokens-css",
        description="WCAG-calibrated CSS Custom Properties for UI/PPT reuse",
        mime_type="text/css",
    )
    def resource_tokens_css(style_id: str) -> str:
        style, _, _ = registry.load_style(style_id, scope="all")
        return compile_tokens_css(style)

    @mcp.resource(
        "stylepack://styles/{style_id}/design-brief.md",
        name="style-design-brief",
        description="Actionable UI / PPT / Poster Design Brief",
        mime_type="text/markdown",
    )
    def resource_design_brief(style_id: str) -> str:
        style, _, _ = registry.load_style(style_id, scope="all")
        return compile_design_brief(style)

    # Expose underlying references for direct programmatic testing
    mcp._stylepack_registry = registry  # type: ignore[attr-defined]
    mcp._stylepack_pipeline = pipeline  # type: ignore[attr-defined]
    mcp._stylepack_handlers = {  # type: ignore[attr-defined]
        "cv_analyze_images": cv_analyze_images,
        "save_style_pack": save_style_pack,
        "extract_style": extract_style,
        "search_styles": search_styles,
        "get_style": get_style,
        "apply_style": apply_style,
        "refine_style": refine_style,
        "verify_style": verify_style,
        "resource_index": resource_index,
        "resource_style_json": resource_style_json,
        "resource_style_md": resource_style_md,
        "resource_tokens_css": resource_tokens_css,
        "resource_design_brief": resource_design_brief,
    }
    return mcp


def main() -> None:
    server = create_mcp_server()
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
