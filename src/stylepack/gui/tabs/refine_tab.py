"""Tab 2: Refine & Live Preview — interactive accent/polarity tuning, live leakage linter, UI/PPT preview."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from stylepack.compilers.design_tokens import build_design_projection
from stylepack.core.pipeline import StylePackPipeline
from stylepack.gui.config import GuiModelConfig
from stylepack.gui.widgets.live_preview import LivePreviewWidget
from stylepack.gui.widgets.palette_bar import PaletteBarWidget
from stylepack.gui.workers import run_in_background
from stylepack.registry.archive import export_style_pack
from stylepack.registry.store import ScopeChoice
from stylepack.schema.ir import StyleIR, ThemePolarity, slugify_style_id, utc_now
from stylepack.validation.validator import validate_style_ir


def _split_lines_or_commas(text: str) -> list[str]:
    items: list[str] = []
    for line in text.replace("，", ",").splitlines():
        for part in line.split(","):
            s = part.strip()
            if s:
                items.append(s)
    return items


class RefineTab(QWidget):
    """Visual human-in-the-loop style tuner with live WCAG UI/PPT preview and real-time leakage checks."""

    style_updated = Signal(str)
    status_message = Signal(str)

    def __init__(
        self,
        pipeline: StylePackPipeline,
        get_config: Callable[[], GuiModelConfig],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.pipeline = pipeline
        self.get_config = get_config
        self._orig_style: Optional[StyleIR] = None
        self._draft_style: Optional[StyleIR] = None
        self._pack_dir: Optional[Path] = None
        self._scope: ScopeChoice = "local"
        self._accent_override: Optional[str] = None
        self._loading = False
        self._active_workers: list[object] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Top action toolbar
        bar = QFrame()
        bar.setObjectName("PanelCard")
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(12, 8, 12, 8)
        bar_lay.setSpacing(8)

        self.title_lbl = QLabel("请从左侧选择一个 Style Pack")
        self.title_lbl.setMinimumWidth(0)
        self.title_lbl.setStyleSheet("font-size: 14px; font-weight: 700; color: #F2F5FA; background: transparent;")
        self.lint_badge = QLabel("未加载")
        self.lint_badge.setObjectName("BadgeWarn")

        self.save_btn = QPushButton("保存 v+1")
        self.save_btn.setObjectName("PrimaryBtn")
        self.save_btn.setToolTip("原地保存为新版本 (v+1) 并重编译所有目标产物")
        self.save_btn.clicked.connect(lambda: self._persist_changes(as_variant=None))

        self.fork_btn = QPushButton("派生变体")
        self.fork_btn.setObjectName("AccentOutlineBtn")
        self.fork_btn.setToolTip("保留原风格包，派生一个新 ID 变体并记录 parent_id 谱系")
        self.fork_btn.clicked.connect(self._fork_variant)

        self.nl_refine_btn = QPushButton("AI 微调...")
        self.nl_refine_btn.setToolTip("用自然语言指令让 BYOK 模型微调当前风格包")
        self.nl_refine_btn.clicked.connect(self._run_nl_refine)

        self.export_btn = QPushButton("导出 .zip")
        self.export_btn.clicked.connect(self._export_zip)

        self.open_dir_btn = QPushButton("打开目录")
        self.open_dir_btn.clicked.connect(self._open_folder)

        bar_lay.addWidget(self.title_lbl, 1)
        bar_lay.addWidget(self.lint_badge)
        bar_lay.addSpacing(4)
        bar_lay.addWidget(self.nl_refine_btn)
        bar_lay.addWidget(self.fork_btn)
        bar_lay.addWidget(self.save_btn)
        bar_lay.addWidget(self.export_btn)
        bar_lay.addWidget(self.open_dir_btn)
        root.addWidget(bar)

        # Validation feedback banner (visible when errors or warnings exist)
        self.lint_detail = QLabel("")
        self.lint_detail.setWordWrap(True)
        self.lint_detail.setVisible(False)
        root.addWidget(self.lint_detail)

        # Split Left (Controls) | Right (Live UI / PPT / WCAG Preview)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter, 1)

        # Left Editor Scroll
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setMinimumWidth(420)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left_inner = QWidget()
        left_lay = QVBoxLayout(left_inner)
        left_lay.setContentsMargins(2, 2, 8, 2)
        left_lay.setSpacing(10)
        left_scroll.setWidget(left_inner)
        splitter.addWidget(left_scroll)

        # Section A: Interactive Color & Polarity Tuning
        sec_color = QFrame()
        sec_color.setObjectName("PanelCard")
        sc_lay = QVBoxLayout(sec_color)
        sc_lay.setContentsMargins(12, 10, 12, 10)
        sc_lay.setSpacing(8)

        c_head = QHBoxLayout()
        c_title = QLabel("色彩主强调色与主题极性（点击色块即时重算 WCAG）")
        c_title.setObjectName("SectionHeader")
        self.reset_accent_btn = QPushButton("恢复默认强调色")
        self.reset_accent_btn.clicked.connect(self._reset_accent)
        c_head.addWidget(c_title)
        c_head.addStretch(1)
        c_head.addWidget(self.reset_accent_btn)
        sc_lay.addLayout(c_head)

        self.palette_bar = PaletteBarWidget(interactive=True)
        self.palette_bar.swatch_clicked.connect(self._on_accent_selected)
        sc_lay.addWidget(self.palette_bar)

        self.pol_container = QWidget()
        self.pol_container.setStyleSheet("background: transparent;")
        pol_row = QHBoxLayout(self.pol_container)
        pol_row.setContentsMargins(0, 0, 0, 0)
        pol_lbl = QLabel("设计主题极性:")
        pol_lbl.setObjectName("MutedLabel")
        self.pol_group = QButtonGroup(self)
        self.pol_group.setExclusive(True)
        self.pol_buttons: dict[ThemePolarity, QPushButton] = {}
        for pol, txt in [("light", "浅色 Light"), ("dark", "暗色 Dark"), ("high-contrast", "高对比 High-Contrast")]:
            btn = QPushButton(txt)
            btn.setObjectName("SegBtn")
            btn.setCheckable(True)
            self.pol_group.addButton(btn)
            self.pol_buttons[pol] = btn  # type: ignore[index]
            btn.clicked.connect(lambda _c=False, p=pol: self._on_polarity_clicked(p))  # type: ignore[arg-type]
            pol_row.addWidget(btn)
        pol_row.addStretch(1)
        sc_lay.addWidget(self.pol_container)
        left_lay.addWidget(sec_color)

        # Section B: Identity & Guardrails (Live Leakage Check)
        sec_meta = QFrame()
        sec_meta.setObjectName("PanelCard")
        sm_lay = QFormLayout(sec_meta)
        sm_lay.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        sm_lay.setContentsMargins(12, 10, 12, 10)
        sm_lay.setSpacing(8)

        self.name_edit = QLineEdit()
        self.summary_edit = QLineEdit()
        self.tags_edit = QLineEdit()
        self.stripped_edit = QPlainTextEdit()
        self.stripped_edit.setMaximumHeight(64)
        self.stripped_edit.setPlaceholderText("用逗号或换行分隔已剥离的源图主体（实时触发防泄露红绿灯检测）")
        self.invariants_edit = QPlainTextEdit()
        self.invariants_edit.setMaximumHeight(78)
        self.invariants_edit.setPlaceholderText("每行一条必须保留的核心风格不变量")
        self.avoid_edit = QPlainTextEdit()
        self.avoid_edit.setMaximumHeight(64)
        self.avoid_edit.setPlaceholderText("每行一条禁忌项 / 负向排除")

        sm_lay.addRow("风格名称:", self.name_edit)
        sm_lay.addRow("风格摘要:", self.summary_edit)
        sm_lay.addRow("检索标签:", self.tags_edit)
        sm_lay.addRow("已剥离主体:", self.stripped_edit)
        sm_lay.addRow("风格不变量:", self.invariants_edit)
        sm_lay.addRow("负向禁忌:", self.avoid_edit)
        left_lay.addWidget(sec_meta)

        # Section C: Prompt Seeds (EN)
        sec_seeds = QFrame()
        sec_seeds.setObjectName("PanelCard")
        ss_lay = QFormLayout(sec_seeds)
        ss_lay.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        ss_lay.setContentsMargins(12, 10, 12, 10)
        ss_lay.setSpacing(8)

        seed_hdr = QLabel("8 维生图提示词内核（英文主种子，修改时自动跑主体防泄露校验）")
        seed_hdr.setObjectName("SectionHeader")
        seed_hdr.setWordWrap(True)
        ss_lay.addRow(seed_hdr)

        self.shading_edit = QLineEdit()
        self.shading_edit.setPlaceholderText("着色范式，如 hard-edge cel two-tone / layered marker wash / photorealistic volumetric")
        self.core_en = QPlainTextEdit()
        self.core_en.setMaximumHeight(54)
        self.form_line_en = QPlainTextEdit()
        self.form_line_en.setMaximumHeight(54)
        self.form_line_en.setPlaceholderText("v1.1 线条边缘语法与形体比例抽象（如 tapered G-pen outlines, angular dynamic silhouettes）")
        self.light_en = QPlainTextEdit()
        self.light_en.setMaximumHeight(60)
        self.tex_en = QPlainTextEdit()
        self.tex_en.setMaximumHeight(54)
        self.detail_en = QPlainTextEdit()
        self.detail_en.setMaximumHeight(50)
        self.detail_en.setPlaceholderText("v1.1 细节经济与留白分布（如 intricate focal clusters against clean open paper）")
        self.comp_en = QPlainTextEdit()
        self.comp_en.setMaximumHeight(54)
        self.neg_en = QPlainTextEdit()
        self.neg_en.setMaximumHeight(48)

        ss_lay.addRow("Shading Paradigm:", self.shading_edit)
        ss_lay.addRow("Core Style:", self.core_en)
        ss_lay.addRow("Form && Line:", self.form_line_en)
        ss_lay.addRow("Lighting/Color:", self.light_en)
        ss_lay.addRow("Texture/Medium:", self.tex_en)
        ss_lay.addRow("Detail Economy:", self.detail_en)
        ss_lay.addRow("Composition:", self.comp_en)
        ss_lay.addRow("Negative:", self.neg_en)
        left_lay.addWidget(sec_seeds)
        left_lay.addStretch(1)

        # Connect live signals for immediate preview & leakage check
        for widget in (self.name_edit, self.summary_edit, self.tags_edit, self.shading_edit):
            widget.textChanged.connect(self._on_field_edited)
        for pte in (
            self.stripped_edit,
            self.invariants_edit,
            self.avoid_edit,
            self.core_en,
            self.form_line_en,
            self.light_en,
            self.tex_en,
            self.detail_en,
            self.comp_en,
            self.neg_en,
        ):
            pte.textChanged.connect(self._on_field_edited)

        # Right Live Preview Pane
        right_card = QFrame()
        right_card.setObjectName("PanelCard")
        right_card.setMinimumWidth(400)
        r_lay = QVBoxLayout(right_card)
        r_lay.setContentsMargins(12, 10, 12, 10)
        self.live_preview = LivePreviewWidget()
        r_lay.addWidget(self.live_preview)
        splitter.addWidget(right_card)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([540, 520])

        self._set_controls_enabled(False)

    def _set_controls_enabled(self, enabled: bool) -> None:
        for btn in (self.save_btn, self.fork_btn, self.nl_refine_btn, self.export_btn, self.open_dir_btn, self.reset_accent_btn):
            btn.setEnabled(enabled)

    def load_style(self, style: Optional[StyleIR], pack_dir: Optional[Path], scope: ScopeChoice) -> None:
        self._loading = True
        try:
            self._orig_style = style.model_copy(deep=True) if style else None
            self._draft_style = style.model_copy(deep=True) if style else None
            self._pack_dir = pack_dir
            self._scope = scope
            self._accent_override = None

            if style is None:
                self.title_lbl.setText("请从左侧选择一个 Style Pack")
                self.palette_bar.set_palette([])
                self.live_preview.set_style(None)
                self._set_controls_enabled(False)
                return

            self._set_controls_enabled(True)
            parent_str = f" ← {style.meta.parent_id}" if style.meta.parent_id else ""
            kind_tag = f" · 专项 {len(style.meta.extracted_dimensions)}/8" if style.meta.pack_kind == "partial" else ""
            self.title_lbl.setText(f"{style.meta.name}  ({style.meta.id} · v{style.meta.version}{kind_tag}{parent_str})")
            has_color = style.design_projection is not None and bool(style.cv_telemetry.palette)
            self.palette_bar.set_palette(
                style.cv_telemetry.palette,
                active_accent_hex=style.design_projection.semantic_colors.accent if style.design_projection else None,
                empty_text=(
                    "无色彩专项包 · 未提取色彩影调（复用时可自由指定配色或叠加色彩专项包）"
                    if not has_color
                    else "暂无色板数据"
                ),
            )
            self.reset_accent_btn.setEnabled(has_color)
            self.reset_accent_btn.setVisible(has_color)
            self.pol_container.setVisible(has_color)
            for p_btn in self.pol_buttons.values():
                p_btn.setEnabled(has_color)
            if style.design_projection is not None:
                pol = style.design_projection.theme_polarity
                if pol in self.pol_buttons:
                    self.pol_buttons[pol].setChecked(True)

            self.name_edit.setText(style.meta.name)
            self.name_edit.setCursorPosition(0)
            self.summary_edit.setText(style.meta.summary)
            self.summary_edit.setCursorPosition(0)
            self.tags_edit.setText(", ".join(style.meta.tags))
            self.tags_edit.setCursorPosition(0)
            self.stripped_edit.setPlainText(", ".join(style.visual_dna.constraints.stripped_subjects))
            self.invariants_edit.setPlainText("\n".join(style.visual_dna.constraints.positive_invariants))
            self.avoid_edit.setPlainText("\n".join(style.visual_dna.constraints.negative_avoid))

            self.shading_edit.setText(
                (style.visual_dna.medium_and_texture.shading_paradigm or "")
                if style.visual_dna.medium_and_texture
                else ""
            )
            self.shading_edit.setCursorPosition(0)
            self.core_en.setPlainText(style.prompt_seeds.core_style_en or "")
            fl_combined = " | ".join(
                x for x in (
                    style.prompt_seeds.line_edge_en,
                    style.prompt_seeds.form_stylization_en,
                    style.prompt_seeds.form_line_en,
                )
                if x
            )
            self.form_line_en.setPlainText(fl_combined)
            cl_combined = " | ".join(
                x for x in (
                    style.prompt_seeds.color_value_en,
                    style.prompt_seeds.lighting_optics_en,
                    style.prompt_seeds.lighting_color_en,
                )
                if x
            )
            self.light_en.setPlainText(cl_combined)
            self.tex_en.setPlainText(style.prompt_seeds.texture_medium_en or "")
            self.detail_en.setPlainText(style.prompt_seeds.detail_shading_en or "")
            self.comp_en.setPlainText(style.prompt_seeds.composition_en or "")
            self.neg_en.setPlainText(style.prompt_seeds.negative_en or "")

            self.live_preview.set_style(style)
            self._refresh_live_validation()
        finally:
            self._loading = False

    def _sync_fields_to_draft(self) -> Optional[StyleIR]:
        if self._draft_style is None:
            return None
        s = self._draft_style
        s.meta.name = self.name_edit.text().strip() or s.meta.name
        s.meta.summary = self.summary_edit.text().strip() or s.meta.summary
        s.meta.tags = list(dict.fromkeys(_split_lines_or_commas(self.tags_edit.text())))
        s.visual_dna.constraints.stripped_subjects = _split_lines_or_commas(self.stripped_edit.toPlainText())
        invs = [ln.strip() for ln in self.invariants_edit.toPlainText().splitlines() if ln.strip()]
        if invs:
            s.visual_dna.constraints.positive_invariants = invs
        s.visual_dna.constraints.negative_avoid = [
            ln.strip() for ln in self.avoid_edit.toPlainText().splitlines() if ln.strip()
        ]
        if s.visual_dna.medium_and_texture is not None:
            s.visual_dna.medium_and_texture.shading_paradigm = self.shading_edit.text().strip() or None

        ext = set(s.meta.extracted_dimensions)
        core_txt = self.core_en.toPlainText().strip() or None
        fl_txt = self.form_line_en.toPlainText().strip() or None
        cl_txt = self.light_en.toPlainText().strip() or None
        if "medium_shading" in ext:
            s.prompt_seeds.core_style_en = core_txt
        if "line_edge" in ext and "form_stylization" not in ext:
            s.prompt_seeds.line_edge_en = fl_txt
            s.prompt_seeds.form_line_en = None
        elif "form_stylization" in ext and "line_edge" not in ext:
            s.prompt_seeds.form_stylization_en = fl_txt
            s.prompt_seeds.form_line_en = None
        elif fl_txt is not None:
            s.prompt_seeds.form_line_en = fl_txt
            s.prompt_seeds.line_edge_en = None
            s.prompt_seeds.form_stylization_en = None

        if "color_value" in ext and "lighting_optics" not in ext:
            s.prompt_seeds.color_value_en = cl_txt
            s.prompt_seeds.lighting_color_en = None
        elif "lighting_optics" in ext and "color_value" not in ext:
            s.prompt_seeds.lighting_optics_en = cl_txt
            s.prompt_seeds.lighting_color_en = None
        elif cl_txt is not None:
            s.prompt_seeds.lighting_color_en = cl_txt
            s.prompt_seeds.color_value_en = None
            s.prompt_seeds.lighting_optics_en = None

        s.prompt_seeds.texture_medium_en = self.tex_en.toPlainText().strip() or None
        s.prompt_seeds.detail_shading_en = self.detail_en.toPlainText().strip() or None
        s.prompt_seeds.composition_en = self.comp_en.toPlainText().strip() or None
        s.prompt_seeds.negative_en = self.neg_en.toPlainText().strip()
        return s

    def _recompute_design_preview(self) -> None:
        if self._draft_style is None:
            return
        if self._draft_style.design_projection is None or not self._draft_style.cv_telemetry.palette:
            self.live_preview.set_style(self._draft_style)
            self._refresh_live_validation()
            return
        pol = self._draft_style.design_projection.theme_polarity
        self._draft_style.design_projection = build_design_projection(
            cv=self._draft_style.cv_telemetry,
            visual_dna=self._draft_style.visual_dna,
            polarity_override=pol,
            accent_hex_override=self._accent_override,
        )
        self.live_preview.set_style(self._draft_style)
        self._refresh_live_validation()

    def _on_accent_selected(self, hex_code: str) -> None:
        if self._loading or self._draft_style is None:
            return
        self._accent_override = hex_code
        self._recompute_design_preview()
        self.status_message.emit(
            f"已将主强调色设为 {hex_code} 并重新完成 OKLCH WCAG 校准（未保存，点击「保存新版本」落盘）"
        )

    def _reset_accent(self) -> None:
        if self._draft_style is None:
            return
        self._accent_override = None
        self._recompute_design_preview()
        self.palette_bar.set_palette(
            self._draft_style.cv_telemetry.palette,
            active_accent_hex=self._draft_style.design_projection.semantic_colors.accent,
        )
        self.status_message.emit("已恢复算法自动挑选的默认主强调色")

    def _on_polarity_clicked(self, polarity: ThemePolarity) -> None:
        if self._loading or self._draft_style is None or self._draft_style.design_projection is None:
            return
        self._draft_style.design_projection.theme_polarity = polarity
        self._recompute_design_preview()
        self.status_message.emit(f"已实时预览 {polarity.upper()} 主题极性与 WCAG 对比度")

    def _on_field_edited(self) -> None:
        if self._loading or self._draft_style is None:
            return
        self._sync_fields_to_draft()
        self.live_preview.set_style(self._draft_style)
        self._refresh_live_validation()

    def _refresh_live_validation(self) -> None:
        if self._draft_style is None:
            return
        val = validate_style_ir(self._draft_style, strict_leakage=True)
        if not val.passed:
            self.lint_badge.setText(f"防泄露拦截 ({len(val.errors)})")
            self.lint_badge.setObjectName("BadgeError")
            self.lint_detail.setText("静态校验未通过：" + " | ".join(val.errors))
            self.lint_detail.setStyleSheet(
                "background-color: #36181D; color: #FF9EA9; border: 1px solid #75303A; "
                "border-radius: 6px; padding: 6px 10px; font-size: 12px;"
            )
            self.lint_detail.setVisible(True)
        elif val.warnings:
            self.lint_badge.setText(f"通过 · 提示 ({len(val.warnings)})")
            self.lint_badge.setObjectName("BadgeWarn")
            self.lint_detail.setText("静态校验提醒：" + " | ".join(val.warnings))
            self.lint_detail.setStyleSheet(
                "background-color: #332A14; color: #F4CC70; border: 1px solid #6E5620; "
                "border-radius: 6px; padding: 6px 10px; font-size: 12px;"
            )
            self.lint_detail.setVisible(True)
        else:
            self.lint_badge.setText("校验全通过 OK")
            self.lint_badge.setObjectName("BadgePass")
            self.lint_detail.setVisible(False)
        self.lint_badge.style().unpolish(self.lint_badge)
        self.lint_badge.style().polish(self.lint_badge)

    def _persist_changes(self, as_variant: Optional[str]) -> None:
        if self._draft_style is None or self._orig_style is None:
            return
        updated = self._sync_fields_to_draft()
        if updated is None:
            return
        val = validate_style_ir(updated, strict_leakage=True)
        if not val.passed:
            QMessageBox.critical(
                self,
                "静态防泄露校验未通过",
                "检测到主体泄露或结构错误，请先修改后再保存：\n\n" + "\n".join(val.errors),
            )
            return

        now = utc_now()
        to_save = updated.model_copy(deep=True)
        if as_variant:
            to_save.meta.parent_id = self._orig_style.meta.id
            to_save.meta.id = slugify_style_id(as_variant)
            to_save.meta.version = 1
            to_save.meta.created_at = now
        else:
            to_save.meta.version = self._orig_style.meta.version + 1
        to_save.meta.updated_at = now
        to_save.meta.verification.static_passed = val.passed
        to_save.meta.verification.static_errors = list(val.errors)
        to_save.meta.verification.static_warnings = list(val.warnings)

        pack_dir = self.pipeline.registry.save_pack(to_save, scope=self._scope)
        self.status_message.emit(f"已保存 {to_save.meta.id} (v{to_save.meta.version}) -> {pack_dir}")
        self.style_updated.emit(to_save.meta.id)

    def _fork_variant(self) -> None:
        if self._orig_style is None:
            return
        pol_suffix = (
            self._draft_style.design_projection.theme_polarity
            if (self._draft_style and self._draft_style.design_projection)
            else "v2"
        )
        suggested = f"{self._orig_style.meta.id}-{pol_suffix}"
        new_id, ok = QInputDialog.getText(
            self,
            "派生风格变体（Fork）",
            "输入新变体的英文 ID（将自动记录 parent_id 谱系）：",
            text=suggested,
        )
        if ok and new_id.strip():
            self._persist_changes(as_variant=new_id.strip())

    def _run_nl_refine(self) -> None:
        if self._orig_style is None:
            return
        cfg = self.get_config()
        try:
            provider = cfg.build_vlm_provider()
        except Exception as exc:
            QMessageBox.information(self, "未配置 BYOK 模型", str(exc))
            return

        instr, ok = QInputDialog.getText(
            self,
            "BYOK 自然语言微调",
            "输入微调指令（例如：把整体改冷色调、去掉胶片颗粒、保留G笔墨线）：",
        )
        if not ok or not instr.strip():
            return

        style_id = self._orig_style.meta.id
        scope = self._scope
        self.nl_refine_btn.setEnabled(False)
        self.status_message.emit(f"正在调用 {provider.model_name} 执行自然语言微调...")

        def _job():
            return self.pipeline.refine(
                style_id=style_id,
                instruction=instr.strip(),
                provider=provider,
                scope=scope,
            )

        def _done(res) -> None:
            updated, _, _ = res
            self.status_message.emit(f"自然语言微调完成：{updated.meta.id} v{updated.meta.version}")
            self.style_updated.emit(updated.meta.id)

        def _err(msg: str) -> None:
            QMessageBox.critical(self, "微调失败", msg)
            self.status_message.emit("自然语言微调失败")

        def _fin() -> None:
            self.nl_refine_btn.setEnabled(True)

        worker = run_in_background(_job, _done, _err, _fin)
        self._active_workers.append(worker)

    def _export_zip(self) -> None:
        if self._orig_style is None or self._pack_dir is None:
            return
        default_name = f"{self._orig_style.meta.id}.stylepack.zip"
        out, _ = QFileDialog.getSaveFileName(self, "导出便携风格包（默认剥离 refs 原图）", default_name, "StylePack (*.stylepack.zip *.zip)")
        if not out:
            return
        try:
            exported = export_style_pack(self._pack_dir, out, include_refs=False)
        except Exception as exc:
            QMessageBox.critical(self, "导出失败", str(exc))
            return
        self.status_message.emit(f"已导出风格包到 {exported}")

    def _open_folder(self) -> None:
        if self._pack_dir is None or not self._pack_dir.exists():
            return
        if sys.platform == "win32":
            os.startfile(str(self._pack_dir))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(self._pack_dir)])
        else:
            subprocess.Popen(["xdg-open", str(self._pack_dir)])
