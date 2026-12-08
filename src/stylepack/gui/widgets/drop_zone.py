"""Native Windows drag-and-drop multi-image gallery widget."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QIcon, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


class ImageDropZone(QFrame):
    """Drag-and-drop 1..N reference images directly from Explorer/Desktop."""

    images_changed = Signal(list)  # list[str]

    def __init__(
        self,
        title: str = "拖拽 1~N 张参考图到此处，或点击选择文件",
        single_mode: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("InnerCard")
        self.setAcceptDrops(True)
        self._single_mode = single_mode
        self._paths: list[Path] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.hint_lbl = QLabel(title)
        self.hint_lbl.setObjectName("MutedLabel")
        self.browse_btn = QPushButton("选择图片...")
        self.browse_btn.clicked.connect(self._browse_files)
        self.clear_btn = QPushButton("清空")
        self.clear_btn.clicked.connect(self.clear)
        top.addWidget(self.hint_lbl, 1)
        top.addWidget(self.browse_btn)
        top.addWidget(self.clear_btn)
        layout.addLayout(top)

        self.list_widget = QListWidget()
        self.list_widget.setViewMode(QListWidget.ViewMode.IconMode)
        self.list_widget.setIconSize(QSize(112, 78))
        self.list_widget.setGridSize(QSize(136, 128))
        self.list_widget.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list_widget.setMovement(QListWidget.Movement.Static)
        self.list_widget.setSpacing(6)
        self.list_widget.setMinimumHeight(138)
        self.list_widget.setMaximumHeight(154)
        self.list_widget.itemDoubleClicked.connect(self._remove_item)
        self.list_widget.setToolTip("双击任意缩略图可将其移除")

        self.empty_placeholder = QLabel("将 1~N 张参考图拖放到此处\n或点击右上角「选择图片...」（双击缩略图可移除）")
        self.empty_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_placeholder.setMinimumHeight(134)
        self.empty_placeholder.setMaximumHeight(150)
        self.empty_placeholder.setStyleSheet(
            "background-color: #101319; color: #6E788C; border: 1px dashed #2E3648; "
            "border-radius: 8px; padding: 12px; font-size: 12px;"
        )
        layout.addWidget(self.empty_placeholder)
        layout.addWidget(self.list_widget)
        self.list_widget.setVisible(False)

    def image_paths(self) -> list[str]:
        return [str(p) for p in self._paths]

    def set_images(self, paths: list[str | Path]) -> None:
        self._paths = []
        self.add_images(paths)

    def add_images(self, paths: list[str | Path]) -> None:
        valid: list[Path] = []
        for raw in paths:
            p = Path(raw).expanduser().resolve()
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                valid.append(p)
        if not valid:
            return
        if self._single_mode:
            self._paths = [valid[-1]]
        else:
            existing = {str(p).lower() for p in self._paths}
            for p in valid:
                if str(p).lower() not in existing:
                    self._paths.append(p)
                    existing.add(str(p).lower())
        self._refresh_list()
        self.images_changed.emit(self.image_paths())

    def clear(self) -> None:
        if not self._paths:
            return
        self._paths.clear()
        self._refresh_list()
        self.images_changed.emit([])

    def _remove_item(self, item: QListWidgetItem) -> None:
        path_str = item.data(Qt.ItemDataRole.UserRole)
        self._paths = [p for p in self._paths if str(p) != path_str]
        self._refresh_list()
        self.images_changed.emit(self.image_paths())

    def _refresh_list(self) -> None:
        self.list_widget.clear()
        has_items = bool(self._paths)
        self.empty_placeholder.setVisible(not has_items)
        self.list_widget.setVisible(has_items)
        for p in self._paths:
            pix = QPixmap(str(p))
            if not pix.isNull():
                thumb = pix.scaled(
                    112,
                    84,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                icon = QIcon(thumb)
                size_txt = f"{pix.width()}×{pix.height()}"
            else:
                icon = QIcon()
                size_txt = ""
            item = QListWidgetItem(icon, f"{p.name}\n{size_txt}")
            item.setSizeHint(QSize(128, 122))
            item.setData(Qt.ItemDataRole.UserRole, str(p))
            self.list_widget.addItem(item)

    def _browse_files(self) -> None:
        filt = "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)"
        if self._single_mode:
            chosen, _ = QFileDialog.getOpenFileName(self, "选择图片", "", filt)
            if chosen:
                self.add_images([chosen])
        else:
            chosen_list, _ = QFileDialog.getOpenFileNames(self, "选择 1~N 张参考图", "", filt)
            if chosen_list:
                self.add_images(chosen_list)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in IMAGE_EXTS:
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        if paths:
            self.add_images(paths)
            event.acceptProposedAction()
