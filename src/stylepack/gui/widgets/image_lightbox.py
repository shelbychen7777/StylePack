"""Zoomable, pannable full-resolution Image Lightbox Dialog with lossless / format-converting download."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

from PIL import Image
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QKeyEvent, QMouseEvent, QPainter, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def save_image_copy(source_path: str | Path, dest_path: str | Path) -> Path:
    """Save a full-resolution copy of an image, converting format cleanly if extension differs."""
    src = Path(source_path)
    dst = Path(dest_path)
    if not src.is_file():
        raise FileNotFoundError(f"源图片不存在: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)

    if src.suffix.lower() == dst.suffix.lower() and src.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
        shutil.copy2(src, dst)
        return dst

    with Image.open(src) as img:
        ext = dst.suffix.lower()
        if ext in {".jpg", ".jpeg"}:
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img.save(dst, format="JPEG", quality=95)
        elif ext == ".webp":
            img.save(dst, format="WEBP", quality=95)
        elif ext == ".bmp":
            if img.mode == "RGBA":
                img = img.convert("RGB")
            img.save(dst, format="BMP")
        else:
            img.save(dst, format="PNG")
    return dst


class ZoomableImageView(QGraphicsView):
    """Smooth wheel-zoom + click-drag-pan + double-click toggle QGraphicsView for inspecting image details."""

    zoom_changed = Signal(float)

    MIN_ZOOM = 0.10
    MAX_ZOOM = 8.00

    def __init__(self, pixmap: QPixmap, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self._pix_item = QGraphicsPixmapItem(pixmap)
        self._pix_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene.addItem(self._pix_item)
        self._scene.setSceneRect(self._pix_item.boundingRect())
        self.setScene(self._scene)

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setBackgroundBrush(QBrush(QColor("#0F1116")))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.SmartViewportUpdate)
        self._is_fitted = True

    def current_zoom(self) -> float:
        return float(self.transform().m11())

    def set_zoom(self, target_scale: float) -> None:
        clamped = max(self.MIN_ZOOM, min(self.MAX_ZOOM, float(target_scale)))
        cur = self.current_zoom()
        if cur <= 0:
            self.resetTransform()
            cur = 1.0
        factor = clamped / cur
        self.scale(factor, factor)
        self._is_fitted = False
        self.zoom_changed.emit(self.current_zoom())

    def zoom_by(self, factor: float) -> None:
        self.set_zoom(self.current_zoom() * factor)

    def fit_to_window(self) -> None:
        if self._pix_item.pixmap().isNull():
            return
        self.resetTransform()
        self.fitInView(self._pix_item, Qt.AspectRatioMode.KeepAspectRatio)
        self._is_fitted = True
        self.zoom_changed.emit(self.current_zoom())

    def reset_actual_size(self) -> None:
        self.resetTransform()
        self._is_fitted = False
        self.zoom_changed.emit(1.0)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return
        factor = 1.18 if delta > 0 else (1.0 / 1.18)
        self.zoom_by(factor)
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._is_fitted or abs(self.current_zoom() - 1.0) > 0.05:
                self.reset_actual_size()
            else:
                self.fit_to_window()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class ImageLightboxDialog(QDialog):
    """Full-screen-capable lightbox viewer for zooming, panning, and downloading images."""

    image_saved = Signal(str)

    def __init__(
        self,
        image_path: str | Path,
        *,
        title: str = "图像细节查看",
        suggested_filename: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._image_path = Path(image_path)
        self._suggested_filename = suggested_filename or self._image_path.name
        self._pixmap = QPixmap(str(self._image_path))

        self.setWindowTitle(f"{title} — {self._image_path.name}")
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.resize(1120, 820)
        self.setMinimumSize(640, 480)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # Top Toolbar
        bar = QFrame()
        bar.setObjectName("PanelCard")
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(10, 8, 10, 8)
        bar_lay.setSpacing(8)

        self.info_lbl = QLabel(
            f"{title}  ·  {self._pixmap.width()} × {self._pixmap.height()} px"
            if not self._pixmap.isNull()
            else title
        )
        self.info_lbl.setObjectName("SectionHeader")

        self.zoom_out_btn = QPushButton("缩小 (-)")
        self.zoom_out_btn.clicked.connect(self.zoom_out)

        self.zoom_lbl = QLabel("100%")
        self.zoom_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_lbl.setMinimumWidth(56)
        self.zoom_lbl.setStyleSheet(
            "font-weight: 700; color: #A5B8FF; background-color: #1D2434; "
            "border: 1px solid #303D58; border-radius: 5px; padding: 3px 6px;"
        )

        self.zoom_in_btn = QPushButton("放大 (+)")
        self.zoom_in_btn.clicked.connect(self.zoom_in)

        self.fit_btn = QPushButton("适应窗口")
        self.fit_btn.clicked.connect(self.fit_to_window)

        self.actual_btn = QPushButton("1:1 原图")
        self.actual_btn.clicked.connect(self.reset_actual_size)

        self.download_btn = QPushButton("下载保存...")
        self.download_btn.setObjectName("PrimaryBtn")
        self.download_btn.clicked.connect(self.download_image)

        self.close_btn = QPushButton("关闭")
        self.close_btn.clicked.connect(self.accept)

        bar_lay.addWidget(self.info_lbl)
        bar_lay.addStretch(1)
        bar_lay.addWidget(self.zoom_out_btn)
        bar_lay.addWidget(self.zoom_lbl)
        bar_lay.addWidget(self.zoom_in_btn)
        bar_lay.addWidget(self.fit_btn)
        bar_lay.addWidget(self.actual_btn)
        bar_lay.addSpacing(6)
        bar_lay.addWidget(self.download_btn)
        bar_lay.addWidget(self.close_btn)
        root.addWidget(bar)

        # Interactive Canvas
        self.viewer = ZoomableImageView(self._pixmap, self)
        self.viewer.zoom_changed.connect(self._on_zoom_changed)
        root.addWidget(self.viewer, 1)

        # Bottom subtle hint
        hint = QLabel("操作提示：鼠标滚轮自由缩放（10%~800%） · 按住左键拖拽查看细节 · 双击切换 1:1 原图 / 适应窗口 · Esc 关闭")
        hint.setObjectName("MutedLabel")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(hint)

        QTimer.singleShot(0, self.fit_to_window)

    def _on_zoom_changed(self, ratio: float) -> None:
        self.zoom_lbl.setText(f"{int(round(ratio * 100))}%")

    def current_zoom_ratio(self) -> float:
        return self.viewer.current_zoom()

    def zoom_in(self) -> None:
        self.viewer.zoom_by(1.25)

    def zoom_out(self) -> None:
        self.viewer.zoom_by(1.0 / 1.25)

    def fit_to_window(self) -> None:
        self.viewer.fit_to_window()

    def reset_actual_size(self) -> None:
        self.viewer.reset_actual_size()

    def download_image(self) -> Optional[Path]:
        if not self._image_path.is_file():
            QMessageBox.warning(self, "无法下载", "当前图片文件不存在。")
            return None
        default_dir = Path.home() / "Desktop"
        if not default_dir.is_dir():
            default_dir = Path.home()
        default_path = str(default_dir / self._suggested_filename)
        chosen, _ = QFileDialog.getSaveFileName(
            self,
            "下载保存图片",
            default_path,
            "PNG 图像 (*.png);;JPEG 图像 (*.jpg *.jpeg);;WebP 图像 (*.webp);;全部文件 (*.*)",
        )
        if not chosen:
            return None
        try:
            saved = save_image_copy(self._image_path, chosen)
        except Exception as exc:
            QMessageBox.critical(self, "保存失败", f"导出图片时出错：{exc}")
            return None
        self.image_saved.emit(str(saved))
        QMessageBox.information(self, "保存成功", f"已将高清图片保存到：\n{saved}")
        return saved

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_in()
            return
        if key == Qt.Key.Key_Minus:
            self.zoom_out()
            return
        if key == Qt.Key.Key_0:
            self.fit_to_window()
            return
        if key == Qt.Key.Key_1:
            self.reset_actual_size()
            return
        super().keyPressEvent(event)
