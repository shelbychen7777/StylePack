"""StylePack CLI (Typer + Rich)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Literal, Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from stylepack import __version__
from stylepack.compilers.design_brief import compile_design_brief
from stylepack.compilers.design_tokens import compile_tokens_css, dump_tokens_json
from stylepack.compilers.markdown_brief import compile_style_md
from stylepack.core.pipeline import StylePackPipeline
from stylepack.providers.base import (
    resolve_image_provider_from_env,
    resolve_vlm_provider_from_env,
)
from stylepack.registry.archive import export_style_pack, import_style_pack
from stylepack.registry.store import ScopeChoice, SearchScope, StyleRegistry
from stylepack.schema.export_json_schema import (
    dumps_schema,
    get_semantic_draft_json_schema,
    get_style_ir_json_schema,
)
from stylepack.schema.ir import IntensityLevel, ThemePolarity

app = typer.Typer(
    name="stylepack",
    help="Extract transferable image styles into reusable Style Packs for AI Agents, image models, and UI/PPT design systems.",
    no_args_is_help=True,
)
console = Console()


def _get_pipeline(
    global_dir: Optional[Path] = None,
    project_dir: Optional[Path] = None,
) -> StylePackPipeline:
    reg = StyleRegistry(global_root=global_dir, project_dir=project_dir)
    return StylePackPipeline(registry=reg)


@app.command()
def version() -> None:
    """Show StylePack version."""
    typer.echo(f"stylepack {__version__}")


@app.command()
def schema(
    kind: Literal["draft", "ir"] = typer.Option("draft", "--kind", help="Schema kind: 'draft' (Stage 2 VLM) or 'ir' (canonical style.json)"),
) -> None:
    """Print JSON Schema for SemanticDraft or canonical StyleIR."""
    raw = get_semantic_draft_json_schema() if kind == "draft" else get_style_ir_json_schema()
    typer.echo(dumps_schema(raw))


@app.command()
def cv(
    images: list[Path] = typer.Argument(..., help="1..N reference image paths"),
    intent: Optional[str] = typer.Option(None, "--intent", help="Optional user intent hints for style boundary"),
    dims: Optional[str] = typer.Option(None, "--dims", help="Comma-separated pillars to extract (e.g. line_edge,composition_motifs)"),
    preset: Optional[str] = typer.Option(None, "--preset", help="Preset: full|line_only|line_and_form|composition_only|color_and_light|texture_medium"),
    lang: str = typer.Option("zh-CN", "--lang", help="Target metadata language"),
    include_rubric: bool = typer.Option(False, "--rubric", help="Include full Host-Agent extraction rubric & schema"),
    out: Optional[Path] = typer.Option(None, "-o", "--out", help="Write JSON output to file"),
) -> None:
    """Stage 1: Run deterministic local OKLCH CV analysis on 1..N images (masks color when color_value excluded)."""
    dim_list = [x.strip() for x in dims.split(",") if x.strip()] if dims else None
    pipe = _get_pipeline()
    prep = pipe.prepare_host_extraction(
        images, intent_hints=intent, language=lang, selected_dimensions=dim_list, preset=preset
    )
    payload = prep if include_rubric else prep["cv_telemetry"]
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        console.print(f"[green]CV telemetry saved to[/green] {out}")
    else:
        typer.echo(text)


@app.command()
def build(
    draft_json: Path = typer.Argument(..., help="Path to SemanticDraft JSON file"),
    cv_json: Path = typer.Option(..., "--cv", help="Path to CVTelemetry JSON produced by `stylepack cv`"),
    images: Optional[list[Path]] = typer.Option(None, "--image", help="Original image paths (only needed with --keep-refs)"),
    style_id: Optional[str] = typer.Option(None, "--id", help="Override style ID slug"),
    name: Optional[str] = typer.Option(None, "--name", help="Override style display name"),
    dims: Optional[str] = typer.Option(None, "--dims", help="Comma-separated extracted pillars"),
    preset: Optional[str] = typer.Option(None, "--preset", help="Optional extraction preset name"),
    scope: ScopeChoice = typer.Option("global", "--scope", help="Registry scope: global or local"),
    keep_refs: bool = typer.Option(False, "--keep-refs", help="Store downscaled source images inside isolated refs/"),
    no_strict_leakage: bool = typer.Option(False, "--no-strict-leakage", help="Downgrade subject/color leakage errors to warnings"),
    polarity: Optional[ThemePolarity] = typer.Option(None, "--polarity", help="Override UI design projection polarity"),
) -> None:
    """Stage 3: Validate SemanticDraft + CVTelemetry, run optional WCAG projection, compile targets, and save Style Pack."""
    draft_data = json.loads(draft_json.read_text(encoding="utf-8"))
    cv_bundle = json.loads(cv_json.read_text(encoding="utf-8"))
    cv_data = cv_bundle["cv_telemetry"] if ("cv_telemetry" in cv_bundle and "palette" not in cv_bundle) else cv_bundle
    dim_list = (
        [x.strip() for x in dims.split(",") if x.strip()]
        if dims
        else cv_bundle.get("selected_dimensions")
    )

    pipe = _get_pipeline()
    try:
        style, pack_dir, val = pipe.build_from_draft(
            draft=draft_data,
            cv_telemetry=cv_data,
            style_id=style_id,
            name=name,
            mode="host_agent",
            selected_dimensions=dim_list,
            preset=preset,
            scope=scope,
            keep_refs=keep_refs,
            ref_image_paths=images,
            strict_leakage=not no_strict_leakage,
            polarity_override=polarity,
        )
    except Exception as exc:
        console.print(f"[red]Build failed:[/red] {exc}")
        raise typer.Exit(code=1)

    pol_info = (
        f"Polarity: {style.design_projection.theme_polarity} | WCAG Primary: {style.design_projection.wcag_report.text_primary_on_bg}:1"
        if style.design_projection
        else f"Partial Pack ({', '.join(style.meta.extracted_dimensions)}) · Color-Free"
    )
    console.print(
        Panel.fit(
            f"[bold green]Style Pack Built[/bold green]\n"
            f"ID: [cyan]{style.meta.id}[/cyan] (v{style.meta.version}, {style.meta.pack_kind})\n"
            f"Name: {style.meta.name}\n"
            f"Path: {pack_dir}\n"
            f"{pol_info}\n"
            f"Warnings: {len(val.warnings)}",
            title="stylepack build",
        )
    )
    for w in val.warnings:
        console.print(f"[yellow]WARN:[/yellow] {w}")


@app.command()
def extract(
    images: list[Path] = typer.Argument(..., help="1..N reference image paths"),
    name: Optional[str] = typer.Option(None, "--name", help="Optional display name"),
    style_id: Optional[str] = typer.Option(None, "--id", help="Optional slug ID"),
    intent: Optional[str] = typer.Option(None, "--intent", help="Optional extraction intent hints"),
    dims: Optional[str] = typer.Option(None, "--dims", help="Comma-separated pillars to extract (e.g. line_edge,form_stylization)"),
    preset: Optional[str] = typer.Option(None, "--preset", help="Preset: full|line_only|line_and_form|composition_only|color_and_light|texture_medium"),
    lang: str = typer.Option("zh-CN", "--lang", help="Metadata language (default zh-CN)"),
    provider: Optional[str] = typer.Option(None, "--provider", help="BYOK VLM provider: gemini or openai"),
    model: Optional[str] = typer.Option(None, "--model", help="Override VLM model name"),
    base_url: Optional[str] = typer.Option(None, "--base-url", help="Override OpenAI-compatible base URL"),
    scope: ScopeChoice = typer.Option("global", "--scope", help="Registry scope: global or local"),
    keep_refs: bool = typer.Option(False, "--keep-refs", help="Keep downscaled reference images in refs/"),
    no_strict_leakage: bool = typer.Option(False, "--no-strict-leakage", help="Allow subject/color leakage warnings"),
) -> None:
    """Autonomous BYOK extraction supporting pre-extraction 8-pillar focus & grayscale color masking."""
    dim_list = [x.strip() for x in dims.split(",") if x.strip()] if dims else None
    pipe = _get_pipeline()
    try:
        vlm = resolve_vlm_provider_from_env(provider=provider, model=model, base_url=base_url)
        style, pack_dir, val = pipe.extract_autonomous(
            image_paths=images,
            provider=vlm,
            style_id=style_id,
            name=name,
            intent_hints=intent,
            language=lang,
            selected_dimensions=dim_list,
            preset=preset,
            scope=scope,
            keep_refs=keep_refs,
            strict_leakage=not no_strict_leakage,
        )
    except Exception as exc:
        console.print(f"[red]Extract failed:[/red] {exc}")
        raise typer.Exit(code=1)

    pal_txt = " ".join(sw.hex for sw in style.cv_telemetry.palette[:5]) if style.cv_telemetry.palette else "(color masked)"
    console.print(
        Panel.fit(
            f"[bold green]Extracted Style Pack[/bold green]\n"
            f"ID: [cyan]{style.meta.id}[/cyan] (v{style.meta.version}, {style.meta.pack_kind})\n"
            f"Name: {style.meta.name}\n"
            f"Pillars: {', '.join(style.meta.extracted_dimensions)}\n"
            f"Provider: {vlm.provider_name}/{vlm.model_name}\n"
            f"Path: {pack_dir}\n"
            f"Palette: {pal_txt}",
            title="stylepack extract",
        )
    )
    for w in val.warnings:
        console.print(f"[yellow]WARN:[/yellow] {w}")


@app.command("list")
def list_cmd(
    scope: SearchScope = typer.Option("all", "--scope", help="Scope: all, local, or global"),
    tag: Optional[str] = typer.Option(None, "--tag", help="Filter by tag substring"),
    suitable_for: Optional[str] = typer.Option(None, "--for", help="Filter by suitability (image_gen/web_ui/ppt/poster)"),
    polarity: Optional[str] = typer.Option(None, "--polarity", help="Filter by polarity (dark/light/high-contrast)"),
    as_json: bool = typer.Option(False, "--json", help="Output raw JSON"),
) -> None:
    """List saved Style Packs across global and project-local registries."""
    pipe = _get_pipeline()
    entries = pipe.registry.list_styles(
        scope=scope, tag=tag, suitable_for=suitable_for, polarity=polarity
    )
    if as_json:
        typer.echo(json.dumps([e.model_dump(mode="json") for e in entries], ensure_ascii=False, indent=2))
        return
    if not entries:
        console.print("[dim]No Style Packs found.[/dim]")
        return

    table = Table(title=f"StylePack Registry ({len(entries)})")
    table.add_column("ID", style="cyan")
    table.add_column("Name")
    table.add_column("Scope")
    table.add_column("Polarity / Key")
    table.add_column("Palette")
    table.add_column("Tags")
    for e in entries:
        pol_disp = f"{e.theme_polarity or 'color-free'} / {e.key}"
        pal_disp = " ".join(e.palette_hexes[:4]) if e.palette_hexes else f"[{e.pack_kind}: {len(e.extracted_dimensions)}/8]"
        table.add_row(
            f"{e.id} (v{e.version})",
            e.name,
            e.scope,
            pol_disp,
            pal_disp,
            ", ".join(e.tags[:5]),
        )
    console.print(table)


@app.command()
def search(
    query: str = typer.Argument(..., help="Search keywords (Chinese or English)"),
    scope: SearchScope = typer.Option("all", "--scope"),
    tag: Optional[str] = typer.Option(None, "--tag"),
    suitable_for: Optional[str] = typer.Option(None, "--for"),
    polarity: Optional[str] = typer.Option(None, "--polarity"),
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Search Style Packs by keywords, mood, medium, tags, or colors."""
    pipe = _get_pipeline()
    entries = pipe.registry.search_styles(
        query=query, scope=scope, tag=tag, suitable_for=suitable_for, polarity=polarity
    )
    if as_json:
        typer.echo(json.dumps([e.model_dump(mode="json") for e in entries], ensure_ascii=False, indent=2))
        return
    if not entries:
        console.print(f"[dim]No styles matched '{query}'.[/dim]")
        return

    table = Table(title=f"Search Results for '{query}' ({len(entries)})")
    table.add_column("ID", style="cyan")
    table.add_column("Name")
    table.add_column("Summary")
    table.add_column("Palette")
    for e in entries:
        table.add_row(e.id, e.name, e.summary[:60], " ".join(e.palette_hexes[:4]))
    console.print(table)


@app.command()
def show(
    style_id: str = typer.Argument(..., help="Style ID"),
    fmt: Literal["summary", "json", "md", "css", "tokens", "brief"] = typer.Option("summary", "--format", "-f"),
    scope: SearchScope = typer.Option("all", "--scope"),
) -> None:
    """Inspect a saved Style Pack in summary, JSON, Markdown, CSS, W3C tokens, or Design Brief format."""
    pipe = _get_pipeline()
    try:
        style, pack_dir, found_scope = pipe.registry.load_style(style_id, scope=scope)
    except Exception as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)

    if fmt == "json":
        typer.echo(style.model_dump_json(indent=2))
    elif fmt == "md":
        typer.echo(compile_style_md(style))
    elif fmt == "css":
        typer.echo(compile_tokens_css(style))
    elif fmt == "tokens":
        typer.echo(dump_tokens_json(style))
    elif fmt == "brief":
        typer.echo(compile_design_brief(style))
    else:
        pal_line = (
            "  ".join(f"{sw.hex}({int(sw.ratio*100)}%)" for sw in style.cv_telemetry.palette)
            if style.cv_telemetry.palette
            else "(color_value excluded)"
        )
        med_line = (
            style.visual_dna.medium_and_texture.primary_medium
            if style.visual_dna.medium_and_texture
            else ", ".join(style.meta.extracted_dimensions)
        )
        if style.design_projection is not None:
            wcag = style.design_projection.wcag_report
            pol_line = (
                f"{style.design_projection.theme_polarity} | "
                f"WCAG primary={wcag.text_primary_on_bg}:1, secondary={wcag.text_secondary_on_bg}:1, accent={wcag.accent_on_bg}:1"
            )
        else:
            pol_line = "color-free partial pack"
        console.print(
            Panel(
                f"[bold]{style.meta.name}[/bold] ([cyan]{style.meta.id}[/cyan] v{style.meta.version}, {style.meta.pack_kind}, scope={found_scope})\n"
                f"{style.meta.summary}\n\n"
                f"[bold]Pillars:[/bold] {', '.join(style.meta.extracted_dimensions)}\n"
                f"[bold]Path:[/bold] {pack_dir}\n"
                f"[bold]Palette:[/bold] {pal_line}\n"
                f"[bold]Medium:[/bold] {med_line}\n"
                f"[bold]Polarity:[/bold] {pol_line}\n"
                f"[bold]Tags:[/bold] {', '.join(style.meta.tags)}",
                title="StylePack Summary",
            )
        )


@app.command("apply")
def apply_cmd(
    style_id: str = typer.Argument(..., help="Style ID to apply"),
    subject: str = typer.Option(..., "--subject", "-s", help="Target subject or UI/PPT design task"),
    target: Literal["natural", "midjourney", "sdxl", "design", "all"] = typer.Option("natural", "--target", "-t"),
    intensity: IntensityLevel = typer.Option("balanced", "--intensity", "-i"),
    lang: Literal["en", "zh"] = typer.Option("en", "--lang", "-l"),
    aspect_ratio: Optional[str] = typer.Option(None, "--ar", help="Optional aspect ratio (e.g. 16:9) for Midjourney"),
    include: Optional[str] = typer.Option(
        None,
        "--include",
        help="Comma-separated dimensions to keep: medium,line_form,color_light,texture,composition_detail",
    ),
    exclude: Optional[str] = typer.Option(
        None,
        "--exclude",
        help="Comma-separated dimensions to exclude (e.g. line_form,composition_detail)",
    ),
    overlay: Optional[str] = typer.Option(
        None,
        "--overlay",
        "-O",
        help="Comma-separated complementary Style Pack ID(s) to stack (e.g. line-pack + --overlay color-pack)",
    ),
    custom: Optional[str] = typer.Option(
        None,
        "--custom",
        "-c",
        help="Custom user direction to inject (e.g. 'Morandi muted teal palette, soft morning light')",
    ),
    scope: SearchScope = typer.Option("all", "--scope"),
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Dynamically compile a Style Pack (with optional overlay packs & custom direction) onto a subject."""
    inc_list = [x.strip() for x in include.split(",") if x.strip()] if include else None
    exc_list = [x.strip() for x in exclude.split(",") if x.strip()] if exclude else None
    ov_list = [x.strip() for x in overlay.split(",") if x.strip()] if overlay else None
    pipe = _get_pipeline()
    try:
        res = pipe.apply(
            style_id=style_id,
            subject=subject,
            target=target,
            intensity=intensity,
            lang=lang,
            aspect_ratio=aspect_ratio,
            include_dimensions=inc_list,
            exclude_dimensions=exc_list,
            overlay_style_ids=ov_list,
            custom_direction=custom,
            scope=scope,
        )
    except Exception as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)

    if as_json or target in ("sdxl", "all"):
        typer.echo(json.dumps(res, ensure_ascii=False, indent=2))
    elif target == "design":
        typer.echo(res["design_brief"])
        typer.echo("\n/* === tokens.css === */\n")
        typer.echo(res["tokens_css"])
    else:
        typer.echo(res["prompt"])


@app.command()
def refine(
    style_id: str = typer.Argument(..., help="Existing style ID to refine"),
    set_vals: Optional[list[str]] = typer.Option(None, "--set", help="Parametric override key=value (or key+=value for lists)"),
    polarity: Optional[ThemePolarity] = typer.Option(None, "--polarity", help="Switch UI theme polarity (dark/light/high-contrast)"),
    instruction: Optional[str] = typer.Option(None, "--instruction", "-m", help="Natural-language refinement instruction (requires BYOK VLM)"),
    as_variant: Optional[str] = typer.Option(None, "--as-variant", help="Fork into a new style ID with parent_id lineage"),
    provider: Optional[str] = typer.Option(None, "--provider"),
    model: Optional[str] = typer.Option(None, "--model"),
    scope: SearchScope = typer.Option("all", "--scope"),
    target_scope: Optional[ScopeChoice] = typer.Option(None, "--target-scope"),
) -> None:
    """Refine a saved Style Pack parametrically or via natural-language instruction."""
    overrides: dict[str, str] = {}
    for item in set_vals or []:
        if "=" not in item:
            console.print(f"[red]Invalid --set format (expected key=value):[/red] {item}")
            raise typer.Exit(code=1)
        k, v = item.split("=", 1)
        overrides[k.strip()] = v.strip()

    vlm = None
    if instruction:
        try:
            vlm = resolve_vlm_provider_from_env(provider=provider, model=model)
        except Exception as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(code=1)

    pipe = _get_pipeline()
    try:
        updated, pack_dir, val = pipe.refine(
            style_id=style_id,
            overrides=overrides or None,
            instruction=instruction,
            provider=vlm,
            polarity=polarity,
            as_variant=as_variant,
            scope=scope,
            target_scope=target_scope,
        )
    except Exception as exc:
        console.print(f"[red]Refine failed:[/red] {exc}")
        raise typer.Exit(code=1)

    console.print(
        f"[green]Refined style saved:[/green] [cyan]{updated.meta.id}[/cyan] v{updated.meta.version} "
        f"(parent={updated.meta.parent_id or 'none'}) -> {pack_dir}"
    )
    for w in val.warnings:
        console.print(f"[yellow]WARN:[/yellow] {w}")


@app.command()
def verify(
    style_id: str = typer.Argument(..., help="Style ID to verify"),
    test_image: Optional[Path] = typer.Option(None, "--test-image", help="Path to generated test image for evaluation"),
    subject: Optional[str] = typer.Option(None, "--subject", help="Override neutral test subject"),
    target: Literal["natural", "midjourney", "sdxl"] = typer.Option("natural", "--target"),
    threshold: float = typer.Option(0.80, "--threshold", help="Minimum passing overall score"),
    provider: Optional[str] = typer.Option(None, "--provider", help="Optional BYOK VLM judge provider"),
    image_provider: Optional[str] = typer.Option(None, "--image-provider", help="Optional BYOK image-gen provider"),
    scope: SearchScope = typer.Option("all", "--scope"),
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Run or scaffold opt-in Round-Trip Style Verification."""
    vlm = None
    if provider:
        vlm = resolve_vlm_provider_from_env(provider=provider)
    img_gen = resolve_image_provider_from_env(provider=image_provider) if image_provider else None

    pipe = _get_pipeline()
    try:
        res = pipe.verify(
            style_id=style_id,
            test_image_path=test_image,
            neutral_subject=subject,
            vlm_provider=vlm,
            image_provider=img_gen,
            target=target,
            threshold=threshold,
            scope=scope,
        )
    except Exception as exc:
        console.print(f"[red]Verify failed:[/red] {exc}")
        raise typer.Exit(code=1)

    if as_json:
        typer.echo(json.dumps(res, ensure_ascii=False, indent=2))
        return

    if res["status"] == "needs_test_image":
        console.print(
            Panel(
                f"[bold]Neutral Test Subject:[/bold] {res['neutral_subject']}\n\n"
                f"[bold]Test Prompt:[/bold]\n{res['test_prompt']}\n\n"
                f"[dim]{res['next_step']}[/dim]",
                title="Round-Trip Verification Scaffold",
            )
        )
    else:
        rep = res["report"]
        status_color = "green" if rep["passed"] else "red"
        score_parts = []
        if rep.get("palette_fidelity") is not None:
            score_parts.append(f"Palette: {rep['palette_fidelity']:.2f} (DeltaE_OK={rep['delta_e_ok']})")
        if rep.get("lighting_atmosphere") is not None:
            score_parts.append(f"Lighting: {rep['lighting_atmosphere']:.2f}")
        if rep.get("medium_texture") is not None:
            score_parts.append(f"Medium: {rep['medium_texture']:.2f}")
        if rep.get("form_and_line_fidelity") is not None:
            score_parts.append(f"Form/Line: {rep['form_and_line_fidelity']:.2f}")
        if rep.get("composition_detail_fidelity") is not None:
            score_parts.append(f"Comp/Detail: {rep['composition_detail_fidelity']:.2f}")
        score_parts.append(f"Isolation: {rep['subject_isolation']:.2f}")
        console.print(
            Panel(
                f"[{status_color}]PASSED={rep['passed']}[/{status_color}] | "
                f"Overall: [bold]{rep['overall_score']:.2f}[/bold] (mode={res['mode']})\n"
                f"{' | '.join(score_parts)}\n"
                f"Notes: {rep['notes']}\n"
                f"Report: {res['report_path']}",
                title=f"Round-Trip Report ({style_id})",
            )
        )


@app.command("export")
def export_cmd(
    style_id: str = typer.Argument(..., help="Style ID to export"),
    out: Path = typer.Option(..., "-o", "--out", help="Output .stylepack.zip path"),
    include_refs: bool = typer.Option(False, "--include-refs", help="Include refs/ source images (stripped by default)"),
    scope: SearchScope = typer.Option("all", "--scope"),
) -> None:
    """Export a Style Pack to a portable .stylepack.zip archive."""
    pipe = _get_pipeline()
    try:
        pack_dir, _ = pipe.registry.resolve_pack_dir(style_id, scope=scope)
        zip_path = export_style_pack(pack_dir, out, include_refs=include_refs)
    except Exception as exc:
        console.print(f"[red]Export failed:[/red] {exc}")
        raise typer.Exit(code=1)
    console.print(f"[green]Exported Style Pack to[/green] {zip_path} (include_refs={include_refs})")


@app.command("import")
def import_cmd(
    source: Path = typer.Argument(..., help="Path to .stylepack.zip archive or Style Pack folder"),
    scope: ScopeChoice = typer.Option("global", "--scope"),
    overwrite: bool = typer.Option(False, "--overwrite"),
) -> None:
    """Import and validate an external Style Pack into the registry."""
    pipe = _get_pipeline()
    try:
        style, pack_dir = import_style_pack(source, pipe.registry, scope=scope, overwrite=overwrite)
    except Exception as exc:
        console.print(f"[red]Import failed:[/red] {exc}")
        raise typer.Exit(code=1)
    console.print(f"[green]Imported[/green] [cyan]{style.meta.id}[/cyan] ({style.meta.name}) -> {pack_dir}")


@app.command()
def mcp() -> None:
    """Run the standard stdio MCP Server for AI Agents."""
    from stylepack.mcp_server.server import main as run_mcp_main

    run_mcp_main()


@app.command()
def gui(
    project_dir: Optional[Path] = typer.Option(None, "--project", help="Project workspace directory for local .styles/"),
) -> None:
    """Launch the standalone native PySide6 StylePack Studio desktop window."""
    try:
        from stylepack.gui.app import launch_gui
    except ImportError as exc:
        console.print(
            "[red]PySide6 is not installed.[/red] Install GUI extras with:\n"
            "  pip install -e \".[gui]\""
        )
        raise typer.Exit(code=1) from exc
    launch_gui(project_dir=project_dir)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
