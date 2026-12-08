"""Live native Qt UI Card + 16:9 PPT Slide Mockup Previewer driven directly by DesignProjection."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from stylepack.compilers.design_tokens import compile_tokens_css, dump_tokens_json
from stylepack.schema.ir import PILLAR_LABELS_ZH, StyleIR


def _parse_radius_px(radius_hint: str) -> int:
    low = radius_hint.lower()
    if any(k in low for k in ("sharp", "2px", "4px", "brutalist")):
        return 4
    if any(k in low for k in ("14px", "16px", "20px", "organic", "rounded", "clay")):
        return 16
    return 9


class LivePreviewWidget(QWidget):
    """Renders real-time Web UI card mockup, PPT slide mockup, WCAG contrast report, and CSS/JSON tokens."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._style: Optional[StyleIR] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # Top WCAG live badge strip (2-row layout prevents long detail text from squeezing splitter)
        wcag_bar = QHBoxLayout()
        title = QLabel("实时跨模态设计预览（UI / PPT / WCAG）")
        title.setObjectName("SectionHeader")
        self.wcag_badge = QLabel("WCAG --")
        self.wcag_badge.setObjectName("BadgePass")
        wcag_bar.addWidget(title)
        wcag_bar.addStretch(1)
        wcag_bar.addWidget(self.wcag_badge)
        root.addLayout(wcag_bar)

        self.wcag_detail = QLabel("")
        self.wcag_detail.setObjectName("MutedLabel")
        self.wcag_detail.setWordWrap(True)
        root.addWidget(self.wcag_detail)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)

        # Tab 1: Web UI Live Mockup
        self.ui_canvas = QFrame()
        self._build_ui_mockup()
        self.tabs.addTab(self.ui_canvas, "Web UI 样张")

        # Tab 2: 16:9 PPT Slide Mockup
        self.ppt_canvas = QFrame()
        self._build_ppt_mockup()
        self.tabs.addTab(self.ppt_canvas, "PPT 幻灯片样张")

        # Tab 3: CSS & W3C Tokens
        tok_page = QWidget()
        tok_lay = QVBoxLayout(tok_page)
        tok_lay.setContentsMargins(6, 6, 6, 6)
        tok_lay.setSpacing(6)
        btn_row = QHBoxLayout()
        self.copy_css_btn = QPushButton("复制 tokens.css")
        self.copy_css_btn.clicked.connect(self._copy_css)
        self.copy_json_btn = QPushButton("复制 tokens.json")
        self.copy_json_btn.clicked.connect(self._copy_json)
        btn_row.addWidget(self.copy_css_btn)
        btn_row.addWidget(self.copy_json_btn)
        btn_row.addStretch(1)
        tok_lay.addLayout(btn_row)
        self.css_view = QPlainTextEdit()
        self.css_view.setReadOnly(True)
        tok_lay.addWidget(self.css_view, 1)
        self.tabs.addTab(tok_page, "CSS / W3C Tokens")

        # Bottom Semantic Token Swatch Matrix
        self.token_matrix = QFrame()
        self.token_matrix.setObjectName("InnerCard")
        self.matrix_grid = QGridLayout(self.token_matrix)
        self.matrix_grid.setContentsMargins(10, 8, 10, 8)
        self.matrix_grid.setSpacing(6)
        root.addWidget(self.token_matrix)

    def _build_ui_mockup(self) -> None:
        lay = QVBoxLayout(self.ui_canvas)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        # Mock Navbar
        nav = QHBoxLayout()
        self.ui_brand = QLabel("STUDIO · BRAND")
        self.ui_nav_links = QLabel("作品集    设计规范    关于")
        self.ui_nav_cta = QPushButton("开始体验")
        self.ui_nav_cta.setEnabled(False)
        nav.addWidget(self.ui_brand)
        nav.addStretch(1)
        nav.addWidget(self.ui_nav_links)
        nav.addSpacing(12)
        nav.addWidget(self.ui_nav_cta)
        lay.addLayout(nav)

        # Hero Block
        self.ui_kicker = QLabel("STYLEPACK LIVE PREVIEW")
        self.ui_hero_title = QLabel("让视觉风格成为可复用的工程资产")
        self.ui_hero_title.setWordWrap(True)
        self.ui_hero_sub = QLabel(
            "本样张直接由当前 Style Pack 的 OKLCH 校准色槽实时渲染，用于直观检验文字可读性、卡片层次与强调色张力。"
        )
        self.ui_hero_sub.setWordWrap(True)
        lay.addWidget(self.ui_kicker)
        lay.addWidget(self.ui_hero_title)
        lay.addWidget(self.ui_hero_sub)

        btn_row = QHBoxLayout()
        self.ui_primary_btn = QPushButton("主强调动作 (CTA)")
        self.ui_primary_btn.setEnabled(False)
        self.ui_sec_btn = QPushButton("次级按钮")
        self.ui_sec_btn.setEnabled(False)
        btn_row.addWidget(self.ui_primary_btn)
        btn_row.addWidget(self.ui_sec_btn)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)

        # Two surface cards
        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.ui_card_a = QFrame()
        ca = QVBoxLayout(self.ui_card_a)
        self.ui_card_a_tag = QLabel("SURFACE · CARD")
        self.ui_card_a_num = QLabel("93.2%")
        self.ui_card_a_desc = QLabel("Round-Trip 风格保真度与可读性兼得")
        self.ui_card_a_desc.setWordWrap(True)
        ca.addWidget(self.ui_card_a_tag)
        ca.addWidget(self.ui_card_a_num)
        ca.addWidget(self.ui_card_a_desc)

        self.ui_card_b = QFrame()
        cb = QVBoxLayout(self.ui_card_b)
        self.ui_card_b_tag = QLabel("ELEVATED · ACCENT")
        self.ui_card_b_num = QLabel("WCAG AAA")
        self.ui_card_b_desc = QLabel("自动校准正文与按钮文字对比度")
        self.ui_card_b_desc.setWordWrap(True)
        cb.addWidget(self.ui_card_b_tag)
        cb.addWidget(self.ui_card_b_num)
        cb.addWidget(self.ui_card_b_desc)

        cards.addWidget(self.ui_card_a, 1)
        cards.addWidget(self.ui_card_b, 1)
        lay.addLayout(cards)
        lay.addStretch(1)

    def _build_ppt_mockup(self) -> None:
        lay = QVBoxLayout(self.ppt_canvas)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(12)

        top = QHBoxLayout()
        self.ppt_kicker = QLabel("01 / 视觉风格系统提案")
        self.ppt_badge = QLabel("16:9 SLIDE MASTER")
        top.addWidget(self.ppt_kicker)
        top.addStretch(1)
        top.addWidget(self.ppt_badge)
        lay.addLayout(top)

        self.ppt_title = QLabel("用同一套视觉 DNA 统一生图与汇报演示")
        self.ppt_title.setWordWrap(True)
        lay.addWidget(self.ppt_title)

        body = QHBoxLayout()
        body.setSpacing(12)

        self.ppt_left_card = QFrame()
        pl = QVBoxLayout(self.ppt_left_card)
        self.ppt_left_h = QLabel("核心视觉不变量")
        self.ppt_left_b = QLabel("• 纸面/底色呼吸留白\n• 明确的主辅色阶层级\n• 统一的材质颗粒与圆角语言")
        self.ppt_left_b.setWordWrap(True)
        pl.addWidget(self.ppt_left_h)
        pl.addWidget(self.ppt_left_b)
        pl.addStretch(1)

        self.ppt_right_card = QFrame()
        pr = QVBoxLayout(self.ppt_right_card)
        self.ppt_stat_label = QLabel("关键结论高亮")
        self.ppt_stat_big = QLabel("16.7 : 1")
        self.ppt_stat_note = QLabel("主标题与背景对比度，投影仪下依然清晰锐利")
        self.ppt_stat_note.setWordWrap(True)
        pr.addWidget(self.ppt_stat_label)
        pr.addWidget(self.ppt_stat_big)
        pr.addWidget(self.ppt_stat_note)
        pr.addStretch(1)

        body.addWidget(self.ppt_left_card, 3)
        body.addWidget(self.ppt_right_card, 2)
        lay.addLayout(body, 1)

        self.ppt_footer = QLabel("STYLEPACK DESIGN BRIEF  ·  AUTO-CALIBRATED PALETTE")
        lay.addWidget(self.ppt_footer)

    def set_style(self, style: Optional[StyleIR]) -> None:
        self._style = style
        if style is None:
            self.wcag_badge.setText("WCAG --")
            self.wcag_detail.setText("")
            self.css_view.setPlainText("")
            return

        dp = style.design_projection
        if dp is None:
            # Color-free partial Style Pack: reset BOTH Web UI and PPT canvases cleanly to monochrome blueprint
            dim_labels_zh = [PILLAR_LABELS_ZH.get(d, d) for d in style.meta.extracted_dimensions]
            dims_joined = " · ".join(dim_labels_zh)
            invs = style.visual_dna.constraints.positive_invariants[:4]

            self.wcag_badge.setText("无色彩专项包")
            self.wcag_badge.setObjectName("BadgeWarn")
            self.wcag_badge.style().unpolish(self.wcag_badge)
            self.wcag_badge.style().polish(self.wcag_badge)
            self.wcag_detail.setText(f"已提取 {len(dim_labels_zh)}/8 维：{dims_joined}（色彩由你主动控制）")

            # Monochrome Web UI blueprint (clear all stale colors from any previous full pack)
            self.ui_canvas.setStyleSheet(
                "QFrame { background-color: #181B22; border: 1px dashed #3A4252; border-radius: 8px; }"
            )
            self.ui_brand.setStyleSheet(
                "color: #E2E7F0; font-weight: 800; font-size: 13px; background: transparent; border: none;"
            )
            self.ui_nav_links.setStyleSheet(
                "color: #7E8799; font-size: 12px; background: transparent; border: none;"
            )
            self.ui_nav_cta.setStyleSheet(
                "background-color: #2A303E; color: #CDD4E0; border: 1px solid #3D4556; "
                "border-radius: 6px; padding: 4px 10px; font-weight: 700; font-size: 11px;"
            )
            self.ui_kicker.setStyleSheet(
                "color: #829EFF; font-weight: 700; font-size: 11px; letter-spacing: 1px; background: transparent; border: none;"
            )
            self.ui_hero_title.setText(f"{style.meta.name}（无色彩专项包）")
            self.ui_hero_title.setStyleSheet(
                "color: #EEF1F6; font-size: 18px; font-weight: 800; background: transparent; border: none;"
            )
            self.ui_hero_sub.setText(
                "本风格包提取前刻意排除了色彩影调（color_value），不强行生成原图色板；"
                "请到「③ 测试与验证台」自由填写配色方向或叠加色彩专项包。"
            )
            self.ui_hero_sub.setStyleSheet(
                "color: #9AA3B5; font-size: 12px; background: transparent; border: none;"
            )
            self.ui_primary_btn.setStyleSheet(
                "background-color: #2B3345; color: #D8E2FF; border: 1px solid #4A5B82; "
                "border-radius: 6px; padding: 7px 14px; font-weight: 700;"
            )
            self.ui_sec_btn.setStyleSheet(
                "background-color: #1F232C; color: #9DA6B8; border: 1px solid #343A46; "
                "border-radius: 6px; padding: 7px 14px; font-weight: 600;"
            )
            self.ui_card_a.setStyleSheet(
                "QFrame { background-color: #1E222B; border: 1px solid #323846; border-radius: 6px; }"
            )
            self.ui_card_a_tag.setStyleSheet(
                "color: #829EFF; font-size: 10px; font-weight: 700; background: transparent; border: none;"
            )
            self.ui_card_a_num.setText(f"{len(dim_labels_zh)} / 8 维")
            self.ui_card_a_num.setStyleSheet(
                "color: #EEF1F6; font-size: 18px; font-weight: 800; background: transparent; border: none;"
            )
            self.ui_card_a_desc.setText(dims_joined)
            self.ui_card_a_desc.setStyleSheet(
                "color: #9AA3B5; font-size: 11px; background: transparent; border: none;"
            )
            self.ui_card_b.setStyleSheet(
                "QFrame { background-color: #1E222B; border: 1px dashed #4A5670; border-radius: 6px; }"
            )
            self.ui_card_b_tag.setStyleSheet(
                "color: #F4C45A; font-size: 10px; font-weight: 700; background: transparent; border: none;"
            )
            self.ui_card_b_num.setText("COLOR-FREE")
            self.ui_card_b_num.setStyleSheet(
                "color: #EEF1F6; font-size: 17px; font-weight: 800; background: transparent; border: none;"
            )
            self.ui_card_b_desc.setText("色彩由你自主掌控，支持叠加色彩专项包")
            self.ui_card_b_desc.setStyleSheet(
                "color: #9AA3B5; font-size: 11px; background: transparent; border: none;"
            )

            # Monochrome PPT Slide blueprint (ensures zero stale state from previous full color pack)
            self.ppt_canvas.setStyleSheet(
                "QFrame { background-color: #181B22; border: 1px dashed #3A4252; border-radius: 8px; }"
            )
            self.ppt_kicker.setText("01 / 无色彩专项风格规范（COLOR-FREE PARTIAL）")
            self.ppt_kicker.setStyleSheet(
                "color: #829EFF; font-size: 11px; font-weight: 700; background: transparent; border: none;"
            )
            self.ppt_badge.setText("PARTIAL BLUEPRINT")
            self.ppt_badge.setStyleSheet(
                "background-color: #232732; color: #F4C45A; border: 1px solid #4A4024; "
                "border-radius: 6px; padding: 2px 8px; font-size: 10px; font-weight: 700;"
            )
            self.ppt_title.setText(f"{style.meta.name} · 专项工艺规范页")
            self.ppt_title.setStyleSheet(
                "color: #EEF1F6; font-size: 19px; font-weight: 800; background: transparent; border: none;"
            )
            self.ppt_left_card.setStyleSheet(
                "QFrame { background-color: #1F232C; border: 1px solid #323846; border-radius: 6px; }"
            )
            self.ppt_left_h.setText("核心风格不变量（不锁原图色彩）")
            self.ppt_left_h.setStyleSheet(
                "color: #EEF1F6; font-size: 13px; font-weight: 700; background: transparent; border: none;"
            )
            self.ppt_left_b.setText(
                "\n".join(f"• {x}" for x in invs) if invs else "• 仅约束已勾选的结构/线条/构图维度"
            )
            self.ppt_left_b.setStyleSheet(
                "color: #A4AEBF; font-size: 11px; background: transparent; border: none;"
            )
            self.ppt_right_card.setStyleSheet(
                "QFrame { background-color: #232732; border: 1px dashed #556484; border-radius: 6px; }"
            )
            self.ppt_stat_label.setText("已提取风格维度")
            self.ppt_stat_label.setStyleSheet(
                "color: #F4C45A; font-size: 11px; font-weight: 700; background: transparent; border: none;"
            )
            self.ppt_stat_big.setText(f"{len(dim_labels_zh)} / 8")
            self.ppt_stat_big.setStyleSheet(
                "color: #829EFF; font-size: 26px; font-weight: 800; background: transparent; border: none;"
            )
            self.ppt_stat_note.setText(
                f"{dims_joined}\n\n本包不含原图色板，不生成色彩 Token；请在「③ 测试与验证台」自由指定配色或叠加色彩专项包。"
            )
            self.ppt_stat_note.setStyleSheet(
                "color: #CDD4E0; font-size: 11px; background: transparent; border: none;"
            )
            self.ppt_footer.setText(
                f"{style.meta.id.upper()}  ·  v{style.meta.version}  ·  COLOR-FREE PARTIAL"
            )
            self.ppt_footer.setStyleSheet(
                "color: #7E8799; font-size: 10px; background: transparent; border: none;"
            )

            self.css_view.setPlainText(compile_tokens_css(style))
            while self.matrix_grid.count():
                item = self.matrix_grid.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.setParent(None)
                    w.deleteLater()
            for idx, (pkey, label_zh) in enumerate(zip(style.meta.extracted_dimensions, dim_labels_zh)):
                chip = QFrame()
                chip.setStyleSheet("background-color: #1C212E; border: 1px solid #35415C; border-radius: 5px;")
                hl = QHBoxLayout(chip)
                hl.setContentsMargins(8, 4, 8, 4)
                txt = QLabel(f"● {label_zh}")
                txt.setToolTip(pkey)
                txt.setStyleSheet("font-size: 11px; font-weight: 600; color: #A5B8FF; background: transparent; border: none;")
                hl.addWidget(txt)
                self.matrix_grid.addWidget(chip, idx // 4, idx % 4)
            return

        sem = dp.semantic_colors
        wcag = dp.wcag_report
        r = _parse_radius_px(dp.surface_style.border_radius)

        # Update WCAG header
        if wcag.passes_aaa_primary and wcag.passes_aa:
            self.wcag_badge.setText("WCAG AAA")
            self.wcag_badge.setObjectName("BadgePass")
        elif wcag.passes_aa:
            self.wcag_badge.setText("WCAG AA")
            self.wcag_badge.setObjectName("BadgePass")
        else:
            self.wcag_badge.setText("WCAG CHECK")
            self.wcag_badge.setObjectName("BadgeWarn")
        self.wcag_badge.style().unpolish(self.wcag_badge)
        self.wcag_badge.style().polish(self.wcag_badge)
        self.wcag_detail.setText(
            f"正文 {wcag.text_primary_on_bg}:1 | 辅字 {wcag.text_secondary_on_bg}:1 | "
            f"强调 {wcag.accent_on_bg}:1 | 按钮字 {wcag.accent_on_accent_ratio}:1"
        )

        # Style Web UI mockup live
        self.ui_card_a_desc.setText("Round-Trip 风格保真度与可读性兼得")
        self.ui_card_b_desc.setText("自动校准正文与按钮文字对比度")
        self.ui_canvas.setStyleSheet(
            f"QFrame {{ background-color: {sem.bg}; border: 1px solid {sem.border}; border-radius: 8px; }}"
        )
        self.ui_brand.setStyleSheet(
            f"color: {sem.text_primary}; font-weight: 800; font-size: 13px; background: transparent; border: none;"
        )
        self.ui_nav_links.setStyleSheet(
            f"color: {sem.text_secondary}; font-size: 12px; background: transparent; border: none;"
        )
        self.ui_nav_cta.setStyleSheet(
            f"background-color: {sem.accent}; color: {sem.accent_on_accent}; border: none; "
            f"border-radius: {r}px; padding: 4px 10px; font-weight: 700; font-size: 11px;"
        )
        self.ui_kicker.setStyleSheet(
            f"color: {sem.accent}; font-weight: 700; font-size: 11px; letter-spacing: 1px; background: transparent; border: none;"
        )
        self.ui_hero_title.setText(style.meta.name)
        self.ui_hero_title.setStyleSheet(
            f"color: {sem.text_primary}; font-size: 20px; font-weight: 800; background: transparent; border: none;"
        )
        self.ui_hero_sub.setText(style.meta.summary)
        self.ui_hero_sub.setStyleSheet(
            f"color: {sem.text_secondary}; font-size: 12px; background: transparent; border: none;"
        )
        self.ui_primary_btn.setStyleSheet(
            f"background-color: {sem.accent}; color: {sem.accent_on_accent}; border: none; "
            f"border-radius: {r}px; padding: 7px 14px; font-weight: 700;"
        )
        self.ui_sec_btn.setStyleSheet(
            f"background-color: {sem.surface}; color: {sem.text_primary}; border: 1px solid {sem.border}; "
            f"border-radius: {r}px; padding: 7px 14px; font-weight: 600;"
        )
        self.ui_card_a.setStyleSheet(
            f"QFrame {{ background-color: {sem.surface}; border: 1px solid {sem.border}; border-radius: {r}px; }}"
        )
        self.ui_card_a_tag.setStyleSheet(
            f"color: {sem.accent_secondary}; font-size: 10px; font-weight: 700; background: transparent; border: none;"
        )
        self.ui_card_a_num.setText(f"{wcag.text_primary_on_bg}:1")
        self.ui_card_a_num.setStyleSheet(
            f"color: {sem.text_primary}; font-size: 18px; font-weight: 800; background: transparent; border: none;"
        )
        self.ui_card_a_desc.setStyleSheet(
            f"color: {sem.text_secondary}; font-size: 11px; background: transparent; border: none;"
        )
        self.ui_card_b.setStyleSheet(
            f"QFrame {{ background-color: {sem.surface_elevated}; border: 1px solid {sem.accent}; border-radius: {r}px; }}"
        )
        self.ui_card_b_tag.setStyleSheet(
            f"color: {sem.accent}; font-size: 10px; font-weight: 700; background: transparent; border: none;"
        )
        self.ui_card_b_num.setText(dp.theme_polarity.upper())
        self.ui_card_b_num.setStyleSheet(
            f"color: {sem.text_primary}; font-size: 18px; font-weight: 800; background: transparent; border: none;"
        )
        self.ui_card_b_desc.setStyleSheet(
            f"color: {sem.text_secondary}; font-size: 11px; background: transparent; border: none;"
        )

        # Style PPT Slide mockup live
        self.ppt_kicker.setText("01 / 视觉风格系统提案")
        self.ppt_badge.setText("16:9 SLIDE MASTER")
        self.ppt_left_h.setText("核心视觉不变量")
        self.ppt_stat_label.setText("关键结论高亮")
        self.ppt_stat_note.setText("主标题与背景对比度，投影仪下依然清晰锐利")
        self.ppt_canvas.setStyleSheet(
            f"QFrame {{ background-color: {sem.bg}; border: 1px solid {sem.border}; border-radius: 8px; }}"
        )
        self.ppt_kicker.setStyleSheet(
            f"color: {sem.accent}; font-size: 11px; font-weight: 700; background: transparent; border: none;"
        )
        self.ppt_badge.setStyleSheet(
            f"background-color: {sem.surface}; color: {sem.text_secondary}; border: 1px solid {sem.border}; "
            f"border-radius: {r}px; padding: 2px 8px; font-size: 10px;"
        )
        self.ppt_title.setText(f"{style.meta.name} · 视觉系统演示页")
        self.ppt_title.setStyleSheet(
            f"color: {sem.text_primary}; font-size: 19px; font-weight: 800; background: transparent; border: none;"
        )
        self.ppt_left_card.setStyleSheet(
            f"QFrame {{ background-color: {sem.surface}; border: 1px solid {sem.border}; border-radius: {r}px; }}"
        )
        self.ppt_left_h.setStyleSheet(
            f"color: {sem.text_primary}; font-size: 13px; font-weight: 700; background: transparent; border: none;"
        )
        invs = style.visual_dna.constraints.positive_invariants[:3]
        self.ppt_left_b.setText("\n".join(f"• {x}" for x in invs))
        self.ppt_left_b.setStyleSheet(
            f"color: {sem.text_secondary}; font-size: 11px; background: transparent; border: none;"
        )
        self.ppt_right_card.setStyleSheet(
            f"QFrame {{ background-color: {sem.surface_elevated}; border: 2px solid {sem.accent}; border-radius: {r}px; }}"
        )
        self.ppt_stat_label.setStyleSheet(
            f"color: {sem.accent_secondary}; font-size: 11px; font-weight: 700; background: transparent; border: none;"
        )
        self.ppt_stat_big.setText(f"{wcag.text_primary_on_bg}:1")
        self.ppt_stat_big.setStyleSheet(
            f"color: {sem.accent}; font-size: 26px; font-weight: 800; background: transparent; border: none;"
        )
        self.ppt_stat_note.setStyleSheet(
            f"color: {sem.text_primary}; font-size: 11px; background: transparent; border: none;"
        )
        self.ppt_footer.setText(f"{style.meta.id.upper()}  ·  v{style.meta.version}  ·  {dp.surface_style.border_radius}")
        self.ppt_footer.setStyleSheet(
            f"color: {sem.text_secondary}; font-size: 10px; background: transparent; border: none;"
        )

        # Update CSS code tab
        self.css_view.setPlainText(compile_tokens_css(style))

        # Rebuild Semantic Token Matrix
        while self.matrix_grid.count():
            item = self.matrix_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

        tokens = [
            ("bg", sem.bg),
            ("surface", sem.surface),
            ("elevated", sem.surface_elevated),
            ("text-pri", sem.text_primary),
            ("text-sec", sem.text_secondary),
            ("accent", sem.accent),
            ("accent-2", sem.accent_secondary),
            ("border", sem.border),
        ]
        for idx, (label, hx) in enumerate(tokens):
            chip = QFrame()
            chip.setStyleSheet("background-color: #13161E; border: 1px solid #262C39; border-radius: 6px;")
            hl = QHBoxLayout(chip)
            hl.setContentsMargins(7, 5, 7, 5)
            hl.setSpacing(7)
            dot = QLabel()
            dot.setFixedSize(20, 20)
            dot.setStyleSheet(f"background-color: {hx}; border: 1px solid #4A5366; border-radius: 4px;")
            info = QVBoxLayout()
            info.setContentsMargins(0, 0, 0, 0)
            info.setSpacing(1)
            lbl_name = QLabel(label)
            lbl_name.setStyleSheet("font-size: 10px; color: #7F899E; background: transparent; border: none;")
            lbl_hex = QLabel(hx)
            lbl_hex.setStyleSheet("font-size: 11px; font-weight: 700; color: #E2E7F2; background: transparent; border: none;")
            info.addWidget(lbl_name)
            info.addWidget(lbl_hex)
            hl.addWidget(dot)
            hl.addLayout(info, 1)
            self.matrix_grid.addWidget(chip, idx // 4, idx % 4)

    def _copy_css(self) -> None:
        if self._style is None:
            return
        cb = QApplication.clipboard()
        if cb:
            cb.setText(compile_tokens_css(self._style))

    def _copy_json(self) -> None:
        if self._style is None:
            return
        cb = QApplication.clipboard()
        if cb:
            cb.setText(dump_tokens_json(self._style))
