"""Tab 3: Prompt Playground & Side-by-Side Round-Trip Verification Lab."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from stylepack.compilers.dimensions import DIMENSION_LABELS_ZH
from stylepack.core.pipeline import StylePackPipeline
from stylepack.core.verifier import (
    compute_cv_craft_deltas,
    compute_cv_palette_fidelity,
    select_neutral_subject,
)
from stylepack.gui.config import GuiModelConfig
from stylepack.gui.widgets.drop_zone import IMAGE_EXTS
from stylepack.gui.widgets.image_lightbox import ImageLightboxDialog, save_image_copy
from stylepack.gui.widgets.palette_bar import ProportionalStrip
from stylepack.gui.workers import run_in_background
from stylepack.registry.store import ScopeChoice
from stylepack.schema.ir import ALL_DIMENSIONS, DimensionKey, IntensityLevel, StyleIR, StyleIndexEntry


class ClickableImageLabel(QLabel):
    """Image preview label that emits clicked() when a valid image is loaded."""

    clicked = Signal()

    def __init__(self, text: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self._clickable = False

    def set_clickable(self, enabled: bool) -> None:
        self._clickable = enabled
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor
        )
        self.setToolTip(
            "点击查看大图（支持滚轮缩放、左键拖拽平移与高清下载）" if enabled else ""
        )
        if enabled:
            self.setStyleSheet(
                "QLabel { background-color: #0E1016; color: #7C8596; border: 1px solid #2A3142; "
                "border-radius: 8px; padding: 6px; }"
                "QLabel:hover { border: 1px solid #5C7CFA; background-color: #111520; }"
            )
        else:
            self.setStyleSheet(
                "QLabel { background-color: #0E1016; color: #6E788C; border: 1px dashed #2B3242; "
                "border-radius: 8px; padding: 8px; }"
            )

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._clickable and event.button() == Qt.MouseButton.LeftButton:
            if self.rect().contains(event.position().toPoint()):
                self.clicked.emit()
                event.accept()
                return
        super().mouseReleaseEvent(event)


class VisualCompareCanvas(QFrame):
    """Resizable aspect-preserving image viewer with click-to-zoom lightbox, download, and drag-and-drop."""

    image_dropped = Signal(str)
    image_saved = Signal(str)

    def __init__(
        self,
        title: str,
        placeholder: str,
        accept_drop: bool = False,
        allow_download: bool = False,
        suggested_name_fn: Optional[Callable[[Path], str]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("InnerCard")
        self.setAcceptDrops(accept_drop)
        self._title = title
        self._placeholder = placeholder
        self._allow_download = allow_download
        self._suggested_name_fn = suggested_name_fn
        self._pixmap: Optional[QPixmap] = None
        self._path: Optional[Path] = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setSpacing(6)
        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("SectionHeader")
        self.zoom_btn = QPushButton("放大查看")
        self.zoom_btn.setToolTip("打开独立大图查看器（支持鼠标滚轮缩放、拖拽看细节与下载）")
        self.zoom_btn.setEnabled(False)
        self.zoom_btn.clicked.connect(self.open_lightbox)

        self.download_btn: Optional[QPushButton] = None
        if allow_download:
            self.download_btn = QPushButton("下载保存")
            self.download_btn.setObjectName("AccentOutlineBtn")
            self.download_btn.setToolTip("将当前测试生成的高清图片保存到本地")
            self.download_btn.setEnabled(False)
            self.download_btn.clicked.connect(self.download_current_image)

        self.pick_btn = QPushButton("选择图片...")
        self.pick_btn.clicked.connect(self._browse)

        hdr.addWidget(self.title_lbl, 1)
        hdr.addWidget(self.zoom_btn)
        if self.download_btn is not None:
            hdr.addWidget(self.download_btn)
        hdr.addWidget(self.pick_btn)
        lay.addLayout(hdr)

        self.img_lbl = ClickableImageLabel(placeholder)
        self.img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img_lbl.setMinimumHeight(230)
        self.img_lbl.setWordWrap(True)
        self.img_lbl.set_clickable(False)
        self.img_lbl.clicked.connect(self.open_lightbox)
        lay.addWidget(self.img_lbl, 1)

        self.palette_strip = ProportionalStrip()
        self.palette_strip.setMaximumHeight(28)
        self.palette_strip.setMinimumHeight(24)
        lay.addWidget(self.palette_strip)

    def image_path(self) -> Optional[Path]:
        return self._path

    def _suggested_filename(self) -> str:
        if self._path is None:
            return "stylepack_image.png"
        if self._suggested_name_fn is not None:
            try:
                return self._suggested_name_fn(self._path)
            except Exception:
                pass
        return self._path.name

    def _sync_image_actions(self, has_image: bool) -> None:
        self.img_lbl.set_clickable(has_image)
        self.zoom_btn.setEnabled(has_image)
        if self.download_btn is not None:
            self.download_btn.setEnabled(has_image)

    def set_image(self, path: Optional[str | Path]) -> None:
        if path is None:
            self._path = None
            self._pixmap = None
            self.img_lbl.setPixmap(QPixmap())
            self.img_lbl.setText(self._placeholder)
            self._sync_image_actions(False)
            return
        p = Path(path)
        if not p.is_file():
            return
        pix = QPixmap(str(p))
        if pix.isNull():
            return
        self._path = p
        self._pixmap = pix
        self._sync_image_actions(True)
        self._update_scaled()

    def create_lightbox(self) -> Optional[ImageLightboxDialog]:
        """Instantiate the zoomable lightbox dialog for the currently loaded image."""
        if self._path is None or not self._path.is_file():
            return None
        dlg = ImageLightboxDialog(
            self._path,
            title=self._title.split("（", 1)[0].strip() or "图像细节查看",
            suggested_filename=self._suggested_filename(),
            parent=self,
        )
        dlg.image_saved.connect(self.image_saved.emit)
        return dlg

    def open_lightbox(self) -> None:
        dlg = self.create_lightbox()
        if dlg is not None:
            dlg.exec()

    def download_current_image(self, dest_path: Optional[str | Path] = None) -> Optional[Path]:
        """Download/save the currently displayed image; prompts QFileDialog when dest_path is omitted."""
        if self._path is None or not self._path.is_file():
            return None
        target: str
        if dest_path is not None:
            target = str(dest_path)
        else:
            default_dir = Path.home() / "Desktop"
            if not default_dir.is_dir():
                default_dir = Path.home()
            chosen, _ = QFileDialog.getSaveFileName(
                self,
                "下载保存测试生成图",
                str(default_dir / self._suggested_filename()),
                "PNG 图像 (*.png);;JPEG 图像 (*.jpg *.jpeg);;WebP 图像 (*.webp);;全部文件 (*.*)",
            )
            if not chosen:
                return None
            target = chosen
        try:
            saved = save_image_copy(self._path, target)
        except Exception as exc:
            QMessageBox.critical(self, "保存失败", f"保存图片时出错：{exc}")
            return None
        self.image_saved.emit(str(saved))
        if dest_path is None:
            QMessageBox.information(self, "保存成功", f"已将测试生成图保存到：\n{saved}")
        return saved

    def _update_scaled(self) -> None:
        if self._pixmap is None:
            return
        target_size = self.img_lbl.size()
        w = max(180, target_size.width() - 12)
        h = max(180, target_size.height() - 12)
        scaled = self._pixmap.scaled(
            w, h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        self.img_lbl.setPixmap(scaled)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._update_scaled()

    def _browse(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, "选择对比图像", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp)"
        )
        if chosen:
            self.set_image(chosen)
            self.image_dropped.emit(chosen)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in IMAGE_EXTS:
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in IMAGE_EXTS:
                chosen = url.toLocalFile()
                self.set_image(chosen)
                self.image_dropped.emit(chosen)
                event.acceptProposedAction()
                return


class VerifyTab(QWidget):
    """Interactive Prompt Playground + Side-by-Side Round-Trip Visual Diff & Scoring."""

    style_verified = Signal(str)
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
        self._style: Optional[StyleIR] = None
        self._pack_dir: Optional[Path] = None
        self._scope: ScopeChoice = "local"
        self._intensity: IntensityLevel = "balanced"
        self._active_workers: list[object] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        # Top Card: Interactive Prompt Playground
        pg_card = QFrame()
        pg_card.setObjectName("PanelCard")
        pg_lay = QVBoxLayout(pg_card)
        pg_lay.setContentsMargins(12, 10, 12, 10)
        pg_lay.setSpacing(8)

        hdr = QHBoxLayout()
        h_lbl = QLabel("动态 Prompt 试验台（实时切换方言 / 强度 / 中英文）")
        h_lbl.setObjectName("SectionHeader")
        self.neutral_btn = QPushButton("填入正交中性主体")
        self.neutral_btn.clicked.connect(self._fill_neutral_subject)
        self.copy_prompt_btn = QPushButton("一键复制 Prompt")
        self.copy_prompt_btn.setObjectName("PrimaryBtn")
        self.copy_prompt_btn.clicked.connect(self._copy_prompt)
        hdr.addWidget(h_lbl)
        hdr.addStretch(1)
        hdr.addWidget(self.neutral_btn)
        hdr.addWidget(self.copy_prompt_btn)
        pg_lay.addLayout(hdr)

        ctrl_row = QHBoxLayout()
        self.subject_edit = QLineEdit()
        self.subject_edit.setPlaceholderText("输入想测试的全新主体（如：a minimalist ceramic teapot on a plain table）")
        self.subject_edit.textChanged.connect(self._refresh_prompt)

        self.dialect_combo = QComboBox()
        self.dialect_combo.addItems(["natural", "midjourney", "sdxl", "design"])
        self.dialect_combo.currentTextChanged.connect(self._refresh_prompt)

        self.lang_combo = QComboBox()
        self.lang_combo.addItems(["en", "zh"])
        self.lang_combo.currentTextChanged.connect(self._refresh_prompt)

        self.ar_combo = QComboBox()
        self.ar_combo.addItems(["auto", "2:3", "16:9", "1:1", "4:3", "3:4", "9:16"])
        self.ar_combo.currentTextChanged.connect(self._refresh_prompt)

        self.int_group = QButtonGroup(self)
        self.int_group.setExclusive(True)
        for level, txt in [("subtle", "轻度"), ("balanced", "标准"), ("strong", "强风格")]:
            b = QPushButton(txt)
            b.setObjectName("SegBtn")
            b.setCheckable(True)
            if level == "balanced":
                b.setChecked(True)
            b.clicked.connect(lambda _c=False, lv=level: self._set_intensity(lv))  # type: ignore[arg-type]
            self.int_group.addButton(b)
            ctrl_row.addWidget(b)

        def _muted(text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setObjectName("MutedLabel")
            return lbl

        row_top = QHBoxLayout()
        row_top.setSpacing(6)
        row_top.addWidget(_muted("测试主体:"))
        row_top.addWidget(self.subject_edit, 1)
        row_top.addWidget(_muted("方言:"))
        row_top.addWidget(self.dialect_combo)
        row_top.addWidget(_muted("语言:"))
        row_top.addWidget(self.lang_combo)
        row_top.addWidget(_muted("比例:"))
        row_top.addWidget(self.ar_combo)
        pg_lay.addLayout(row_top)

        row_int = QHBoxLayout()
        row_int.setSpacing(6)
        row_int.addWidget(_muted("风格强度:"))
        row_int.addLayout(ctrl_row)
        row_int.addSpacing(12)
        row_int.addWidget(_muted("迁移模块:"))
        self.dim_buttons: dict[DimensionKey, QPushButton] = {}
        for dkey in ALL_DIMENSIONS:
            db = QPushButton(DIMENSION_LABELS_ZH[dkey])
            db.setObjectName("SegBtn")
            db.setCheckable(True)
            db.setChecked(True)
            db.setToolTip(f"开关模块 {dkey}（至少保留 1 项）")
            db.clicked.connect(lambda _c=False, k=dkey: self._on_dim_toggled(k))
            self.dim_buttons[dkey] = db
            row_int.addWidget(db)
        row_int.addStretch(1)
        pg_lay.addLayout(row_int)

        # Row 3: Complementary Overlay Pack + Custom Color/Direction Override
        row_compose = QHBoxLayout()
        row_compose.setSpacing(6)
        row_compose.addWidget(_muted("叠加专项包:"))
        self.overlay_combo = QComboBox()
        self.overlay_combo.setMinimumWidth(190)
        self.overlay_combo.addItem("无叠加", "")
        self.overlay_combo.currentIndexChanged.connect(lambda _i: self._refresh_prompt())
        row_compose.addWidget(self.overlay_combo)
        row_compose.addSpacing(10)
        row_compose.addWidget(_muted("自定义补充:"))
        self.custom_edit = QLineEdit()
        self.custom_edit.setPlaceholderText("自由掌控色彩/光影（如：莫兰迪低饱和青灰配色、柔和晨光 / cyberpunk neon cyan palette）")
        self.custom_edit.textChanged.connect(self._refresh_prompt)
        row_compose.addWidget(self.custom_edit, 1)
        pg_lay.addLayout(row_compose)

        self.prompt_out = QPlainTextEdit()
        self.prompt_out.setReadOnly(True)
        self.prompt_out.setMaximumHeight(94)
        pg_lay.addWidget(self.prompt_out)
        root.addWidget(pg_card)

        # Bottom Card: Side-by-Side Round-Trip Comparison & Scoring
        rt_card = QFrame()
        rt_card.setObjectName("PanelCard")
        rt_lay = QVBoxLayout(rt_card)
        rt_lay.setContentsMargins(12, 10, 12, 10)
        rt_lay.setSpacing(8)

        rt_hdr = QHBoxLayout()
        rt_title = QLabel("Round-Trip 并排视觉对比与闭环评测（左侧参考图/色板 vs 右侧测试生成图）")
        rt_title.setObjectName("SectionHeader")
        self.rt_badge = QLabel("未验证")
        self.rt_badge.setObjectName("BadgeWarn")

        self.auto_gen_btn = QPushButton("BYOK 自动生成并评测")
        self.auto_gen_btn.setObjectName("AccentOutlineBtn")
        self.auto_gen_btn.clicked.connect(self._run_byok_generate_and_verify)

        self.eval_btn = QPushButton("对右侧测试图跑客观 CV/VLM 评分")
        self.eval_btn.setObjectName("PrimaryBtn")
        self.eval_btn.clicked.connect(self._run_verify_on_current_test_image)

        rt_hdr.addWidget(rt_title)
        rt_hdr.addWidget(self.rt_badge)
        rt_hdr.addStretch(1)
        rt_hdr.addWidget(self.auto_gen_btn)
        rt_hdr.addWidget(self.eval_btn)
        rt_lay.addLayout(rt_hdr)

        compare_split = QSplitter(Qt.Orientation.Horizontal)
        self.ref_canvas = VisualCompareCanvas(
            "参考视图（色板卡 / 原图，点击放大）",
            "暂无参考视图",
            accept_drop=True,
            allow_download=False,
            suggested_name_fn=lambda p: f"{self._style.meta.id}_ref{p.suffix}" if self._style else p.name,
        )
        self.ref_canvas.image_saved.connect(
            lambda saved: self.status_message.emit(f"已保存参考视图到：{saved}")
        )
        self.test_canvas = VisualCompareCanvas(
            "Round-Trip 测试生成图（点击放大看细节）",
            "拖拽外部生图模型（Midjourney / Flux / Gemini 等）生成的测试图到此处\n或点击右上角「BYOK 自动生成并评测」",
            accept_drop=True,
            allow_download=True,
            suggested_name_fn=lambda p: f"{self._style.meta.id}_roundtrip_test{p.suffix}" if self._style else p.name,
        )
        self.test_canvas.image_dropped.connect(self._on_test_image_loaded)
        self.test_canvas.image_saved.connect(
            lambda saved: self.status_message.emit(f"已下载测试生成图到：{saved}")
        )
        compare_split.addWidget(self.ref_canvas)
        compare_split.addWidget(self.test_canvas)
        rt_lay.addWidget(compare_split, 1)

        # Score summary rows (2-row layout prevents clipping with craft deltas & adaptive partial dims)
        score_top = QHBoxLayout()
        score_top.setSpacing(10)
        self._score_bars: dict[str, tuple[QProgressBar, QLabel]] = {}

        def _make_meter(key: str, label: str, max_w: int = 68) -> QHBoxLayout:
            box = QHBoxLayout()
            box.setSpacing(5)
            l1 = QLabel(label)
            l1.setObjectName("MutedLabel")
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            bar.setFixedWidth(max_w)
            v = QLabel("--")
            v.setMinimumWidth(32)
            box.addWidget(l1)
            box.addWidget(bar)
            box.addWidget(v)
            self._score_bars[key] = (bar, v)
            return box

        score_top.addLayout(_make_meter("overall", "综合", max_w=92))
        self.delta_e_lbl = QLabel("ΔE_OK: --")
        self.delta_e_lbl.setStyleSheet("font-weight: 700; color: #A5B8FF; background: transparent;")
        score_top.addSpacing(12)
        score_top.addWidget(self.delta_e_lbl, 1)
        rt_lay.addLayout(score_top)

        score_sub = QHBoxLayout()
        score_sub.setSpacing(12)
        for key, label in [
            ("palette", "色彩"),
            ("lighting", "光影"),
            ("medium", "媒介"),
            ("form_line", "线条形体"),
            ("comp_detail", "构图细节"),
            ("isolation", "防泄露"),
        ]:
            score_sub.addLayout(_make_meter(key, label, max_w=58))
        score_sub.addStretch(1)
        rt_lay.addLayout(score_sub)

        self.notes_lbl = QLabel("")
        self.notes_lbl.setObjectName("MutedLabel")
        self.notes_lbl.setWordWrap(True)
        rt_lay.addWidget(self.notes_lbl)

        root.addWidget(rt_card, 1)

    def load_style(self, style: Optional[StyleIR], pack_dir: Optional[Path], scope: ScopeChoice) -> None:
        self._style = style
        self._pack_dir = pack_dir
        self._scope = scope
        if style is None or pack_dir is None:
            self.prompt_out.setPlainText("")
            self.ref_canvas.set_image(None)
            self.test_canvas.set_image(None)
            return

        if not self.subject_edit.text().strip():
            self._fill_neutral_subject()
        else:
            self._refresh_prompt()

        # Left canvas: prefer refs/ref_01.png if kept, else swatch.png
        has_color = (
            "color_value" in style.meta.extracted_dimensions
            and bool(style.cv_telemetry.palette)
            and not style.cv_telemetry.color_masked
        )
        self.ref_canvas.palette_strip.setVisible(has_color)
        self.test_canvas.palette_strip.setVisible(has_color)

        ref_candidate = pack_dir / "refs" / "ref_01.png"
        if ref_candidate.is_file():
            self.ref_canvas.set_image(ref_candidate)
        elif (pack_dir / "swatch.png").is_file():
            self.ref_canvas.set_image(pack_dir / "swatch.png")
        self.ref_canvas.palette_strip.set_palette_swatches(style.cv_telemetry.palette)

        # Right canvas: load previous round-trip verification image & report if present
        rt = style.meta.verification.roundtrip
        if rt is not None:
            if rt.test_image_path and (pack_dir / rt.test_image_path).is_file():
                test_file = pack_dir / rt.test_image_path
                self.test_canvas.set_image(test_file)
                self._refresh_test_cv_preview(test_file)
            else:
                self.test_canvas.set_image(None)
            self._display_report(rt.model_dump(mode="json"))
        else:
            self.test_canvas.set_image(None)
            self.test_canvas.palette_strip.set_palette_swatches([])
            self._reset_score_display()

    def _fill_neutral_subject(self) -> None:
        if self._style is None:
            return
        subj = select_neutral_subject(self._style.visual_dna.constraints.stripped_subjects)
        self.subject_edit.setText(subj)
        self._refresh_prompt()

    def _set_intensity(self, level: IntensityLevel) -> None:
        self._intensity = level
        self._refresh_prompt()

    def active_dimensions(self) -> list[DimensionKey]:
        return [k for k in ALL_DIMENSIONS if self.dim_buttons[k].isChecked()]

    def _on_dim_toggled(self, key: DimensionKey) -> None:
        if not self.active_dimensions():
            # Always keep at least one dimension enabled
            self.dim_buttons[key].setChecked(True)
            self.status_message.emit("至少保留 1 个风格迁移模块")
            return
        self._refresh_prompt()

    def set_available_overlays(self, entries: list[StyleIndexEntry]) -> None:
        """Refresh the complementary overlay Style Pack dropdown cleanly."""
        cur_id = self.overlay_combo.currentData() or ""
        self.overlay_combo.blockSignals(True)
        self.overlay_combo.clear()
        self.overlay_combo.addItem("无叠加", "")
        for e in entries:
            if self._style is not None and e.id == self._style.meta.id:
                continue
            badge = f"专项 {len(e.extracted_dimensions)}/8" if e.pack_kind == "partial" else "全量"
            self.overlay_combo.addItem(f"{e.name} ({e.id} · {badge})", e.id)
        idx = self.overlay_combo.findData(cur_id)
        if idx >= 0:
            self.overlay_combo.setCurrentIndex(idx)
        self.overlay_combo.blockSignals(False)

    def _refresh_prompt(self) -> None:
        if self._style is None:
            return
        subject = self.subject_edit.text().strip() or "{subject}"
        target = self.dialect_combo.currentText()
        lang = self.lang_combo.currentText()
        ar = self.ar_combo.currentText()
        ar_val = None if ar == "auto" else ar
        active_dims = self.active_dimensions()
        inc_arg = None if len(active_dims) == len(ALL_DIMENSIONS) else active_dims
        ov_id = self.overlay_combo.currentData()
        overlays = [ov_id] if ov_id else None
        custom_txt = self.custom_edit.text().strip() or None
        try:
            res = self.pipeline.apply(
                style_id=self._style.meta.id,
                subject=subject,
                target=target,  # type: ignore[arg-type]
                intensity=self._intensity,
                lang=lang,  # type: ignore[arg-type]
                aspect_ratio=ar_val,
                include_dimensions=inc_arg,
                overlay_style_ids=overlays,
                custom_direction=custom_txt,
                scope=self._scope,
            )
        except Exception as exc:
            self.prompt_out.setPlainText(f"Error: {exc}")
            return

        if target in ("natural", "midjourney"):
            self.prompt_out.setPlainText(res["prompt"])
        elif target == "sdxl":
            self.prompt_out.setPlainText(json.dumps(res["sdxl"], ensure_ascii=False, indent=2))
        else:
            self.prompt_out.setPlainText(res["design_brief"])

    def _copy_prompt(self) -> None:
        txt = self.prompt_out.toPlainText().strip()
        if not txt:
            return
        cb = QApplication.clipboard()
        if cb:
            cb.setText(txt)
        self.status_message.emit("已复制当前编译后的 Prompt 到剪贴板")

    def _on_test_image_loaded(self, path_str: str) -> None:
        self._refresh_test_cv_preview(Path(path_str))
        self.status_message.emit(f"已加载测试图：{Path(path_str).name}，点击「跑客观 CV/VLM 评分」可持久化报告")

    def _refresh_test_cv_preview(self, test_path: Path) -> None:
        if self._style is None:
            return
        try:
            has_color = (
                "color_value" in self._style.meta.extracted_dimensions
                and bool(self._style.cv_telemetry.palette)
                and not self._style.cv_telemetry.color_masked
            )
            if has_color:
                cv_score, de, test_cv = compute_cv_palette_fidelity(self._style.cv_telemetry, test_path)
                self.test_canvas.palette_strip.set_palette_swatches(test_cv.palette)
            else:
                from stylepack.cv.analyzer import analyze_images

                test_cv = analyze_images([test_path], include_color=False)
                self.test_canvas.palette_strip.set_palette_swatches([])
                cv_score, de = None, None
            cd = compute_cv_craft_deltas(self._style.cv_telemetry, test_cv)
            if de is not None and cd:
                self.delta_e_lbl.setText(
                    f"ΔE_OK: {de:.4f} | 平涂Δ {cd['flat_region_diff']:.2f} · 轮廓Δ {cd['dark_outline_diff']:.2f}"
                )
            elif cd:
                self.delta_e_lbl.setText(
                    f"无色彩包 | 平涂Δ {cd['flat_region_diff']:.2f} · 轮廓Δ {cd['dark_outline_diff']:.2f} · 留白Δ {cd['margin_openness_diff']:.2f}"
                )
            elif de is not None and cv_score is not None:
                self.delta_e_lbl.setText(f"ΔE_OK: {de:.4f} (CV色彩分 {cv_score:.2f})")
        except Exception:
            pass

    def _reset_score_display(self) -> None:
        self.rt_badge.setText("未验证")
        self.rt_badge.setObjectName("BadgeWarn")
        self.rt_badge.style().unpolish(self.rt_badge)
        self.rt_badge.style().polish(self.rt_badge)
        for bar, lbl in self._score_bars.values():
            bar.setValue(0)
            lbl.setText("--")
        self.delta_e_lbl.setText("ΔE_OK: --")
        self.notes_lbl.setText("")

    def _display_report(self, rep: dict) -> None:
        passed = bool(rep.get("passed", False))
        self.rt_badge.setText(f"PASS {rep.get('overall_score', 0):.2f}" if passed else f"FAIL {rep.get('overall_score', 0):.2f}")
        self.rt_badge.setObjectName("BadgePass" if passed else "BadgeError")
        self.rt_badge.style().unpolish(self.rt_badge)
        self.rt_badge.style().polish(self.rt_badge)

        mapping = {
            "overall": rep.get("overall_score", 0.0),
            "palette": rep.get("palette_fidelity"),
            "lighting": rep.get("lighting_atmosphere"),
            "medium": rep.get("medium_texture"),
            "form_line": rep.get("form_and_line_fidelity"),
            "comp_detail": rep.get("composition_detail_fidelity"),
            "isolation": rep.get("subject_isolation", 0.0),
        }
        for k, val in mapping.items():
            bar, lbl = self._score_bars[k]
            if val is None:
                bar.setValue(0)
                bar.setProperty("level", "mid")
                lbl.setText("--")
            else:
                fval = float(val)
                bar.setValue(int(round(fval * 100)))
                bar.setProperty("level", "high" if fval >= 0.80 else ("mid" if fval >= 0.65 else "low"))
                lbl.setText(f"{fval:.2f}")
            bar.style().unpolish(bar)
            bar.style().polish(bar)

        de = rep.get("delta_e_ok")
        cd = rep.get("craft_deltas")
        if de is not None and isinstance(cd, dict):
            self.delta_e_lbl.setText(
                f"ΔE_OK: {de:.4f} | 平涂Δ {cd.get('flat_region_diff', 0):.2f} · 轮廓Δ {cd.get('dark_outline_diff', 0):.2f}"
            )
        elif de is None and isinstance(cd, dict):
            self.delta_e_lbl.setText(
                f"无色彩自适应评分 | 平涂Δ {cd.get('flat_region_diff', 0):.2f} · 轮廓Δ {cd.get('dark_outline_diff', 0):.2f} · 留白Δ {cd.get('margin_openness_diff', 0):.2f}"
            )
        else:
            self.delta_e_lbl.setText(f"ΔE_OK: {de:.4f}" if de is not None else "ΔE_OK: --")
        notes = rep.get("notes", "")
        patches = rep.get("suggested_patches") or []
        if patches:
            notes = f"{notes}\n建议修正：{' ; '.join(patches)}"
        self.notes_lbl.setText(notes)

    def _run_verify_on_current_test_image(self) -> None:
        if self._style is None:
            return
        test_path = self.test_canvas.image_path()
        if test_path is None:
            QMessageBox.information(self, "请先提供测试图", "请先拖拽或选择一张测试生成图到右侧画布，或使用「BYOK 自动生成并评测」。")
            return

        cfg = self.get_config()
        vlm = cfg.build_vlm_provider() if cfg.is_vlm_ready() else None
        style_id = self._style.meta.id
        subject = self.subject_edit.text().strip() or None
        scope = self._scope
        self.eval_btn.setEnabled(False)
        self.status_message.emit("正在执行 Round-Trip 评分...")

        def _job():
            return self.pipeline.verify(
                style_id=style_id,
                test_image_path=test_path,
                neutral_subject=subject,
                vlm_provider=vlm,
                scope=scope,
            )

        def _done(res: dict) -> None:
            if res.get("status") == "completed":
                self._display_report(res["report"])
                self.status_message.emit(f"Round-Trip 报告已保存（模式：{res['mode']}）")
                self.style_verified.emit(style_id)

        def _err(msg: str) -> None:
            QMessageBox.critical(self, "评测失败", msg)
            self.status_message.emit("Round-Trip 评测失败")

        def _fin() -> None:
            self.eval_btn.setEnabled(True)

        worker = run_in_background(_job, _done, _err, _fin)
        self._active_workers.append(worker)

    def _run_byok_generate_and_verify(self) -> None:
        if self._style is None:
            return
        cfg = self.get_config()
        img_provider = cfg.build_image_provider()
        if img_provider is None:
            QMessageBox.information(
                self,
                "未配置生图模型",
                "请在右上角「模型设置」中配置 Round-Trip 生图协议（Gemini 或 OpenAI 兼容），\n"
                "或者直接复制上方 Prompt 用任意生图工具出图后拖入右侧画布。",
            )
            return
        vlm = cfg.build_vlm_provider() if cfg.is_vlm_ready() else None
        style_id = self._style.meta.id
        subject = self.subject_edit.text().strip() or None
        scope = self._scope
        self.auto_gen_btn.setEnabled(False)
        self.status_message.emit(f"正在调用 {img_provider.model_name} 生成中性测试图并执行闭环评分...")

        def _job():
            return self.pipeline.verify(
                style_id=style_id,
                neutral_subject=subject,
                vlm_provider=vlm,
                image_provider=img_provider,
                scope=scope,
            )

        def _done(res: dict) -> None:
            if res.get("status") == "completed":
                self._display_report(res["report"])
                self.status_message.emit(f"自动生图与闭环验证完成（得分 {res['report']['overall_score']:.2f}）")
                self.style_verified.emit(style_id)

        def _err(msg: str) -> None:
            QMessageBox.critical(self, "自动闭环验证失败", msg)
            self.status_message.emit("自动闭环验证失败")

        def _fin() -> None:
            self.auto_gen_btn.setEnabled(True)

        worker = run_in_background(_job, _done, _err, _fin)
        self._active_workers.append(worker)
