"""Programmatic visual style swatch card generator (swatch.png) using pure Pillow."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

from stylepack.cv.color_math import contrast_ratio, hex_to_rgb
from stylepack.schema.ir import PILLAR_LABELS_ZH, StyleIR

FONT_CANDIDATES = [
    # Windows CJK + Latin fonts
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    # macOS fonts
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
    # Linux fonts
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in FONT_CANDIDATES:
        p = Path(candidate)
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _hex_tuple(hex_code: str) -> tuple[int, int, int]:
    r, g, b = hex_to_rgb(hex_code)
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


def _best_fg(bg_hex: str) -> tuple[int, int, int]:
    return (255, 255, 255) if contrast_ratio(bg_hex, "#FFFFFF") >= contrast_ratio(bg_hex, "#111111") else (17, 17, 17)


def _truncate_px(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: float,
) -> str:
    if draw.textlength(text, font=font) <= max_width:
        return text
    ell = "…"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if draw.textlength(text[:mid] + ell, font=font) <= max_width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ell


def _render_monochrome_partial_card(style: StyleIR, out: Path) -> Path:
    """Render a neutral monochrome craft blueprint card for colorless partial Style Packs."""
    width, height = 960, 540
    bg_rgb = (24, 26, 31)
    surface_rgb = (33, 36, 44)
    border_rgb = (62, 68, 82)
    text_pri = (238, 241, 246)
    text_sec = (150, 159, 176)
    accent_rgb = (130, 158, 255)

    img = Image.new("RGB", (width, height), bg_rgb)
    draw = ImageDraw.Draw(img)

    font_title = _load_font(28)
    font_sub = _load_font(15)
    font_label = _load_font(13)
    font_small = _load_font(11)

    draw.text((36, 26), _truncate_px(draw, style.meta.name, font_title, 700), fill=text_pri, font=font_title)
    dims_txt = " · ".join(PILLAR_LABELS_ZH.get(d, d) for d in style.meta.extracted_dimensions)
    id_line = f"{style.meta.id}  |  v{style.meta.version}  |  PARTIAL ({len(style.meta.extracted_dimensions)}/8)  |  COLOR-FREE"
    draw.text((36, 66), _truncate_px(draw, id_line, font_label, 720), fill=text_sec, font=font_label)
    draw.text((36, 90), _truncate_px(draw, style.meta.summary, font_sub, 888), fill=text_pri, font=font_sub)

    # Top-right monochrome badge
    draw.rounded_rectangle([776, 30, 924, 62], radius=6, fill=surface_rgb, outline=accent_rgb)
    badge_txt = "PARTIAL · 无色彩"
    badge_w = draw.textlength(badge_txt, font=font_label)
    draw.text((776 + (148 - badge_w) / 2, 38), badge_txt, fill=text_pri, font=font_label)

    # Extracted Pillar Strip
    draw.text((36, 130), "EXTRACTED STYLE PILLARS (COLOR INTENTIONALLY USER-CONTROLLED)", fill=text_sec, font=font_small)
    draw.rounded_rectangle([36, 150, 924, 202], radius=8, fill=surface_rgb, outline=border_rgb)
    draw.text((54, 168), _truncate_px(draw, f"已提取维度：{dims_txt}", font_sub, 850), fill=accent_rgb, font=font_sub)

    # Left panel: Positive Invariants & Guardrails
    panel_y, panel_h = 222, 286
    draw.rounded_rectangle([36, panel_y, 510, panel_y + panel_h], radius=8, fill=surface_rgb, outline=border_rgb)
    draw.text((52, panel_y + 14), "CORE STYLE INVARIANTS (COLOR-AGNOSTIC)", fill=text_sec, font=font_small)
    y_cur = panel_y + 42
    for inv in style.visual_dna.constraints.positive_invariants[:5]:
        draw.text((52, y_cur), _truncate_px(draw, f"• {inv}", font_label, 438), fill=text_pri, font=font_label)
        y_cur += 34
    draw.text(
        (52, panel_y + panel_h - 32),
        "提示：复用时可自由指定配色，或直接叠加色彩专项包",
        fill=text_sec,
        font=font_small,
    )

    # Right panel: Craft Telemetry
    draw.rounded_rectangle([530, panel_y, 924, panel_y + panel_h], radius=8, fill=surface_rgb, outline=border_rgb)
    draw.text((546, panel_y + 14), "OBJECTIVE CRAFT TELEMETRY (GRAYSCALE SAFE)", fill=text_sec, font=font_small)
    cm = style.cv_telemetry.craft_metrics
    meters = [
        ("Dark Outline Ratio", cm.dark_outline_ratio if cm else 0.0),
        ("Flat Region Ratio", cm.flat_region_ratio if cm else 0.0),
        ("Detail Concentration", cm.detail_concentration if cm else 0.0),
        ("Margin Openness", cm.margin_openness if cm else 0.0),
        ("Edge Density", style.cv_telemetry.texture_metrics.edge_density),
        ("Surface Grain", style.cv_telemetry.texture_metrics.high_freq_grain),
        ("Sharpness Score", style.cv_telemetry.texture_metrics.sharpness_score),
    ]
    for i, (m_label, val) in enumerate(meters):
        my = panel_y + 44 + i * 32
        draw.text((546, my), m_label, fill=text_pri, font=font_small)
        bar_bx, bar_bw = 690, 172
        draw.rounded_rectangle([bar_bx, my + 3, bar_bx + bar_bw, my + 13], radius=4, fill=bg_rgb, outline=border_rgb)
        fill_w = max(4, int(round(bar_bw * max(0.0, min(1.0, val)))))
        draw.rounded_rectangle([bar_bx, my + 3, bar_bx + fill_w, my + 13], radius=4, fill=accent_rgb)
        draw.text((bar_bx + bar_bw + 8, my), f"{val:.2f}", fill=text_sec, font=font_small)

    img.save(out, format="PNG")
    return out


def render_swatch_card(style: StyleIR, output_path: str | Path) -> Path:
    """Render a 960x540 copyright-free visual style card (or monochrome craft blueprint for colorless partial packs)."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    if style.design_projection is None or not style.cv_telemetry.palette:
        return _render_monochrome_partial_card(style, out)

    width, height = 960, 540
    sem = style.design_projection.semantic_colors
    bg_rgb = _hex_tuple(sem.bg)
    surface_rgb = _hex_tuple(sem.surface)
    border_rgb = _hex_tuple(sem.border)
    text_pri = _hex_tuple(sem.text_primary)
    text_sec = _hex_tuple(sem.text_secondary)
    accent_rgb = _hex_tuple(sem.accent)

    img = Image.new("RGB", (width, height), bg_rgb)
    draw = ImageDraw.Draw(img)

    font_title = _load_font(28)
    font_sub = _load_font(15)
    font_label = _load_font(13)
    font_small = _load_font(11)

    # Outer header
    draw.text((36, 26), _truncate_px(draw, style.meta.name, font_title, 740), fill=text_pri, font=font_title)
    id_line = f"{style.meta.id}  |  v{style.meta.version}  |  {style.design_projection.theme_polarity.upper()}  |  {style.cv_telemetry.tone_profile.key}"
    draw.text((36, 66), _truncate_px(draw, id_line, font_label, 740), fill=text_sec, font=font_label)
    draw.text((36, 90), _truncate_px(draw, style.meta.summary, font_sub, 888), fill=text_pri, font=font_sub)

    # Accent badge top-right
    wcag_tag = "WCAG AAA" if style.design_projection.wcag_report.passes_aaa_primary else (
        "WCAG AA" if style.design_projection.wcag_report.passes_aa else "WCAG CHECK"
    )
    badge_x1, badge_y1, badge_x2, badge_y2 = 812, 30, 924, 62
    draw.rounded_rectangle([badge_x1, badge_y1, badge_x2, badge_y2], radius=6, fill=accent_rgb)
    draw.text((badge_x1 + 14, badge_y1 + 8), wcag_tag, fill=_hex_tuple(sem.accent_on_accent), font=font_label)

    # Section 1: Proportional CV Palette Bar
    draw.text((36, 128), "EXTRACTED CV PALETTE (OKLCH PROPORTIONAL)", fill=text_sec, font=font_small)
    bar_x, bar_y, bar_w, bar_h = 36, 148, 888, 52
    draw.rounded_rectangle([bar_x - 1, bar_y - 1, bar_x + bar_w + 1, bar_y + bar_h + 1], radius=6, outline=border_rgb)
    cursor_x = float(bar_x)
    total_ratio = sum(s.ratio for s in style.cv_telemetry.palette) or 1.0
    for idx, swatch in enumerate(style.cv_telemetry.palette):
        seg_w = bar_w * (swatch.ratio / total_ratio)
        x2 = bar_x + bar_w if idx == len(style.cv_telemetry.palette) - 1 else cursor_x + seg_w
        draw.rectangle([int(round(cursor_x)), bar_y, int(round(x2)), bar_y + bar_h], fill=_hex_tuple(swatch.hex))
        if seg_w >= 72:
            draw.text(
                (int(round(cursor_x)) + 8, bar_y + 18),
                f"{swatch.hex} {int(round(swatch.ratio * 100))}%",
                fill=_best_fg(swatch.hex),
                font=font_small,
            )
        cursor_x = x2

    # Palette chip row
    chip_y = 212
    swatches = style.cv_telemetry.palette[:7]
    chip_gap = 10
    chip_w = (888 - chip_gap * (len(swatches) - 1)) // max(1, len(swatches))
    for i, swatch in enumerate(swatches):
        cx = 36 + i * (chip_w + chip_gap)
        draw.rounded_rectangle([cx, chip_y, cx + chip_w, chip_y + 56], radius=6, fill=surface_rgb, outline=border_rgb)
        draw.rounded_rectangle([cx + 6, chip_y + 6, cx + chip_w - 6, chip_y + 28], radius=4, fill=_hex_tuple(swatch.hex))
        draw.text((cx + 8, chip_y + 34), f"{swatch.hex}", fill=text_pri, font=font_small)

    # Section 2: Left = Calibrated Semantic UI Tokens, Right = Telemetry Meters
    panel_y = 286
    panel_h = 224
    # Left panel
    draw.rounded_rectangle([36, panel_y, 510, panel_y + panel_h], radius=8, fill=surface_rgb, outline=border_rgb)
    draw.text((52, panel_y + 14), "CALIBRATED DESIGN TOKENS (UI / PPT)", fill=text_sec, font=font_small)

    token_items = [
        ("bg", sem.bg),
        ("surface", sem.surface),
        ("elevated", sem.surface_elevated),
        ("text-pri", sem.text_primary),
        ("text-sec", sem.text_secondary),
        ("accent", sem.accent),
        ("accent-2", sem.accent_secondary),
        ("border", sem.border),
    ]
    for idx, (label, hx) in enumerate(token_items):
        col = idx % 2
        row = idx // 2
        tx = 52 + col * 218
        ty = panel_y + 42 + row * 40
        draw.rounded_rectangle([tx, ty, tx + 28, ty + 28], radius=5, fill=_hex_tuple(hx), outline=border_rgb)
        draw.text((tx + 38, ty + 1), label, fill=text_pri, font=font_label)
        draw.text((tx + 38, ty + 16), hx, fill=text_sec, font=font_small)

    # Right panel
    draw.rounded_rectangle([530, panel_y, 924, panel_y + panel_h], radius=8, fill=surface_rgb, outline=border_rgb)
    draw.text((546, panel_y + 14), "VISUAL TELEMETRY & MEDIUM", fill=text_sec, font=font_small)

    meters = [
        ("Median Luminance", style.cv_telemetry.tone_profile.median_luminance),
        ("Contrast (p95-p05)", style.cv_telemetry.tone_profile.contrast_p95_p05),
        ("Saturation (p90)", style.cv_telemetry.saturation_stats.p90),
        ("Edge Density", style.cv_telemetry.texture_metrics.edge_density),
        ("Surface Grain", style.cv_telemetry.texture_metrics.high_freq_grain),
    ]
    for i, (m_label, val) in enumerate(meters):
        my = panel_y + 42 + i * 28
        draw.text((546, my), m_label, fill=text_pri, font=font_small)
        bar_bx = 682
        bar_bw = 178
        draw.rounded_rectangle([bar_bx, my + 3, bar_bx + bar_bw, my + 13], radius=4, fill=bg_rgb, outline=border_rgb)
        fill_w = max(4, int(round(bar_bw * max(0.0, min(1.0, val)))))
        draw.rounded_rectangle([bar_bx, my + 3, bar_bx + fill_w, my + 13], radius=4, fill=accent_rgb)
        draw.text((bar_bx + bar_bw + 8, my), f"{val:.2f}", fill=text_sec, font=font_small)

    med_raw = (
        style.visual_dna.medium_and_texture.primary_medium
        if style.visual_dna.medium_and_texture
        else ", ".join(style.meta.extracted_dimensions)
    )
    med_text = _truncate_px(draw, f"Medium: {med_raw}", font_small, 360)
    draw.text((546, panel_y + 188), med_text, fill=text_sec, font=font_small)

    img.save(out, format="PNG")
    return out
