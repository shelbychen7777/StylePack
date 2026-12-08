"""5-module / 8-pillar selective dimension resolution, overlay pack stacking, and anti-AI-slop negatives."""

from __future__ import annotations

from typing import Literal, Optional, Sequence

from stylepack.schema.ir import ALL_DIMENSIONS, ALL_PILLARS, DimensionKey, PillarKey, StyleIR

DIMENSION_LABELS_ZH: dict[DimensionKey, str] = {
    "medium": "媒介着色",
    "line_form": "线条形体",
    "color_light": "色彩光影",
    "texture": "材质颗粒",
    "composition_detail": "细节构图",
}

PILLAR_TO_MODULE: dict[PillarKey, DimensionKey] = {
    "medium_shading": "medium",
    "line_edge": "line_form",
    "form_stylization": "line_form",
    "color_value": "color_light",
    "lighting_optics": "color_light",
    "texture_substrate": "texture",
    "detail_economy": "composition_detail",
    "composition_motifs": "composition_detail",
}

MODULE_TO_PILLARS: dict[DimensionKey, tuple[PillarKey, ...]] = {
    "medium": ("medium_shading",),
    "line_form": ("line_edge", "form_stylization"),
    "color_light": ("color_value", "lighting_optics"),
    "texture": ("texture_substrate",),
    "composition_detail": ("composition_motifs", "detail_economy"),
}


def resolve_active_dimensions(
    include_dimensions: Optional[Sequence[str]] = None,
    exclude_dimensions: Optional[Sequence[str]] = None,
) -> tuple[DimensionKey, ...]:
    """Resolve active 5-module keys (also accepting 8-pillar aliases cleanly)."""
    valid_modules = set(ALL_DIMENSIONS)
    valid_pillars = set(ALL_PILLARS)

    def _expand(raw_list: Sequence[str]) -> set[DimensionKey]:
        out: set[DimensionKey] = set()
        for item in raw_list:
            tok = item.strip().lower()
            if not tok:
                continue
            if tok in valid_modules:
                out.add(tok)  # type: ignore[arg-type]
            elif tok in valid_pillars:
                out.add(PILLAR_TO_MODULE[tok])  # type: ignore[index]
            else:
                raise ValueError(
                    f"Unknown dimension(s): [{item!r}]. Valid: {list(ALL_DIMENSIONS)} or {list(ALL_PILLARS)}"
                )
        return out

    ordered = [d for d in ALL_DIMENSIONS if d in _expand(include_dimensions)] if include_dimensions else list(ALL_DIMENSIONS)

    if exclude_dimensions:
        exc = _expand(exclude_dimensions)
        ordered = [d for d in ordered if d not in exc]

    if not ordered:
        raise ValueError("At least one style dimension must remain enabled.")
    return tuple(ordered)


def _join_unique(*parts: Optional[str]) -> str:
    cleaned: list[str] = []
    seen_low: list[str] = []
    for p in parts:
        if not p:
            continue
        s = p.strip(" ,.;。")
        if not s:
            continue
        s_low = s.lower()
        if any(s_low in prev for prev in seen_low):
            continue
        cleaned.append(s)
        seen_low.append(s_low)
    return ", ".join(cleaned)


def extract_dimension_clauses(
    style: StyleIR,
    lang: Literal["en", "zh"] = "en",
) -> dict[DimensionKey, str]:
    """Extract clean, non-redundant clauses for each of the 5 modules, strictly honoring extracted_dimensions."""
    ps = style.prompt_seeds
    dna = style.visual_dna
    extracted = set(style.meta.extracted_dimensions or ALL_PILLARS)
    use_zh = lang == "zh" and any(
        getattr(ps, k, None)
        for k in ("core_style_zh", "line_edge_zh", "form_stylization_zh", "color_value_zh", "composition_zh")
    )

    # 1. Medium & Shading Paradigm
    medium_clause = ""
    if "medium_shading" in extracted:
        core = ps.core_style_zh if use_zh and ps.core_style_zh else ps.core_style_en
        shading = (
            dna.medium_and_texture.shading_paradigm
            if (not use_zh and dna.medium_and_texture)
            else None
        )
        medium_clause = _join_unique(core, shading)

    # 2. Line Grammar & Form Stylization (supports independent line_edge vs form_stylization!)
    lf_parts: list[Optional[str]] = []
    if "line_edge" in extracted:
        le_seed = ps.line_edge_zh if use_zh and ps.line_edge_zh else ps.line_edge_en
        if le_seed:
            lf_parts.append(le_seed)
        elif dna.line_and_edge and not use_zh:
            lf_parts.append(dna.line_and_edge.outline_presence)
            if dna.line_and_edge.line_weight_behavior.lower() not in ("none", "n/a", ""):
                lf_parts.append(dna.line_and_edge.line_weight_behavior)
            lf_parts.append(dna.line_and_edge.edge_treatment)
    if "form_stylization" in extracted:
        fs_seed = ps.form_stylization_zh if use_zh and ps.form_stylization_zh else ps.form_stylization_en
        if fs_seed:
            lf_parts.append(fs_seed)
        elif dna.form_and_stylization and not use_zh:
            lf_parts.append(dna.form_and_stylization.abstraction_level)
            lf_parts.append(dna.form_and_stylization.proportion_character)
    if not lf_parts and ("line_edge" in extracted or "form_stylization" in extracted):
        # Legacy v1.1 combined form_line fallback
        legacy_fl = ps.form_line_zh if use_zh and ps.form_line_zh else ps.form_line_en
        if legacy_fl:
            lf_parts.append(legacy_fl)
    line_form_clause = _join_unique(*lf_parts)

    # 3. Color System & Lighting (supports independent color_value vs lighting_optics!)
    cl_parts: list[Optional[str]] = []
    if "color_value" in extracted:
        c_seed = ps.color_value_zh if use_zh and ps.color_value_zh else ps.color_value_en
        if c_seed:
            cl_parts.append(c_seed)
    if "lighting_optics" in extracted:
        l_seed = ps.lighting_optics_zh if use_zh and ps.lighting_optics_zh else ps.lighting_optics_en
        if l_seed:
            cl_parts.append(l_seed)
    if not cl_parts and ("color_value" in extracted or "lighting_optics" in extracted):
        # Legacy v1.0/v1.1 combined lighting_color fallback (ONLY when color_value is present, or lighting_optics if no color_value hexes)
        if "color_value" in extracted:
            cl_parts.append(ps.lighting_color_zh if use_zh and ps.lighting_color_zh else ps.lighting_color_en)
        elif dna.lighting and not use_zh:
            cl_parts.extend([dna.lighting.source_type, dna.lighting.direction, dna.lighting.atmosphere])
    color_light_clause = _join_unique(*cl_parts)

    # 4. Substrate Texture & Tactile Grain
    texture_clause = ""
    if "texture_substrate" in extracted:
        t_seed = ps.texture_medium_zh if use_zh and ps.texture_medium_zh else ps.texture_medium_en
        if t_seed:
            texture_clause = t_seed.strip(" ,.;。")
        elif dna.medium_and_texture and not use_zh:
            texture_clause = _join_unique(
                dna.medium_and_texture.surface_grain,
                *dna.medium_and_texture.material_finishes,
            )

    # 5. Composition & Detail Economy (supports independent composition_motifs vs detail_economy!)
    cd_parts: list[Optional[str]] = []
    if "composition_motifs" in extracted:
        comp = ps.composition_zh if use_zh and ps.composition_zh else ps.composition_en
        if comp:
            cd_parts.append(comp)
        elif dna.composition_and_geometry and not use_zh:
            cd_parts.append(dna.composition_and_geometry.framing_tendency)
            cd_parts.append(dna.composition_and_geometry.visual_rhythm)
    if "detail_economy" in extracted:
        det = ps.detail_shading_zh if use_zh and ps.detail_shading_zh else ps.detail_shading_en
        if det:
            cd_parts.append(det)
        elif dna.detail_economy and not use_zh:
            cd_parts.append(dna.detail_economy.density_distribution)
            cd_parts.append(dna.detail_economy.negative_space_role)
    comp_detail_clause = _join_unique(*cd_parts)

    return {
        "medium": medium_clause,
        "line_form": line_form_clause,
        "color_light": color_light_clause,
        "texture": texture_clause,
        "composition_detail": comp_detail_clause,
    }


def compose_stacked_clauses(
    primary_style: StyleIR,
    overlay_styles: Sequence[StyleIR] = (),
    lang: Literal["en", "zh"] = "en",
) -> dict[DimensionKey, str]:
    """Merge dimension clauses from a primary Style Pack plus optional complementary overlay packs."""
    merged = extract_dimension_clauses(primary_style, lang=lang)
    for ov in overlay_styles:
        ov_clauses = extract_dimension_clauses(ov, lang=lang)
        for dim in ALL_DIMENSIONS:
            if ov_clauses[dim]:
                merged[dim] = _join_unique(merged[dim], ov_clauses[dim])
    return merged


def derive_smart_negatives(
    style: StyleIR,
    active_dims: Sequence[DimensionKey],
    lang: Literal["en", "zh"] = "en",
    overlay_styles: Sequence[StyleIR] = (),
) -> list[str]:
    """Combine explicit negatives (across primary + overlays) with paradigm-aware anti-AI-slop guards."""
    items: list[str] = []
    all_styles = [style, *overlay_styles]

    for st in all_styles:
        ps = st.prompt_seeds
        use_zh = lang == "zh" and bool(ps.negative_zh)
        raw_neg = ps.negative_zh if use_zh and ps.negative_zh else ps.negative_en
        items.extend(
            x.strip(" .。")
            for x in raw_neg.replace("；", ",").replace("、", ",").replace(";", ",").split(",")
            if x.strip(" .。")
        )
        if not use_zh:
            for av in st.visual_dna.constraints.negative_avoid:
                if av.strip():
                    items.append(av.strip(" .。"))

    existing_blob = " ".join(items).lower()

    if lang != "zh":
        for st in all_styles:
            extracted = set(st.meta.extracted_dimensions or ALL_PILLARS)
            if "medium" in active_dims and "medium_shading" in extracted and st.visual_dna.medium_and_texture:
                paradigm_blob = " ".join(
                    [
                        st.visual_dna.medium_and_texture.primary_medium,
                        st.visual_dna.medium_and_texture.shading_paradigm or "",
                    ]
                ).lower()
                if any(k in paradigm_blob for k in ("cel", "flat", "vector", "marker", "watercolor", "ink", "woodblock", "risograph")):
                    if "3d" not in existing_blob and "cgi" not in existing_blob:
                        items.append("glossy 3D CGI rendering")
                        existing_blob += " 3d cgi"
                    if "airbrush" not in existing_blob and "plastic" not in existing_blob:
                        items.append("smooth digital airbrushed plastic shading")
                        existing_blob += " airbrush plastic"

            if "composition_detail" in active_dims and (
                "detail_economy" in extracted or "composition_motifs" in extracted
            ):
                cm = st.cv_telemetry.craft_metrics
                de = st.visual_dna.detail_economy
                is_clean_space = (cm is not None and cm.margin_openness >= 0.62) or (
                    de is not None and any(k in de.surface_clutter_tolerance.lower() for k in ("low", "clean", "minimal"))
                )
                if is_clean_space and "clutter" not in existing_blob and "overcrowded" not in existing_blob:
                    items.append("overcrowded busy background clutter")
                    existing_blob += " clutter"

    deduped: list[str] = []
    seen: set[str] = set()
    for item in items:
        low = item.lower()
        if low not in seen:
            seen.add(low)
            deduped.append(item)
    return deduped
