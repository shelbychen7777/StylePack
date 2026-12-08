"""Tab 1: Extract Studio — drag-and-drop 1..N images, instant local CV, BYOK or Zero-Key bridge."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from stylepack.core.pipeline import StylePackPipeline
from stylepack.cv.analyzer import analyze_images
from stylepack.gui.config import GuiModelConfig
from stylepack.gui.widgets.drop_zone import ImageDropZone
from stylepack.gui.widgets.palette_bar import PaletteBarWidget, TelemetryMetersWidget
from stylepack.gui.workers import run_in_background
from stylepack.providers.base import build_extraction_rubric, extract_json_object
from stylepack.schema.ir import (
    ALL_PILLARS,
    PILLAR_LABELS_ZH,
    PILLAR_PRESETS,
    CVTelemetry,
    PillarKey,
)


class PasteDraftDialog(QDialog):
    """Dialog allowing zero-API-key import/paste of SemanticDraft JSON produced by an external Agent."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("粘贴 / 导入 Agent 生成的 SemanticDraft JSON")
        self.setMinimumSize(620, 460)

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        lbl = QLabel("将 Antigravity / 任意多模态 Agent 返回的 SemanticDraft JSON 粘贴到下方，或选择本地 JSON 文件：")
        lbl.setObjectName("MutedLabel")
        lbl.setWordWrap(True)
        load_btn = QPushButton("加载 .json 文件...")
        load_btn.clicked.connect(self._load_file)
        top.addWidget(lbl, 1)
        top.addWidget(load_btn)
        lay.addLayout(top)

        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText('{\n  "name": "...",\n  "summary": "...",\n  "visual_dna": { ... },\n  "prompt_seeds": { ... }\n}')
        lay.addWidget(self.editor, 1)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.button(QDialogButtonBox.StandardButton.Ok).setText("校验并构建 Style Pack")
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _load_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择 Draft JSON", "", "JSON (*.json)")
        if path:
            self.editor.setPlainText(Path(path).read_text(encoding="utf-8"))

    def raw_text(self) -> str:
        return self.editor.toPlainText()


class ExtractTab(QWidget):
    """Drag 1..N images -> instant local OKLCH CV telemetry -> BYOK extract or Zero-Key Agent bridge."""

    style_created = Signal(str)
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
        self._current_cv: Optional[CVTelemetry] = None
        self._current_paths: list[str] = []
        self._active_workers: list[object] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setContentsMargins(2, 2, 6, 2)
        lay.setSpacing(12)
        scroll.setWidget(content)
        outer.addWidget(scroll)

        # Card 1: Multi-image Drop Zone
        card_in = QFrame()
        card_in.setObjectName("PanelCard")
        in_lay = QVBoxLayout(card_in)
        in_lay.setContentsMargins(14, 12, 14, 12)
        in_lay.setSpacing(8)
        h1 = QLabel("STEP 1 · 拖入 1~N 张参考图（自动运行本地 OKLCH 确定性测量，零 API 消耗）")
        h1.setObjectName("SectionHeader")
        in_lay.addWidget(h1)

        self.drop_zone = ImageDropZone()
        self.drop_zone.images_changed.connect(self._on_images_changed)
        in_lay.addWidget(self.drop_zone)

        self.palette_bar = PaletteBarWidget(interactive=False)
        self.palette_bar.swatch_clicked.connect(
            lambda hx: self.status_message.emit(f"已复制色号 {hx} 到剪贴板")
        )
        in_lay.addWidget(self.palette_bar)

        self.telemetry = TelemetryMetersWidget()
        in_lay.addWidget(self.telemetry)
        lay.addWidget(card_in)

        # Card 2: Pre-Extraction 8-Pillar Selector & Dual-Track Actions
        card_cfg = QFrame()
        card_cfg.setObjectName("PanelCard")
        cfg_lay = QVBoxLayout(card_cfg)
        cfg_lay.setContentsMargins(14, 12, 14, 12)
        cfg_lay.setSpacing(10)

        h2_row = QHBoxLayout()
        h2 = QLabel("STEP 2 · 提取前 8 维选择（取消「色彩影调」自动启用物理灰度喂图，彻底防色彩串味）")
        h2.setObjectName("SectionHeader")
        self.color_mode_badge = QLabel("全量 8 维模式")
        self.color_mode_badge.setObjectName("BadgePass")
        h2_row.addWidget(h2)
        h2_row.addStretch(1)
        h2_row.addWidget(self.color_mode_badge)
        cfg_lay.addLayout(h2_row)

        # Quick preset chips (auto-synced checked state)
        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        preset_lbl = QLabel("快捷预设:")
        preset_lbl.setObjectName("MutedLabel")
        preset_row.addWidget(preset_lbl)
        self._preset_buttons: dict[str, QPushButton] = {}
        preset_specs = [
            ("full", "全量 8 维"),
            ("line_only", "仅线条"),
            ("line_and_form", "线条+形体"),
            ("composition_only", "仅构图与留白"),
            ("color_and_light", "仅色彩光影"),
            ("texture_medium", "仅媒介肌理"),
        ]
        for pkey, plabel in preset_specs:
            pb = QPushButton(plabel)
            pb.setObjectName("PresetBtn")
            pb.setCheckable(True)
            pb.setChecked(pkey == "full")
            pb.clicked.connect(lambda _c=False, k=pkey: self._apply_preset(k))
            self._preset_buttons[pkey] = pb
            preset_row.addWidget(pb)
        preset_row.addStretch(1)
        cfg_lay.addLayout(preset_row)

        # 8 independent pillar toggle buttons
        pillar_row = QHBoxLayout()
        pillar_row.setSpacing(6)
        self.pillar_buttons: dict[PillarKey, QPushButton] = {}
        for pkey in ALL_PILLARS:
            btn = QPushButton(PILLAR_LABELS_ZH[pkey])
            btn.setObjectName("SegBtn")
            btn.setCheckable(True)
            btn.setChecked(True)
            btn.setToolTip(f"提取前独立勾选维度：{pkey}")
            btn.clicked.connect(lambda _c=False, k=pkey: self._on_pillar_toggled(k))
            self.pillar_buttons[pkey] = btn
            pillar_row.addWidget(btn)
        pillar_row.addStretch(1)
        cfg_lay.addLayout(pillar_row)

        form = QFormLayout()
        form.setSpacing(8)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("可选：例如「复古少年漫手绘彩页风」（留空自动命名）")
        self.id_input = QLineEdit()
        self.id_input.setPlaceholderText("可选 slug：如 shonen-artbook（留空自动生成）")
        id_row = QHBoxLayout()
        id_row.setSpacing(8)
        id_row.addWidget(self.name_input, 3)
        id_lbl = QLabel("风格 ID:")
        id_lbl.setObjectName("MutedLabel")
        id_row.addWidget(id_lbl)
        id_row.addWidget(self.id_input, 2)

        self.intent_input = QLineEdit()
        self.intent_input.setPlaceholderText("可选边界提示：例如「只提取配色、光影与纸纹，忽略人物和具体构图」")

        opt_row = QHBoxLayout()
        opt_row.setSpacing(8)
        self.scope_combo = QComboBox()
        self.scope_combo.addItems(["local", "global"])
        self.lang_combo = QComboBox()
        self.lang_combo.addItems(["zh-CN", "en-US"])
        self.keep_refs_cb = QCheckBox("本地保留缩放参考图到 refs/（默认导出与 Git 忽略）")
        l_save = QLabel("保存到:")
        l_save.setObjectName("MutedLabel")
        l_lang = QLabel("说明书语言:")
        l_lang.setObjectName("MutedLabel")
        opt_row.addWidget(l_save)
        opt_row.addWidget(self.scope_combo)
        opt_row.addSpacing(8)
        opt_row.addWidget(l_lang)
        opt_row.addWidget(self.lang_combo)
        opt_row.addSpacing(10)
        opt_row.addWidget(self.keep_refs_cb)
        opt_row.addStretch(1)

        form.addRow("风格名称:", id_row)
        form.addRow("提取提示:", self.intent_input)
        form.addRow("存储选项:", opt_row)
        cfg_lay.addLayout(form)

        # Action Row
        act_row = QHBoxLayout()
        self.byok_btn = QPushButton("BYOK 一键提取并保存")
        self.byok_btn.setObjectName("PrimaryBtn")
        self.byok_btn.setEnabled(False)
        self.byok_btn.clicked.connect(self._run_byok_extract)

        self.copy_bridge_btn = QPushButton("零 Key 协作：复制 CV+提取规范给 Agent")
        self.copy_bridge_btn.setObjectName("AccentOutlineBtn")
        self.copy_bridge_btn.setEnabled(False)
        self.copy_bridge_btn.clicked.connect(self._copy_collab_bundle)

        self.paste_draft_btn = QPushButton("粘贴 / 导入 Draft JSON 构建")
        self.paste_draft_btn.setEnabled(False)
        self.paste_draft_btn.clicked.connect(self._open_paste_draft)

        act_row.addWidget(self.byok_btn)
        act_row.addWidget(self.copy_bridge_btn)
        act_row.addWidget(self.paste_draft_btn)
        act_row.addStretch(1)
        cfg_lay.addLayout(act_row)

        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumHeight(110)
        self.log_box.setPlaceholderText("提取日志、CV 摘要与静态校验结果将显示在这里...")
        cfg_lay.addWidget(self.log_box)
        lay.addWidget(card_cfg)
        lay.addStretch(1)

    def selected_pillars(self) -> list[PillarKey]:
        return [p for p in ALL_PILLARS if self.pillar_buttons[p].isChecked()]

    def _apply_preset(self, preset_key: str) -> None:
        chosen = set(PILLAR_PRESETS.get(preset_key, ALL_PILLARS))
        for pkey, btn in self.pillar_buttons.items():
            btn.setChecked(pkey in chosen)
        self._sync_pillar_mode(rerun_cv=True)

    def _on_pillar_toggled(self, key: PillarKey) -> None:
        if not self.selected_pillars():
            self.pillar_buttons[key].setChecked(True)
            self.status_message.emit("提取前至少保留 1 个风格维度")
            return
        self._sync_pillar_mode(rerun_cv=(key == "color_value"))

    def _sync_pillar_mode(self, rerun_cv: bool = False) -> None:
        pillars = self.selected_pillars()
        pillar_set = set(pillars)
        for pkey, pb in self._preset_buttons.items():
            pb.setChecked(set(PILLAR_PRESETS.get(pkey, ())) == pillar_set)
        has_color = "color_value" in pillars
        if len(pillars) == len(ALL_PILLARS):
            self.color_mode_badge.setText("全量 8 维模式")
            self.color_mode_badge.setObjectName("BadgePass")
        elif not has_color:
            self.color_mode_badge.setText(f"专项 {len(pillars)}/8 维 · 灰度防串味已启用")
            self.color_mode_badge.setObjectName("BadgeWarn")
        else:
            self.color_mode_badge.setText(f"专项 {len(pillars)}/8 维（含色彩）")
            self.color_mode_badge.setObjectName("BadgePass")
        self.color_mode_badge.style().unpolish(self.color_mode_badge)
        self.color_mode_badge.style().polish(self.color_mode_badge)

        if rerun_cv and self._current_paths:
            self._on_images_changed(self._current_paths)

    def _append_log(self, msg: str) -> None:
        self.log_box.appendPlainText(msg)

    def _on_images_changed(self, paths: list[str]) -> None:
        self._current_paths = list(paths)
        self._current_cv = None
        if not paths:
            self.palette_bar.set_palette([])
            self.telemetry.set_telemetry(None)
            self._set_action_enabled(False)
            return

        include_color = "color_value" in self.selected_pillars()
        self._set_action_enabled(False)
        mode_hint = "含色彩 OKLCH" if include_color else "灰度防串味工艺"
        self.status_message.emit(f"正在本地测量 {len(paths)} 张参考图（{mode_hint}）...")
        self._append_log(f"[CV] 开始分析 {len(paths)} 张参考图（include_color={include_color}）...")

        def _job() -> CVTelemetry:
            return analyze_images(paths, include_color=include_color)

        def _done(cv: CVTelemetry) -> None:
            self._current_cv = cv
            self.palette_bar.set_palette(
                cv.palette,
                empty_text=(
                    "色彩影调未选中 · 已启用物理灰度防串味（原图色板已屏蔽，由你自主控色）"
                    if cv.color_masked
                    else "暂无色板数据"
                ),
            )
            self.telemetry.set_telemetry(cv)
            self._set_action_enabled(True)
            if cv.palette and not cv.color_masked:
                hexes = " ".join(s.hex for s in cv.palette[:5])
                self._append_log(
                    f"[CV] 完成：{cv.image_count} 张图 | {cv.tone_profile.key} | 主色 {hexes} | 锐度 {cv.texture_metrics.sharpness_score:.2f}"
                )
            else:
                cm = cv.craft_metrics
                self._append_log(
                    f"[CV] 完成（色彩已物理屏蔽）：{cv.image_count} 张图 | 暗色轮廓 {cm.dark_outline_ratio if cm else 0:.2f} | "
                    f"平涂 {cm.flat_region_ratio if cm else 0:.2f} | 边缘留白 {cm.margin_openness if cm else 0:.2f}"
                )
            self.status_message.emit("本地 CV 测量完成，可一键 BYOK 提取或复制协作规范给 Agent")

        def _err(err_msg: str) -> None:
            self._append_log(f"[ERROR] CV 分析失败：{err_msg}")
            self.status_message.emit("CV 分析失败")

        worker = run_in_background(_job, _done, _err)
        self._active_workers.append(worker)

    def _set_action_enabled(self, enabled: bool) -> None:
        self.byok_btn.setEnabled(enabled)
        self.copy_bridge_btn.setEnabled(enabled)
        self.paste_draft_btn.setEnabled(enabled)

    def _copy_collab_bundle(self) -> None:
        if self._current_cv is None:
            return
        pillars = self.selected_pillars()
        intent = self.intent_input.text().strip() or None
        lang = self.lang_combo.currentText()
        rubric = build_extraction_rubric(
            self._current_cv,
            intent_hints=intent,
            language=lang,
            selected_dimensions=pillars,
        )
        img_list = "\n".join(f"- {p}" for p in self._current_paths)
        bundle = (
            f"请查看以下参考图并严格依据下方 StylePack 提取规范输出 SemanticDraft JSON：\n"
            f"目标维度：{', '.join(pillars)}\n"
            f"参考图路径：\n{img_list}\n\n{rubric}"
        )
        cb = QApplication.clipboard()
        if cb:
            cb.setText(bundle)
        self._append_log(f"[协作桥接] 已复制参考图路径 + CV 遥测 + 局部/全量提取规范（{len(pillars)}/8 维）到剪贴板。")
        self.status_message.emit("已复制协作提取包，可直接发给 Antigravity / 任意多模态 Agent")

    def _open_paste_draft(self) -> None:
        if self._current_cv is None:
            QMessageBox.warning(self, "请先拖入图片", "请先拖入 1~N 张参考图完成本地 CV 测量。")
            return

        dlg = PasteDraftDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        raw_text = dlg.raw_text().strip()
        if not raw_text:
            return
        pillars = self.selected_pillars()
        try:
            draft_obj = extract_json_object(raw_text)
            style, pack_dir, val = self.pipeline.build_from_draft(
                draft=draft_obj,
                cv_telemetry=self._current_cv,
                style_id=self.id_input.text().strip() or None,
                name=self.name_input.text().strip() or None,
                mode="host_agent",
                intent_hints=self.intent_input.text().strip() or None,
                selected_dimensions=pillars,
                scope=self.scope_combo.currentText(),  # type: ignore[arg-type]
                keep_refs=self.keep_refs_cb.isChecked(),
                ref_image_paths=self._current_paths if self.keep_refs_cb.isChecked() else None,
            )
        except Exception as exc:
            self._append_log(f"[校验/构建失败] {exc}")
            QMessageBox.critical(self, "构建失败", str(exc))
            return

        self._append_log(
            f"[构建成功] {style.meta.id} ({style.meta.name}, {style.meta.pack_kind}) -> {pack_dir} | 告警 {len(val.warnings)}"
        )
        for w in val.warnings:
            self._append_log(f"  [WARN] {w}")
        self.status_message.emit(f"风格包 {style.meta.id} 构建并保存成功")
        self.style_created.emit(style.meta.id)

    def _run_byok_extract(self) -> None:
        if not self._current_paths or self._current_cv is None:
            return
        cfg = self.get_config()
        try:
            provider = cfg.build_vlm_provider()
        except Exception as exc:
            QMessageBox.information(self, "未配置 BYOK 模型", str(exc))
            return

        pillars = self.selected_pillars()
        self._set_action_enabled(False)
        gray_note = "（灰度防串味喂图）" if "color_value" not in pillars else ""
        self._append_log(
            f"[BYOK] 正在调用 {provider.provider_name}/{provider.model_name} 提取 {len(pillars)}/8 维{gray_note}..."
        )
        self.status_message.emit(f"正在调用 {provider.model_name} 提取 {len(pillars)}/8 维风格...")

        paths = list(self._current_paths)
        style_id = self.id_input.text().strip() or None
        name = self.name_input.text().strip() or None
        intent = self.intent_input.text().strip() or None
        lang = self.lang_combo.currentText()
        scope = self.scope_combo.currentText()
        keep_refs = self.keep_refs_cb.isChecked()

        def _job():
            return self.pipeline.extract_autonomous(
                image_paths=paths,
                provider=provider,
                style_id=style_id,
                name=name,
                intent_hints=intent,
                language=lang,
                selected_dimensions=pillars,
                scope=scope,  # type: ignore[arg-type]
                keep_refs=keep_refs,
            )

        def _done(result) -> None:
            style, pack_dir, val = result
            self._append_log(f"[BYOK 成功] {style.meta.id} ({style.meta.name}) -> {pack_dir}")
            for w in val.warnings:
                self._append_log(f"  [WARN] {w}")
            self.status_message.emit(f"BYOK 提取完成：{style.meta.id}")
            self.style_created.emit(style.meta.id)

        def _err(err_msg: str) -> None:
            self._append_log(f"[BYOK 失败] {err_msg}")
            QMessageBox.critical(self, "BYOK 提取失败", err_msg)
            self.status_message.emit("BYOK 提取失败")

        def _fin() -> None:
            self._set_action_enabled(bool(self._current_cv))

        worker = run_in_background(_job, _done, _err, _fin)
        self._active_workers.append(worker)
