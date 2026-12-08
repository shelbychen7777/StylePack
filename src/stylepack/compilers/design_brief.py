"""Compile design-brief.md tailored for Frontend UI, PPT, and Poster generation Agents."""

from __future__ import annotations

from stylepack.schema.ir import StyleIR


def compile_design_brief(style: StyleIR) -> str:
    dp = style.design_projection
    dna = style.visual_dna
    is_zh = style.meta.language.lower().startswith("zh")

    invariants = "\n".join(f"- {item}" for item in dna.constraints.positive_invariants)
    avoids = "\n".join(f"- {item}" for item in dna.constraints.negative_avoid) or "- (none)"

    if dp is None:
        dims = ", ".join(style.meta.extracted_dimensions)
        if is_zh:
            return f"""# 局部专项设计说明：{style.meta.name}

> Style ID: `{style.meta.id}` (v{style.meta.version}) | 类型：`partial`（已提取维度：`{dims}`）

本风格包在提取前**刻意排除了「色彩影调（color_value）」**，因此不生成原图色彩变量，色彩与主题极性完全由你或叠加的色彩风格包主动决定。

## 简介

{style.meta.summary}

## 必须坚持（Invariants）
{invariants}

## 必须避免（Anti-Patterns）
{avoids}
"""
        return f"""# Partial Style Design Note: {style.meta.name}

> Style ID: `{style.meta.id}` (v{style.meta.version}) | Kind: `partial` (extracted: `{dims}`)

`color_value` was intentionally excluded during extraction, so no color tokens are imposed. Combine with your own color direction or an overlay color Style Pack.

## Summary
{style.meta.summary}

## Positive Invariants
{invariants}

## Avoid
{avoids}
"""

    sem = dp.semantic_colors
    wcag = dp.wcag_report
    fonts = ", ".join(dp.typography_pairing.suggested_fonts)
    adjusted = ", ".join(wcag.auto_adjusted_tokens) if wcag.auto_adjusted_tokens else ("无（原始映射即达标）" if is_zh else "None")

    cs_harmony = dna.color_system.harmony if dna.color_system else "derived from CV"
    cs_temp = dna.color_system.temperature if dna.color_system else "balanced"
    cs_contrast = dna.color_system.contrast_character if dna.color_system else "calibrated"
    med_pri = dna.medium_and_texture.primary_medium if dna.medium_and_texture else "custom"
    med_grain = dna.medium_and_texture.surface_grain if dna.medium_and_texture else "clean"
    mood_str = ", ".join(dna.atmosphere_and_semantics.mood_keywords) if dna.atmosphere_and_semantics else "-"

    if is_zh:
        return f"""# 设计落地规范（Design Brief）：{style.meta.name}

> Style ID: `{style.meta.id}` (v{style.meta.version}) | 主题极性：`{dp.theme_polarity}` | 适用场景：`{", ".join(style.meta.suitable_for)}`

## 1. 视觉基调与使用定位

{style.meta.summary}

- **色彩调性**：{cs_harmony} / {cs_temp}
- **光影与对比**：{cs_contrast}
- **媒介质感参考**：{med_pri}（{med_grain}）
- **情绪关键词**：{mood_str}

## 2. 语义色板与 WCAG 可读性校准

> 所有前端网页、PPT 与海报正文均应优先使用下列**语义色槽**（对应 `tokens.css` 与 `tokens.json`），避免直接拿原图高饱和色做大面积背景导致文字不可读。

| 语义色槽 | CSS 变量 | HEX | 建议用途 |
| :--- | :--- | :--- | :--- |
| 主背景 | `--sp-bg` | `{sem.bg}` | 页面主画布 / PPT 母版背景 |
| 卡片层 | `--sp-surface` | `{sem.surface}` | 内容卡片、侧边栏、图表容器 |
| 浮层 | `--sp-surface-elevated` | `{sem.surface_elevated}` | 弹窗、悬停态、强调信息卡 |
| 主文字 | `--sp-text-primary` | `{sem.text_primary}` | 标题与核心正文（对比度 **{wcag.text_primary_on_bg}:1**） |
| 辅文字 | `--sp-text-secondary` | `{sem.text_secondary}` | 副标题、图注、时间元数据（对比度 **{wcag.text_secondary_on_bg}:1**） |
| 主强调色 | `--sp-accent` | `{sem.accent}` | 主按钮、关键数据高亮、核心焦点（对比度 **{wcag.accent_on_bg}:1**） |
| 辅强调色 | `--sp-accent-secondary` | `{sem.accent_secondary}` | 次级标签、对比曲线、辅助装饰 |
| 强调按钮文字 | `--sp-accent-on-accent` | `{sem.accent_on_accent}` | 落在 `--sp-accent` 上的文字与图标（对比度 **{wcag.accent_on_accent_ratio}:1**） |
| 边框线 | `--sp-border` | `{sem.border}` | 细分割线、输入框与卡片描边 |

- **WCAG AA 状态**：`{"通过" if wcag.passes_aa else "需复核"}`（主文字 AAA：`{"通过" if wcag.passes_aaa_primary else "AA 达标"}`）
- **自动校准色槽**：{adjusted}

## 3. 表面材质、圆角与阴影策略

- **圆角语言**：{dp.surface_style.border_radius}
- **阴影配方**：`{dp.surface_style.shadow_recipe}`
- **材质/纹理层**：{dp.surface_style.texture_hint}
- **边框处理**：`{dp.surface_style.border_style}`

## 4. 字体搭配与版面节奏

- **标题字体气质**：{dp.typography_pairing.display_style}
- **正文字体气质**：{dp.typography_pairing.body_style}
- **推荐字体栈**：{fonts}
- **字距与行距**：{dp.typography_pairing.letter_spacing_feel}
- **留白比例**：{dp.layout_rhythm.whitespace}
- **层级节奏**：{dp.layout_rhythm.hierarchy}
- **栅格倾向**：{dp.layout_rhythm.grid_feel}

## 5. 场景执行要点（Web UI / PPT / 海报）

- **Web UI**：直接导入 `targets/design/tokens.css`，主背景保持低彩度呼吸感，单屏同时使用 `--sp-accent` 的面积建议控制在 10% 以内。
- **PPT 幻灯片**：母版使用 `--sp-bg` 与 `--sp-text-primary`，数据卡片用 `--sp-surface` + `--sp-border`，每页只用 `--sp-accent` 点亮 1~2 个核心结论。
- **平面海报**：可在主视觉区适度放大原始 `cv_telemetry.palette` 的高对比比例，并叠加轻量纹理层，但正文信息区仍坚持 WCAG 安全对比度。

## 6. 必须坚持与必须避免

### 必须坚持（Invariants）
{invariants}

### 必须避免（Anti-Patterns）
{avoids}
"""

    return f"""# Design Brief: {style.meta.name}

> Style ID: `{style.meta.id}` (v{style.meta.version}) | Polarity: `{dp.theme_polarity}` | Suitable for: `{", ".join(style.meta.suitable_for)}`

## 1. Visual Direction

{style.meta.summary}

- **Color Harmony**: {cs_harmony} / {cs_temp}
- **Lighting & Contrast**: {cs_contrast}
- **Material Reference**: {med_pri} ({med_grain})
- **Mood**: {mood_str}

## 2. WCAG-Calibrated Semantic Color System

| Role | CSS Variable | HEX | Notes |
| :--- | :--- | :--- | :--- |
| Canvas BG | `--sp-bg` | `{sem.bg}` | Main page or slide backdrop |
| Surface | `--sp-surface` | `{sem.surface}` | Cards, panels, chart containers |
| Elevated | `--sp-surface-elevated` | `{sem.surface_elevated}` | Modals, popovers, hover states |
| Primary Text | `--sp-text-primary` | `{sem.text_primary}` | Contrast **{wcag.text_primary_on_bg}:1** on bg |
| Secondary Text | `--sp-text-secondary` | `{sem.text_secondary}` | Contrast **{wcag.text_secondary_on_bg}:1** on bg |
| Accent | `--sp-accent` | `{sem.accent}` | Primary CTA / focal highlight (**{wcag.accent_on_bg}:1** on bg) |
| Accent Secondary | `--sp-accent-secondary` | `{sem.accent_secondary}` | Secondary highlights & data series |
| On Accent | `--sp-accent-on-accent` | `{sem.accent_on_accent}` | Ink on accent (**{wcag.accent_on_accent_ratio}:1**) |
| Border | `--sp-border` | `{sem.border}` | Hairline dividers & card borders |

- **WCAG AA Passed**: `{wcag.passes_aa}` (AAA primary: `{wcag.passes_aaa_primary}`)
- **Auto-adjusted tokens**: {adjusted}

## 3. Surfaces, Radius & Elevation

- **Border Radius**: {dp.surface_style.border_radius}
- **Shadow**: `{dp.surface_style.shadow_recipe}`
- **Texture Hint**: {dp.surface_style.texture_hint}

## 4. Typography & Layout Rhythm

- **Display**: {dp.typography_pairing.display_style}
- **Body**: {dp.typography_pairing.body_style}
- **Suggested Fonts**: {fonts}
- **Whitespace**: {dp.layout_rhythm.whitespace}
- **Hierarchy**: {dp.layout_rhythm.hierarchy}
- **Grid Feel**: {dp.layout_rhythm.grid_feel}

## 5. Do's & Don'ts

### Positive Invariants
{invariants}

### Avoid
{avoids}
"""
