"""Master STYLE.md compiler (supports both full 8-pillar packs and partial modular packs)."""

from __future__ import annotations

from stylepack.compilers.image_midjourney import compile_midjourney_prompt
from stylepack.compilers.image_natural import compile_natural_prompt
from stylepack.compilers.image_sdxl import compile_sdxl_prompt
from stylepack.schema.ir import PILLAR_LABELS_ZH, StyleIR


def compile_style_md(style: StyleIR) -> str:
    """Render master STYLE.md summarizing extracted pillars, CV telemetry, guardrails, prompts & tokens."""
    meta = style.meta
    cv = style.cv_telemetry
    dna = style.visual_dna
    dp = style.design_projection
    is_zh = meta.language.lower().startswith("zh")

    nat_prompt = compile_natural_prompt(style, subject="{subject}", intensity="balanced", lang="en")
    mj_prompt = compile_midjourney_prompt(style, subject="{subject}", intensity="balanced", lang="en")
    sdxl = compile_sdxl_prompt(style, subject="{subject}", intensity="balanced", lang="en")

    invariants = "\n".join(f"- {x}" for x in dna.constraints.positive_invariants)
    avoids = "\n".join(f"- {x}" for x in dna.constraints.negative_avoid) or "- (none)"
    stripped = ", ".join(f"`{x}`" for x in dna.constraints.stripped_subjects) or "(none)"

    parent_line = f" | Derived from: `{meta.parent_id}`" if meta.parent_id else ""
    rt_line = (
        f" | Round-Trip Score: **{meta.verification.roundtrip.overall_score:.2f}**"
        if meta.verification.roundtrip
        else ""
    )
    polarity_txt = dp.theme_polarity if dp else "color-free"
    dims_display = (
        " · ".join(PILLAR_LABELS_ZH.get(d, d) for d in meta.extracted_dimensions)
        if is_zh
        else ", ".join(meta.extracted_dimensions)
    )

    # CV Telemetry section
    if cv.palette and not cv.color_masked:
        palette_rows = "\n".join(
            f"| `{sw.hex}` | `oklch({sw.oklch[0]:.2f} {sw.oklch[1]:.3f} {sw.oklch[2]:.1f})` | {sw.ratio * 100:.1f}% | `{sw.role_hint}` |"
            for sw in cv.palette
        )
        palette_block = (
            f"| HEX | OKLCH | {'面积占比' if is_zh else 'Area Ratio'} | {'角色提示' if is_zh else 'Role Hint'} |\n"
            f"| :--- | :--- | :--- | :--- |\n{palette_rows}\n\n"
        )
    else:
        palette_block = (
            "> 本专项包提取前**未勾选色彩影调（`color_value`）**，原图色板已物理屏蔽；色彩完全由使用者或叠加色彩包主动决定。\n\n"
            if is_zh
            else "> `color_value` was intentionally excluded during extraction (source palette masked for color-agnostic reuse).\n\n"
        )

    craft_md = ""
    if cv.craft_metrics is not None:
        cm = cv.craft_metrics
        if is_zh:
            craft_md = (
                f"\n- **工艺与着色遥测**：平涂色块占比 `{cm.flat_region_ratio:.2f}`，"
                f"暗色轮廓占比 `{cm.dark_outline_ratio:.2f}`，细节集中度 `{cm.detail_concentration:.2f}`，"
                f"边缘留白 `{cm.margin_openness:.2f}`，暗部色偏 `{cm.shadow_tint}`，亮部色偏 `{cm.highlight_tint}`"
            )
        else:
            craft_md = (
                f"\n- **Craft & Shading Telemetry**: flat_region `{cm.flat_region_ratio:.2f}`, "
                f"dark_outline `{cm.dark_outline_ratio:.2f}`, detail_concentration `{cm.detail_concentration:.2f}`, "
                f"margin_openness `{cm.margin_openness:.2f}`, shadow_tint `{cm.shadow_tint}`, highlight_tint `{cm.highlight_tint}`"
            )

    # Visual DNA bullets (only render extracted non-null branches!)
    dna_lines: list[str] = []
    if dna.color_system:
        if is_zh:
            dna_lines.append(
                f"- **色彩系统**：{dna.color_system.harmony} · {dna.color_system.temperature} · {dna.color_system.contrast_character}\n"
                f"  - 备注：{dna.color_system.palette_notes}"
            )
        else:
            dna_lines.append(
                f"- **Color System**: {dna.color_system.harmony} · {dna.color_system.temperature} · {dna.color_system.contrast_character}"
            )
    if dna.lighting:
        if is_zh:
            dna_lines.append(
                f"- **光影与光学**：光源 `{dna.lighting.source_type}`；方向 `{dna.lighting.direction}`；阴影 `{dna.lighting.shadow_quality}`；空气感 `{dna.lighting.atmosphere}`"
            )
        else:
            dna_lines.append(
                f"- **Lighting & Optics**: {dna.lighting.source_type} | {dna.lighting.direction} | {dna.lighting.shadow_quality}"
            )
    if dna.medium_and_texture:
        mt = dna.medium_and_texture
        if is_zh:
            sh_txt = f"；着色范式 `{mt.shading_paradigm}`" if mt.shading_paradigm else ""
            dna_lines.append(
                f"- **媒介与肌理**：主媒介 `{mt.primary_medium}`{sh_txt}；笔触/镜头 `{mt.brushwork_or_linework}`；颗粒 `{mt.surface_grain}`"
            )
        else:
            sh_txt = f" | shading `{mt.shading_paradigm}`" if mt.shading_paradigm else ""
            dna_lines.append(
                f"- **Medium & Texture**: {mt.primary_medium}{sh_txt} | {mt.brushwork_or_linework} | {mt.surface_grain}"
            )
    if dna.line_and_edge:
        le = dna.line_and_edge
        if is_zh:
            dna_lines.append(
                f"- **线条与边缘语法**：轮廓 `{le.outline_presence}`；线宽 `{le.line_weight_behavior}`；边缘 `{le.edge_treatment}`"
            )
        else:
            dna_lines.append(
                f"- **Line & Edge Grammar**: {le.outline_presence} | {le.line_weight_behavior} | {le.edge_treatment}"
            )
    if dna.form_and_stylization:
        fs = dna.form_and_stylization
        if is_zh:
            dna_lines.append(
                f"- **形体抽象与比例**：抽象度 `{fs.abstraction_level}`；比例 `{fs.proportion_character}`"
            )
        else:
            dna_lines.append(
                f"- **Form & Stylization**: {fs.abstraction_level} | {fs.proportion_character}"
            )
    if dna.detail_economy:
        de = dna.detail_economy
        if is_zh:
            dna_lines.append(
                f"- **细节经济与留白**：分布 `{de.density_distribution}`；负空间 `{de.negative_space_role}`"
            )
        else:
            dna_lines.append(
                f"- **Detail Economy**: {de.density_distribution} | {de.negative_space_role}"
            )
    if dna.composition_and_geometry:
        cg = dna.composition_and_geometry
        if is_zh:
            dna_lines.append(
                f"- **构图与几何**：形状 `{cg.shape_language}`；空间密度 `{cg.spatial_density}`；景别 `{cg.framing_tendency}`；节奏 `{cg.visual_rhythm}`"
            )
        else:
            dna_lines.append(
                f"- **Composition & Geometry**: {cg.shape_language} | {cg.spatial_density} | {cg.visual_rhythm}"
            )
    if dna.atmosphere_and_semantics:
        atm = dna.atmosphere_and_semantics
        if is_zh:
            dna_lines.append(
                f"- **情绪与时代**：关键词 `{', '.join(atm.mood_keywords)}`；流派 `{atm.era_or_movement}`；能量 `{atm.energy_level}`"
            )
        else:
            dna_lines.append(
                f"- **Atmosphere**: {', '.join(atm.mood_keywords)} ({atm.era_or_movement})"
            )

    dna_block = "\n".join(dna_lines) or "- (see invariants below)"

    if dp is not None:
        sem = dp.semantic_colors
        design_section = f"""## 4. {'UI / PPT / 海报快速设计变量' if is_zh else 'Quick UI / PPT Design Tokens'}

> WCAG primary contrast **{dp.wcag_report.text_primary_on_bg}:1** (`targets/design/tokens.css`, `tokens.json`, `design-brief.md`)

```css
:root {{
  --sp-bg: {sem.bg};
  --sp-surface: {sem.surface};
  --sp-text-primary: {sem.text_primary};
  --sp-text-secondary: {sem.text_secondary};
  --sp-accent: {sem.accent};
  --sp-accent-secondary: {sem.accent_secondary};
  --sp-border: {sem.border};
}}
```"""
    else:
        design_section = (
            "## 4. UI / PPT 设计变量\n\n> 本专项包未提取 `color_value`，不生成原图色彩 CSS 变量；可自由搭配自有色板或叠加色彩风格包使用。"
            if is_zh
            else "## 4. UI / PPT Design Tokens\n\n> `color_value` was excluded; no color tokens generated. Pair with your own color palette or overlay a color Style Pack."
        )

    title_prefix = "Style Pack：" if is_zh else "Style Pack: "
    kind_label = f"`{meta.pack_kind}` ({dims_display})"

    return f"""# {title_prefix}{meta.name}

> **ID**: `{meta.id}` | **v{meta.version}**{parent_line} | **提取范围**: {kind_label} | **极性**: `{polarity_txt}`{rt_line}

## {'简介' if is_zh else 'Summary'}

{meta.summary}

- **{'标签' if is_zh else 'Tags'}**：{", ".join(f"`{t}`" for t in meta.tags)}
- **{'参考图数量' if is_zh else 'Sources'}**：{cv.image_count}（`{cv.dominant_aspect_ratio}`）

---

## 1. {'CV 确定性视觉遥测' if is_zh else 'Deterministic CV Telemetry'}

{palette_block}- **{'明度与对比' if is_zh else 'Tone'}**：`{cv.tone_profile.key}`，median `{cv.tone_profile.median_luminance:.2f}`，contrast `{cv.tone_profile.contrast_p95_p05:.2f}`
- **{'纹理与锐度' if is_zh else 'Texture'}**：edge `{cv.texture_metrics.edge_density:.2f}`，grain `{cv.texture_metrics.high_freq_grain:.2f}`，sharpness `{cv.texture_metrics.sharpness_score:.2f}`{craft_md}

---

## 2. {'已提取风格 DNA（Visual DNA）' if is_zh else 'Extracted Visual DNA'}

{dna_block}

### {'风格不变量（必须保留）' if is_zh else 'Positive Invariants'}
{invariants}

### {'禁忌项（必须避免）' if is_zh else 'Negative / Avoid'}
{avoids}

### {'已剥离的源图主体（防泄露护栏）' if is_zh else 'Stripped Source Subjects'}
{stripped}

---

## 3. {'生图模型快速复用模板' if is_zh else 'Quick Image Generation Prompts'}

### Natural Language (Gemini / GPT Image / Flux)
```text
{nat_prompt}
```

### Midjourney
```text
{mj_prompt}
```

### SD / SDXL
- **Positive**: `{sdxl["positive"]}`
- **Negative**: `{sdxl["negative"]}`

---

{design_section}
"""
