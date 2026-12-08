"""Main PySide6 Studio window with live file-watching sidebar and 3-in-1 workbench."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QFileSystemWatcher, QPoint, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QShortcut,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from stylepack import __version__
from stylepack.core.pipeline import StylePackPipeline
from stylepack.gui.config import (
    GuiModelConfig,
    ModelSettingsDialog,
    load_gui_config,
    save_gui_config,
)
from stylepack.gui.tabs.extract_tab import ExtractTab
from stylepack.gui.tabs.refine_tab import RefineTab
from stylepack.gui.tabs.verify_tab import VerifyTab
from stylepack.registry.archive import import_style_pack
from stylepack.registry.store import ScopeChoice, SearchScope, StyleRegistry
from stylepack.schema.ir import StyleIndexEntry


class BrandMarkWidget(QWidget):
    """Minimal geometric 3-swatch studio emblem painted in crisp vector primitives."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(22, 22)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        grad = QLinearGradient(0, 0, 22, 22)
        grad.setColorAt(0.0, QColor("#6C8CFF"))
        grad.setColorAt(1.0, QColor("#4363E6"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRoundedRect(QRectF(1, 1, 20, 20), 6, 6)

        # Inner layered style cards glyph
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawRoundedRect(QRectF(5, 5, 7, 12), 2, 2)
        painter.setBrush(QColor(255, 255, 255, 165))
        painter.drawRoundedRect(QRectF(13.5, 5, 3.5, 5.5), 1.4, 1.4)
        painter.setBrush(QColor("#F4C45A"))
        painter.drawRoundedRect(QRectF(13.5, 11.5, 3.5, 5.5), 1.4, 1.4)


class MiniPaletteStrip(QWidget):
    """Compact 5-swatch rounded horizontal strip shown inside each sidebar Style Pack card."""

    def __init__(self, hexes: list[str], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._hexes = hexes[:5]
        self.setFixedHeight(7)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, float(self.width()), float(self.height())), 3.5, 3.5)
        painter.setClipPath(clip)
        if not self._hexes:
            painter.fillRect(0, 0, self.width(), self.height(), QColor("#212633"))
            painter.fillRect(0, 0, max(20, int(self.width() * 0.28)), self.height(), QColor("#4E5F85"))
            return
        w = self.width() / len(self._hexes)
        for i, hx in enumerate(self._hexes):
            painter.fillRect(int(round(i * w)), 0, int(round(w)) + 1, self.height(), QColor(hx))


class StyleCardWidget(QWidget):
    """Custom list item widget displaying style name, ID, scope/version/score badges, and palette bar."""

    def __init__(self, entry: StyleIndexEntry, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 7, 8, 7)
        lay.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(6)
        name_font = QFont()
        name_font.setPixelSize(13)
        name_font.setWeight(QFont.Weight.Bold)
        elided_name = QFontMetrics(name_font).elidedText(
            entry.name,
            Qt.TextElideMode.ElideRight,
            138 if entry.pack_kind == "partial" else 160,
        )
        name = QLabel(elided_name)
        name.setToolTip(entry.name)
        name.setMinimumWidth(0)
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        name.setStyleSheet("font-weight: 700; font-size: 13px; color: #F2F5FA; background: transparent;")
        scope_tag = QLabel(
            f"专项 {len(entry.extracted_dimensions)}/8 · v{entry.version}"
            if entry.pack_kind == "partial"
            else f"{entry.scope} · v{entry.version}"
        )
        scope_tag.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        scope_tag.setStyleSheet(
            "font-size: 10px; font-weight: 600; color: #F4C45A; background-color: #302612; "
            "border: 1px solid #57441B; border-radius: 5px; padding: 1px 6px;"
            if entry.pack_kind == "partial"
            else "font-size: 10px; font-weight: 600; color: #96A1B5; background-color: #202531; "
            "border: 1px solid #2E3545; border-radius: 5px; padding: 1px 6px;"
        )
        top.addWidget(name, 1)
        top.addWidget(scope_tag)
        lay.addLayout(top)

        sub_row = QHBoxLayout()
        sub_row.setSpacing(4)
        pol_txt = entry.theme_polarity or "color-free"
        sub_full = f"{entry.id} · {pol_txt}"
        sub_font = QFont()
        sub_font.setPixelSize(11)
        elided_sub = QFontMetrics(sub_font).elidedText(
            sub_full, Qt.TextElideMode.ElideRight, 170 if entry.verified_score is not None else 220
        )
        sub = QLabel(elided_sub)
        sub.setToolTip(sub_full)
        sub.setMinimumWidth(0)
        sub.setMinimumHeight(16)
        sub.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        sub.setStyleSheet("font-size: 11px; color: #7F8A9E; background: transparent;")
        sub_row.addWidget(sub, 1)
        if entry.verified_score is not None:
            rt_lbl = QLabel(f"RT {entry.verified_score:.2f}")
            rt_lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            rt_color = "#6CE2A3" if entry.verified_score >= 0.80 else "#A5B8FF"
            rt_bg = "#132C20" if entry.verified_score >= 0.80 else "#1B2438"
            rt_lbl.setStyleSheet(
                f"font-size: 10px; font-weight: 700; color: {rt_color}; background-color: {rt_bg}; "
                "border-radius: 4px; padding: 1px 5px;"
            )
            sub_row.addWidget(rt_lbl)
        lay.addLayout(sub_row)

        lay.addWidget(MiniPaletteStrip(entry.palette_hexes))


class StylePackStudioWindow(QMainWindow):
    """Native PySide6 desktop Studio for extracting, refining, previewing, and verifying Style Packs."""

    def __init__(
        self,
        global_root: Optional[str | Path] = None,
        project_dir: Optional[str | Path] = None,
        config_path: Optional[Path] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"StylePack Studio v{__version__}")
        self.resize(1380, 880)

        self.registry = StyleRegistry(global_root=global_root, project_dir=project_dir)
        self.pipeline = StylePackPipeline(registry=self.registry)
        self._config_path = config_path
        self._model_cfg: GuiModelConfig = load_gui_config(config_path)
        self._selected_id: Optional[str] = None
        self._selected_scope: ScopeChoice = "local"

        central = QWidget()
        self.setCentralWidget(central)
        main_lay = QVBoxLayout(central)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # Top Studio Header Bar
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_lay = QHBoxLayout(top_bar)
        top_lay.setContentsMargins(16, 10, 16, 10)
        top_lay.setSpacing(10)

        brand_mark = BrandMarkWidget()
        brand = QLabel("StylePack Studio")
        brand.setObjectName("BrandTitle")
        brand_ver = QLabel(f"v{__version__}")
        brand_ver.setObjectName("BrandVer")
        ws_lbl = QLabel(f"项目库 · {self.registry.local_root}")
        ws_lbl.setObjectName("BrandSub")
        ws_lbl.setToolTip(str(self.registry.local_root))
        ws_lbl.setMinimumWidth(0)
        ws_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self.byok_status_badge = QLabel()
        self.settings_btn = QPushButton("模型配置 (BYOK)")
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.clicked.connect(self._open_model_settings)
        self.import_btn = QPushButton("导入风格包...")
        self.import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_btn.clicked.connect(self._import_pack)
        self.refresh_btn = QPushButton("刷新库")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(lambda: self.refresh_library(keep_selection=True))

        top_lay.addWidget(brand_mark)
        top_lay.addWidget(brand)
        top_lay.addWidget(brand_ver)
        top_lay.addSpacing(8)
        top_lay.addWidget(ws_lbl, 1)
        top_lay.addWidget(self.byok_status_badge)
        top_lay.addWidget(self.settings_btn)
        top_lay.addWidget(self.import_btn)
        top_lay.addWidget(self.refresh_btn)
        main_lay.addWidget(top_bar)

        # Main Horizontal Splitter: Left Sidebar | Right 3-Tab Studio
        splitter = QSplitter(Qt.Orientation.Horizontal)
        main_lay.addWidget(splitter, 1)

        # Left Library Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setMinimumWidth(308)
        sidebar.setMaximumWidth(400)
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(10, 10, 10, 10)
        sb_lay.setSpacing(8)

        sb_hdr = QHBoxLayout()
        sb_title = QLabel("风格资产库（本地 + 全局）")
        sb_title.setObjectName("SectionHeader")
        self.count_lbl = QLabel("0")
        self.count_lbl.setObjectName("MutedLabel")
        sb_hdr.addWidget(sb_title)
        sb_hdr.addStretch(1)
        sb_hdr.addWidget(self.count_lbl)
        sb_lay.addLayout(sb_hdr)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索名称、标签、媒介或色号...")
        self.search_input.textChanged.connect(lambda _t: self.refresh_library(keep_selection=True))
        sb_lay.addWidget(self.search_input)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self.scope_filter = QComboBox()
        self.scope_filter.addItem("全部范围", "all")
        self.scope_filter.addItem("本地项目库", "local")
        self.scope_filter.addItem("全局用户库", "global")
        self.scope_filter.currentIndexChanged.connect(lambda _i: self.refresh_library(keep_selection=True))
        self.polarity_filter = QComboBox()
        self.polarity_filter.addItem("全部极性", None)
        self.polarity_filter.addItem("浅色 Light", "light")
        self.polarity_filter.addItem("暗色 Dark", "dark")
        self.polarity_filter.addItem("高对比 High", "high-contrast")
        self.polarity_filter.currentIndexChanged.connect(lambda _i: self.refresh_library(keep_selection=True))
        filter_row.addWidget(self.scope_filter, 1)
        filter_row.addWidget(self.polarity_filter, 1)
        sb_lay.addLayout(filter_row)

        self.style_list = QListWidget()
        self.style_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.style_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.style_list.customContextMenuRequested.connect(self._open_style_context_menu)
        self.style_list.currentItemChanged.connect(self._on_style_selected)
        self._del_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.style_list)
        self._del_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        self._del_shortcut.activated.connect(self.delete_selected_style)
        sb_lay.addWidget(self.style_list, 1)

        sb_actions = QHBoxLayout()
        sb_actions.setSpacing(6)
        new_btn = QPushButton("+ 提取新风格")
        new_btn.setObjectName("PrimaryBtn")
        new_btn.clicked.connect(lambda: self.tabs.setCurrentIndex(0))
        self.delete_btn = QPushButton("删除选中")
        self.delete_btn.setObjectName("DangerBtn")
        self.delete_btn.setToolTip("删除当前选中的风格包（快捷键 Delete；右键列表还可清空整个风格库）")
        self.delete_btn.setEnabled(False)
        self.delete_btn.clicked.connect(self.delete_selected_style)
        sb_actions.addWidget(new_btn, 3)
        sb_actions.addWidget(self.delete_btn, 2)
        sb_lay.addLayout(sb_actions)

        splitter.addWidget(sidebar)

        # Right 3-in-1 Workbench Tabs
        self.tabs = QTabWidget()
        self.tabs.setObjectName("MainTabs")
        self.extract_tab = ExtractTab(self.pipeline, self.get_model_config)
        self.refine_tab = RefineTab(self.pipeline, self.get_model_config)
        self.verify_tab = VerifyTab(self.pipeline, self.get_model_config)

        self.extract_tab.style_created.connect(self._on_style_created)
        self.extract_tab.status_message.connect(self._show_status)
        self.refine_tab.style_updated.connect(self._on_style_updated)
        self.refine_tab.status_message.connect(self._show_status)
        self.verify_tab.style_verified.connect(self._on_style_updated)
        self.verify_tab.status_message.connect(self._show_status)

        self.tabs.addTab(self.extract_tab, "① 提取台")
        self.tabs.addTab(self.refine_tab, "② 调优与实时预览")
        self.tabs.addTab(self.verify_tab, "③ 测试与验证台")
        splitter.addWidget(self.tabs)
        splitter.setSizes([305, 1075])

        # Status Bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        # FileSystemWatcher for automatic hot-reload when Antigravity / CLI writes a new Style Pack
        self._watcher = QFileSystemWatcher(self)
        self._reload_timer = QTimer(self)
        self._reload_timer.setSingleShot(True)
        self._reload_timer.setInterval(450)
        self._reload_timer.timeout.connect(lambda: self.refresh_library(keep_selection=True))
        self._watcher.directoryChanged.connect(lambda _p: self._reload_timer.start())
        self._setup_watchers()

        self._update_byok_badge()
        self.refresh_library(keep_selection=False)

        # If library already has styles, open Refine & Live Preview on the first style for instant gratification
        if self.style_list.count() > 0:
            self.style_list.setCurrentRow(0)
            self.tabs.setCurrentIndex(1)

    def _setup_watchers(self) -> None:
        for root in (self.registry.local_root, self.registry.global_root):
            if root.is_dir():
                self._watcher.addPath(str(root))

    def get_model_config(self) -> GuiModelConfig:
        return self._model_cfg

    def _update_byok_badge(self) -> None:
        if self._model_cfg.is_vlm_ready():
            self.byok_status_badge.setText(f"BYOK: {self._model_cfg.vlm_provider}/{self._model_cfg.vlm_model}")
            self.byok_status_badge.setObjectName("BadgePass")
        else:
            self.byok_status_badge.setText("零 Key 协作模式")
            self.byok_status_badge.setObjectName("BadgeWarn")
        self.byok_status_badge.style().unpolish(self.byok_status_badge)
        self.byok_status_badge.style().polish(self.byok_status_badge)

    def _open_model_settings(self) -> None:
        dlg = ModelSettingsDialog(self._model_cfg, self)
        if dlg.exec() == ModelSettingsDialog.DialogCode.Accepted:
            self._model_cfg = dlg.get_config()
            save_gui_config(self._model_cfg, self._config_path)
            self._update_byok_badge()
            self._show_status("BYOK 模型配置已保存")

    def _import_pack(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, "导入便携 Style Pack", "", "StylePack (*.stylepack.zip *.zip)"
        )
        if not chosen:
            return
        try:
            style, pack_dir = import_style_pack(chosen, self.registry, scope="local", overwrite=True)
        except Exception as exc:
            QMessageBox.critical(self, "导入失败", str(exc))
            return
        self._show_status(f"已导入 {style.meta.id} -> {pack_dir}")
        self.refresh_library(select_id=style.meta.id)

    def refresh_library(self, keep_selection: bool = True, select_id: Optional[str] = None) -> None:
        target_id = select_id or (self._selected_id if keep_selection else None)
        query = self.search_input.text().strip()
        scope: SearchScope = self.scope_filter.currentData() or "all"
        polarity = self.polarity_filter.currentData()

        entries = self.registry.search_styles(query=query, scope=scope, polarity=polarity)
        self.count_lbl.setText(f"{len(entries)} 套")

        self.style_list.blockSignals(True)
        self.style_list.clear()
        selected_row = -1
        for row, entry in enumerate(entries):
            item = QListWidgetItem()
            widget = StyleCardWidget(entry)
            item.setSizeHint(widget.sizeHint())
            item.setData(Qt.ItemDataRole.UserRole, (entry.id, entry.scope))
            self.style_list.addItem(item)
            self.style_list.setItemWidget(item, widget)
            if target_id and entry.id == target_id:
                selected_row = row
        self.style_list.blockSignals(False)

        if selected_row >= 0:
            self.style_list.setCurrentRow(selected_row)
            self._load_selected_entry(entries[selected_row].id, entries[selected_row].scope)
        elif entries and not keep_selection:
            self.style_list.setCurrentRow(0)
            self._load_selected_entry(entries[0].id, entries[0].scope)
        elif entries and keep_selection and selected_row < 0:
            self.style_list.setCurrentRow(0)
            self._load_selected_entry(entries[0].id, entries[0].scope)
        elif not entries:
            self._selected_id = None
            self.delete_btn.setEnabled(False)
            self.refine_tab.load_style(None, None, "local")
            self.verify_tab.load_style(None, None, "local")

        self.verify_tab.set_available_overlays(self.registry.get_merged_index("all").styles)
        self._setup_watchers()

    def _on_style_selected(self, current: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem]) -> None:
        if current is None:
            self.delete_btn.setEnabled(False)
            return
        data = current.data(Qt.ItemDataRole.UserRole)
        if not data:
            self.delete_btn.setEnabled(False)
            return
        style_id, scope = data
        self._load_selected_entry(style_id, scope)

    def _load_selected_entry(self, style_id: str, scope: ScopeChoice) -> None:
        try:
            style, pack_dir, found_scope = self.registry.load_style(style_id, scope=scope)
        except Exception as exc:
            self._show_status(f"加载 {style_id} 失败：{exc}")
            return
        self._selected_id = style.meta.id
        self._selected_scope = found_scope
        self.delete_btn.setEnabled(True)
        self.refine_tab.load_style(style, pack_dir, found_scope)
        self.verify_tab.load_style(style, pack_dir, found_scope)
        self.verify_tab.set_available_overlays(self.registry.get_merged_index("all").styles)
        self._show_status(f"已加载 {style.meta.name} ({style.meta.id} · v{style.meta.version})")

    def _open_style_context_menu(self, pos: QPoint) -> None:
        item = self.style_list.itemAt(pos)
        menu = QMenu(self)

        if item is not None:
            self.style_list.setCurrentItem(item)
            data = item.data(Qt.ItemDataRole.UserRole)
            if data:
                style_id, scope = data
                act_open = menu.addAction("打开风格包目录")
                act_open.triggered.connect(lambda: self._open_pack_folder(style_id, scope))
                act_del = menu.addAction("删除此风格包...")
                act_del.triggered.connect(lambda: self.delete_style_entry(style_id, scope, confirm=True))
                menu.addSeparator()

        local_count = len(self.registry.list_styles(scope="local"))
        global_count = len(self.registry.list_styles(scope="global"))
        if local_count > 0:
            act_clear_local = menu.addAction(f"清空本地项目库 ({local_count} 套)...")
            act_clear_local.triggered.connect(lambda: self.clear_library_scope("local", confirm=True))
        if global_count > 0:
            act_clear_global = menu.addAction(f"清空全局用户库 ({global_count} 套)...")
            act_clear_global.triggered.connect(lambda: self.clear_library_scope("global", confirm=True))

        if menu.actions():
            menu.exec(self.style_list.viewport().mapToGlobal(pos))

    def _open_pack_folder(self, style_id: str, scope: ScopeChoice) -> None:
        pack_dir = self.registry.root_for(scope) / style_id
        if pack_dir.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(pack_dir)))

    def delete_selected_style(self) -> bool:
        item = self.style_list.currentItem()
        if item is None:
            return False
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return False
        style_id, scope = data
        return self.delete_style_entry(style_id, scope, confirm=True)

    def delete_style_entry(
        self,
        style_id: str,
        scope: ScopeChoice,
        *,
        confirm: bool = True,
    ) -> bool:
        pack_dir = self.registry.root_for(scope) / style_id
        display_name = style_id
        try:
            st, _, _ = self.registry.load_style(style_id, scope=scope)
            display_name = f"{st.meta.name} ({style_id})"
        except Exception:
            pass

        if confirm:
            scope_zh = "本地项目库 (local)" if scope == "local" else "全局用户库 (global)"
            ans = QMessageBox.warning(
                self,
                "确认删除风格包",
                f"确定要从「{scope_zh}」永久删除以下风格包吗？\n\n"
                f"风格：{display_name}\n"
                f"目录：{pack_dir}\n\n"
                f"该操作将删除该风格包目录及验证产物，不可撤销。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return False

        try:
            removed = self.registry.delete_style(style_id, scope=scope)
        except Exception as exc:
            QMessageBox.critical(self, "删除失败", f"删除风格包目录时出错：\n{exc}")
            return False

        if not removed:
            self._show_status(f"未找到风格包 {style_id}（{scope}）")
            self.refresh_library(keep_selection=False)
            return False

        if self._selected_id == style_id and self._selected_scope == scope:
            self._selected_id = None
        self.refresh_library(keep_selection=False)
        self._show_status(f"已从 {scope} 库删除风格包：{display_name}")
        return True

    def clear_library_scope(self, scope: ScopeChoice, *, confirm: bool = True) -> int:
        entries = self.registry.list_styles(scope=scope)
        if not entries:
            self._show_status(f"{scope} 库当前为空")
            return 0

        if confirm:
            scope_zh = "本地项目库 (local)" if scope == "local" else "全局用户库 (global)"
            ans = QMessageBox.warning(
                self,
                "确认清空风格库",
                f"确定要清空「{scope_zh}」中的全部 {len(entries)} 套风格包吗？\n\n"
                f"目录：{self.registry.root_for(scope)}\n\n"
                f"此操作不可撤销（仅删除含 style.json 的风格包目录）。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return 0

        try:
            removed = self.registry.clear_scope(scope)
        except Exception as exc:
            QMessageBox.critical(self, "清空失败", f"清空风格库时出错：\n{exc}")
            return 0

        self._selected_id = None
        self.refresh_library(keep_selection=False)
        self._show_status(f"已清空 {scope} 库，共删除 {removed} 套风格包")
        return removed

    def _on_style_created(self, style_id: str) -> None:
        self.refresh_library(select_id=style_id)
        self.tabs.setCurrentIndex(1)

    def _on_style_updated(self, style_id: str) -> None:
        self.refresh_library(select_id=style_id)

    def _show_status(self, message: str) -> None:
        self.status_bar.showMessage(message, 6000)
