"""Deterministic OKLCH-based Design System projector with WCAG 2.1 contrast auto-calibration."""

from __future__ import annotations

import json
from typing import Any, Optional

from stylepack.cv.color_math import (
    contrast_ratio,
    hex_to_oklch,
    oklch_to_hex,
    relative_luminance,
)
from stylepack.schema.ir import (
    CVTelemetry,
    DesignHints,
    DesignProjection,
    LayoutRhythm,
    PaletteSwatch,
    SemanticColors,
    StyleIR,
    SurfaceStyle,
    ThemePolarity,
    TypographyPairing,
    VisualDNA,
    WCAGReport,
)


def _hue_diff(h1: float, h2: float) -> float:
    d = abs(h1 - h2) % 360.0
    return min(d, 360.0 - d)


def _calibrate_lightness(
    color_hex: str,
    bg_hex: str,
    min_ratio: float,
    prefer_lighter: bool,
) -> tuple[str, bool]:
    """Adjust OKLCH lightness L while preserving Hue H until contrast against bg_hex meets min_ratio."""
    if contrast_ratio(color_hex, bg_hex) >= min_ratio:
        return color_hex, False

    L, C, H = hex_to_oklch(color_hex)

    def search_direction(go_lighter: bool) -> Optional[str]:
        if go_lighter:
            lo, hi = L, 0.99
            best: Optional[str] = None
            for _ in range(20):
                mid = 0.5 * (lo + hi)
                cand = oklch_to_hex(mid, C, H)
                if contrast_ratio(cand, bg_hex) >= min_ratio:
                    best = cand
                    hi = mid
                else:
                    lo = mid
            return best
        else:
            lo, hi = 0.04, L
            best = None
            for _ in range(20):
                mid = 0.5 * (lo + hi)
                cand = oklch_to_hex(mid, C, H)
                if contrast_ratio(cand, bg_hex) >= min_ratio:
                    best = cand
                    lo = mid
                else:
                    hi = mid
            return best

    # Try preferred direction first, then fallback direction
    res = search_direction(prefer_lighter)
    if res is not None:
        return res, True
    res = search_direction(not prefer_lighter)
    if res is not None:
        return res, True

    # Ultimate fallback preserving slight hue tint at extreme luminance
    extreme = oklch_to_hex(0.985 if prefer_lighter else 0.08, min(C, 0.015), H)
    if contrast_ratio(extreme, bg_hex) >= min_ratio:
        return extreme, True
    fallback = "#FFFFFF" if contrast_ratio("#FFFFFF", bg_hex) >= contrast_ratio("#0A0A0A", bg_hex) else "#0A0A0A"
    return fallback, True


def _pick_base_swatch(palette: list[PaletteSwatch]) -> PaletteSwatch:
    """Prefer a high-area swatch with low-to-moderate chroma as canvas hue anchor."""
    calm = [s for s in palette if s.chroma <= 0.11]
    if calm:
        return max(calm, key=lambda s: s.ratio)
    return max(palette, key=lambda s: s.ratio)


def _pick_accent_swatches(palette: list[PaletteSwatch], base_h: float) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Select primary and secondary accent OKLCH tuples from perceptual chroma clusters."""
    chromatic = sorted(palette, key=lambda s: (s.chroma, s.ratio), reverse=True)
    if chromatic and chromatic[0].chroma >= 0.055:
        p1 = chromatic[0].oklch
    else:
        # Tasteful neutral slate-blue accent for purely achromatic images
        p1 = (0.62, 0.05, (base_h + 210.0) % 360.0)

    p2 = None
    for sw in chromatic[1:]:
        if sw.chroma >= 0.045 and _hue_diff(sw.oklch[2], p1[2]) >= 28.0:
            p2 = sw.oklch
            break
    if p2 is None:
        # Harmonious analogous/split-complementary secondary derived from primary accent
        p2 = (p1[0], max(0.05, p1[1] * 0.85), (p1[2] + 42.0) % 360.0)

    return p1, p2


def _infer_surface_style(
    cv: CVTelemetry,
    visual_dna: VisualDNA,
    polarity: ThemePolarity,
    accent_hex: str,
    hints: Optional[DesignHints],
) -> SurfaceStyle:
    shape = (
        visual_dna.composition_and_geometry.shape_language.lower()
        if visual_dna.composition_and_geometry
        else ""
    )
    medium = (
        visual_dna.medium_and_texture.primary_medium.lower()
        if visual_dna.medium_and_texture
        else ""
    )
    grain = cv.texture_metrics.high_freq_grain

    if hints and hints.border_radius:
        radius = hints.border_radius
    elif any(k in shape for k in ("sharp", "angular", "brutalist", "editorial", "geometric", "grid")):
        radius = "2px-6px (sharp geometric)"
    elif any(k in shape for k in ("organic", "soft", "rounded", "clay", "playful", "fluid", "curve")):
        radius = "14px-24px (soft organic)"
    else:
        radius = "8px-12px (balanced modern)"

    if hints and hints.shadow_feel:
        shadow = hints.shadow_feel
    elif polarity == "dark":
        r, g, b = int(accent_hex[1:3], 16), int(accent_hex[3:5], 16), int(accent_hex[5:7], 16)
        if cv.saturation_stats.p90 >= 0.55:
            shadow = f"0 10px 30px rgba(0, 0, 0, 0.52), 0 0 18px rgba({r}, {g}, {b}, 0.16)"
        else:
            shadow = "0 10px 28px rgba(0, 0, 0, 0.48)"
    elif polarity == "high-contrast":
        shadow = "4px 4px 0px var(--sp-border)"
    else:
        if cv.tone_profile.contrast_p95_p05 < 0.40:
            shadow = "0 6px 24px rgba(15, 23, 42, 0.06)"
        else:
            shadow = "0 10px 30px rgba(15, 23, 42, 0.12)"

    if hints and hints.texture_hint:
        tex_hint = hints.texture_hint
    elif grain >= 0.30 or "film" in medium or "paper" in medium or "watercolor" in medium or "risograph" in medium:
        pct = min(6, max(2, int(round(grain * 10))))
        tex_hint = f"subtle {pct}% fine monochrome grain/paper overlay on hero backgrounds; keep body text panels clean"
    else:
        tex_hint = "clean crisp digital surfaces with smooth tonal gradients and zero heavy noise"

    return SurfaceStyle(
        border_radius=radius,
        shadow_recipe=shadow,
        texture_hint=tex_hint,
        border_style="1px solid var(--sp-border)",
    )


def _infer_typography_pairing(
    visual_dna: VisualDNA,
    hints: Optional[DesignHints],
) -> TypographyPairing:
    cues = visual_dna.typography_and_graphic_cues
    era = (
        visual_dna.atmosphere_and_semantics.era_or_movement.lower()
        if visual_dna.atmosphere_and_semantics
        else ""
    )
    medium = (
        visual_dna.medium_and_texture.primary_medium.lower()
        if visual_dna.medium_and_texture
        else ""
    )

    if hints and hints.display_style and hints.body_style:
        return TypographyPairing(
            display_style=hints.display_style,
            body_style=hints.body_style,
            suggested_fonts=hints.suggested_fonts or ["Inter", "Noto Sans SC"],
            letter_spacing_feel="tight display (-0.02em), airy body",
        )

    if cues is not None:
        return TypographyPairing(
            display_style=cues.display_character,
            body_style=cues.body_character,
            suggested_fonts=(hints.suggested_fonts if hints and hints.suggested_fonts else None)
            or ["Space Grotesk", "Noto Serif SC", "Inter", "Noto Sans SC"],
            letter_spacing_feel="calibrated to source graphic typography",
        )

    if any(k in era or k in medium for k in ("oil", "classical", "editorial", "vintage", "watercolor", "ink", "literary", "baroque", "renaissance")):
        return TypographyPairing(
            display_style="high-contrast editorial serif",
            body_style="refined humanist sans-serif or readable book serif (line-height 1.65)",
            suggested_fonts=["Playfair Display", "Noto Serif SC", "Inter", "Noto Sans SC"],
            letter_spacing_feel="slightly generous display tracking (+0.02em)",
        )

    if any(k in era or k in medium for k in ("cyber", "noir", "sci-fi", "neon", "brutalist", "35mm", "industrial", "tech")):
        return TypographyPairing(
            display_style="geometric neo-grotesque or technical sans",
            body_style="crisp geometric/humanist sans + monospace accents for metadata (line-height 1.6)",
            suggested_fonts=["Space Grotesk", "Inter", "Noto Sans SC", "JetBrains Mono"],
            letter_spacing_feel="tight headline (-0.02em), wide uppercase metadata (+0.08em)",
        )

    return TypographyPairing(
        display_style="modern humanist sans-serif with clear weight contrast",
        body_style="neutral readable sans-serif (line-height 1.6)",
        suggested_fonts=["Plus Jakarta Sans", "Inter", "Noto Sans SC"],
        letter_spacing_feel="balanced normal tracking",
    )


def _infer_layout_rhythm(
    cv: CVTelemetry,
    visual_dna: VisualDNA,
    hints: Optional[DesignHints],
) -> LayoutRhythm:
    density = (
        visual_dna.composition_and_geometry.spatial_density.lower()
        if visual_dna.composition_and_geometry
        else ""
    )
    rhythm = (
        visual_dna.composition_and_geometry.visual_rhythm
        if visual_dna.composition_and_geometry
        else "clean balanced focal hierarchy"
    )

    whitespace = (
        hints.whitespace
        if hints and hints.whitespace
        else (
            "generous open negative space (35%-45% breathing canvas)"
            if any(k in density for k in ("minimal", "sparse", "generous", "open", "airy", "calm"))
            else (
                "structured compact layout with crisp card separation (20%-30% breathing room)"
                if any(k in density for k in ("dense", "rich", "layered", "busy"))
                else "balanced editorial whitespace (30%-40% open space)"
            )
        )
    )

    hierarchy = (
        hints.hierarchy
        if hints and hints.hierarchy
        else (
            "high-contrast focal hierarchy: calm base canvas, prominent typography, disciplined single primary accent"
            if cv.tone_profile.contrast_p95_p05 >= 0.55
            else "soft tonal hierarchy relying on subtle surface elevation, scale contrast, and refined accent markers"
        )
    )

    grid = (hints.grid_feel if hints and hints.grid_feel else f"guided by source rhythm: {rhythm}")
    return LayoutRhythm(whitespace=whitespace, hierarchy=hierarchy, grid_feel=grid)


def build_design_projection(
    cv: CVTelemetry,
    visual_dna: VisualDNA,
    hints: Optional[DesignHints] = None,
    polarity_override: Optional[ThemePolarity] = None,
    accent_hex_override: Optional[str] = None,
) -> DesignProjection:
    """Deterministically project CV palette & Visual DNA into WCAG-calibrated Design Tokens."""
    if polarity_override is not None:
        polarity: ThemePolarity = polarity_override
    elif hints and hints.preferred_polarity is not None:
        polarity = hints.preferred_polarity
    else:
        polarity = "dark" if cv.tone_profile.median_luminance < 0.42 else "light"

    base_swatch = _pick_base_swatch(cv.palette)
    _, base_c, base_h = base_swatch.oklch
    acc1_lch, acc2_lch = _pick_accent_swatches(cv.palette, base_h)
    if accent_hex_override:
        acc1_lch = hex_to_oklch(accent_hex_override)
        # Keep secondary accent perceptually distinct from user-selected primary accent
        if _hue_diff(acc2_lch[2], acc1_lch[2]) < 24.0:
            acc2_lch = (acc1_lch[0], max(0.05, acc1_lch[1] * 0.82), (acc1_lch[2] + 45.0) % 360.0)

    adjusted: list[str] = []

    if polarity == "dark":
        c_bg = min(base_c, 0.032)
        bg = oklch_to_hex(0.16, c_bg, base_h)
        surface = oklch_to_hex(0.22, min(base_c, 0.036), base_h)
        surface_elevated = oklch_to_hex(0.28, min(base_c, 0.040), base_h)
        border = oklch_to_hex(0.35, min(base_c, 0.042), base_h)
        raw_text_pri = oklch_to_hex(0.93, min(base_c, 0.015), base_h)
        raw_text_sec = oklch_to_hex(0.74, min(base_c, 0.022), base_h)
        prefer_lighter = True
    elif polarity == "high-contrast":
        is_dark = cv.tone_profile.median_luminance < 0.50
        c_bg = min(base_c, 0.012)
        bg = oklch_to_hex(0.08 if is_dark else 0.985, c_bg, base_h)
        surface = oklch_to_hex(0.15 if is_dark else 0.94, c_bg, base_h)
        surface_elevated = oklch_to_hex(0.22 if is_dark else 0.89, c_bg, base_h)
        border = oklch_to_hex(0.78 if is_dark else 0.18, c_bg, base_h)
        raw_text_pri = oklch_to_hex(0.98 if is_dark else 0.10, 0.005, base_h)
        raw_text_sec = oklch_to_hex(0.84 if is_dark else 0.28, 0.010, base_h)
        prefer_lighter = is_dark
    else:  # light
        c_bg = min(base_c, 0.020)
        bg = oklch_to_hex(0.972, c_bg, base_h)
        surface = oklch_to_hex(0.942, min(base_c, 0.024), base_h)
        surface_elevated = oklch_to_hex(0.992, min(base_c, 0.014), base_h)
        border = oklch_to_hex(0.835, min(base_c, 0.030), base_h)
        raw_text_pri = oklch_to_hex(0.20, min(base_c, 0.022), base_h)
        raw_text_sec = oklch_to_hex(0.42, min(base_c, 0.024), base_h)
        prefer_lighter = False

    # Calibrate text primary (>= 7.0 AAA target) and secondary (>= 4.6 AA target)
    text_primary, adj_tp = _calibrate_lightness(raw_text_pri, bg, 7.0, prefer_lighter=prefer_lighter)
    if adj_tp:
        adjusted.append("text_primary")

    text_secondary, adj_ts = _calibrate_lightness(raw_text_sec, bg, 4.6, prefer_lighter=prefer_lighter)
    if adj_ts:
        adjusted.append("text_secondary")

    # Calibrate primary and secondary accents against bg (>= 3.2 UI/large-text WCAG)
    raw_accent = oklch_to_hex(*acc1_lch)
    accent, adj_acc = _calibrate_lightness(raw_accent, bg, 3.2, prefer_lighter=prefer_lighter)
    if adj_acc:
        adjusted.append("accent")

    raw_accent2 = oklch_to_hex(*acc2_lch)
    accent_secondary, adj_acc2 = _calibrate_lightness(raw_accent2, bg, 3.0, prefer_lighter=prefer_lighter)
    if adj_acc2:
        adjusted.append("accent_secondary")

    # Determine ink color on top of accent button (>= 4.6 AA)
    dark_ink = oklch_to_hex(0.14, 0.015, acc1_lch[2])
    light_ink = oklch_to_hex(0.98, 0.008, acc1_lch[2])
    if contrast_ratio(dark_ink, accent) >= contrast_ratio(light_ink, accent):
        accent_on_accent, adj_aoa = _calibrate_lightness(dark_ink, accent, 4.6, prefer_lighter=False)
    else:
        accent_on_accent, adj_aoa = _calibrate_lightness(light_ink, accent, 4.6, prefer_lighter=True)
    if adj_aoa:
        adjusted.append("accent_on_accent")

    cr_pri = round(contrast_ratio(text_primary, bg), 2)
    cr_sec = round(contrast_ratio(text_secondary, bg), 2)
    cr_acc = round(contrast_ratio(accent, bg), 2)
    cr_aoa = round(contrast_ratio(accent_on_accent, accent), 2)

    sem_colors = SemanticColors(
        bg=bg,
        surface=surface,
        surface_elevated=surface_elevated,
        text_primary=text_primary,
        text_secondary=text_secondary,
        accent=accent,
        accent_secondary=accent_secondary,
        accent_on_accent=accent_on_accent,
        border=border,
    )

    wcag = WCAGReport(
        text_primary_on_bg=cr_pri,
        text_secondary_on_bg=cr_sec,
        accent_on_bg=cr_acc,
        accent_on_accent_ratio=cr_aoa,
        passes_aa=(cr_pri >= 4.5 and cr_sec >= 4.5 and cr_acc >= 3.0 and cr_aoa >= 4.5),
        passes_aaa_primary=(cr_pri >= 7.0),
        auto_adjusted_tokens=adjusted,
    )

    return DesignProjection(
        theme_polarity=polarity,
        semantic_colors=sem_colors,
        wcag_report=wcag,
        surface_style=_infer_surface_style(cv, visual_dna, polarity, accent, hints),
        typography_pairing=_infer_typography_pairing(visual_dna, hints),
        layout_rhythm=_infer_layout_rhythm(cv, visual_dna, hints),
    )


def compile_tokens_json(style: StyleIR) -> dict[str, Any]:
    """Compile W3C Design Tokens Community Group (DTCG) compatible tokens.json."""
    dp = style.design_projection
    if dp is None:
        return {
            "$schema": "https://tr.designtokens.org/format/",
            "$description": (
                f"StylePack Partial Pack ({style.meta.id}): color_value was intentionally excluded; "
                "no color tokens generated so color stays user-controlled."
            ),
            "$extensions": {
                "stylepack": {
                    "style_id": style.meta.id,
                    "pack_kind": style.meta.pack_kind,
                    "extracted_dimensions": style.meta.extracted_dimensions,
                }
            },
        }
    sem = dp.semantic_colors

    palette_tokens: dict[str, Any] = {}
    for idx, sw in enumerate(style.cv_telemetry.palette, start=1):
        palette_tokens[f"swatch-{idx}"] = {
            "$value": sw.hex,
            "$type": "color",
            "$description": f"{sw.role_hint} (area {sw.ratio * 100:.1f}%, OKLCH {sw.oklch})",
        }

    return {
        "$schema": "https://tr.designtokens.org/format/",
        "$description": f"StylePack W3C Design Tokens for {style.meta.name} ({style.meta.id})",
        "color": {
            "semantic": {
                "bg": {"$value": sem.bg, "$type": "color"},
                "surface": {"$value": sem.surface, "$type": "color"},
                "surface-elevated": {"$value": sem.surface_elevated, "$type": "color"},
                "text-primary": {"$value": sem.text_primary, "$type": "color"},
                "text-secondary": {"$value": sem.text_secondary, "$type": "color"},
                "accent": {"$value": sem.accent, "$type": "color"},
                "accent-secondary": {"$value": sem.accent_secondary, "$type": "color"},
                "accent-on-accent": {"$value": sem.accent_on_accent, "$type": "color"},
                "border": {"$value": sem.border, "$type": "color"},
            },
            "palette": palette_tokens,
        },
        "surface": {
            "radius": {"$value": dp.surface_style.border_radius, "$type": "dimension"},
            "shadow": {"$value": dp.surface_style.shadow_recipe, "$type": "shadow"},
            "texture": {"$value": dp.surface_style.texture_hint, "$type": "other"},
        },
        "typography": {
            "display-style": {"$value": dp.typography_pairing.display_style, "$type": "fontFamily"},
            "body-style": {"$value": dp.typography_pairing.body_style, "$type": "fontFamily"},
            "suggested-fonts": {"$value": dp.typography_pairing.suggested_fonts, "$type": "fontFamily"},
        },
        "$extensions": {
            "stylepack": {
                "style_id": style.meta.id,
                "version": style.meta.version,
                "theme_polarity": dp.theme_polarity,
                "wcag_report": dp.wcag_report.model_dump(),
            }
        },
    }


def compile_tokens_css(style: StyleIR) -> str:
    """Compile ready-to-import CSS Custom Properties (tokens.css)."""
    dp = style.design_projection
    if dp is None:
        dims = ", ".join(style.meta.extracted_dimensions)
        return (
            f"/* StylePack Partial Pack: {style.meta.name} ({style.meta.id} v{style.meta.version}) */\n"
            f"/* Extracted pillars: {dims} — color_value intentionally excluded (user-controlled palette). */\n"
        )
    sem = dp.semantic_colors
    wcag = dp.wcag_report
    sfonts = dp.typography_pairing.suggested_fonts
    fonts_primary = ", ".join(f'"{f}"' for f in sfonts[:2]) or "sans-serif"
    body_list = sfonts[2:] if len(sfonts) >= 3 else sfonts[1:]
    fonts_body = ", ".join(f'"{f}"' for f in body_list) or fonts_primary

    lines = [
        f"/* StylePack Design Tokens: {style.meta.name} ({style.meta.id} v{style.meta.version}) */",
        f"/* Polarity: {dp.theme_polarity} | WCAG text/bg={wcag.text_primary_on_bg}:1, sec/bg={wcag.text_secondary_on_bg}:1, accent/bg={wcag.accent_on_bg}:1 */",
        "",
        ":root {",
        "  /* Semantic Colors (WCAG Calibrated) */",
        f"  --sp-bg: {sem.bg};",
        f"  --sp-surface: {sem.surface};",
        f"  --sp-surface-elevated: {sem.surface_elevated};",
        f"  --sp-text-primary: {sem.text_primary};",
        f"  --sp-text-secondary: {sem.text_secondary};",
        f"  --sp-accent: {sem.accent};",
        f"  --sp-accent-secondary: {sem.accent_secondary};",
        f"  --sp-accent-on-accent: {sem.accent_on_accent};",
        f"  --sp-border: {sem.border};",
        "",
        "  /* Extracted Source Palette (Raw OKLCH Clusters) */",
    ]
    for idx, sw in enumerate(style.cv_telemetry.palette, start=1):
        lines.append(f"  --sp-palette-{idx}: {sw.hex}; /* {sw.role_hint}, {sw.ratio * 100:.1f}% */")

    lines.extend(
        [
            "",
            "  /* Surface, Elevation & Typography */",
            f"  --sp-shadow: {dp.surface_style.shadow_recipe};",
            f"  --sp-border-line: {dp.surface_style.border_style};",
            f"  --sp-font-display: {fonts_primary}, system-ui, sans-serif;",
            f"  --sp-font-body: {fonts_body}, system-ui, sans-serif;",
            "}",
            "",
        ]
    )
    return "\n".join(lines)


def dump_tokens_json(style: StyleIR) -> str:
    return json.dumps(compile_tokens_json(style), ensure_ascii=False, indent=2) + "\n"
