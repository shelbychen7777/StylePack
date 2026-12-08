"""Interactive proportional OKLCH palette bar, clickable swatch chips, and CV telemetry meters."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from stylepack.cv.color_math import contrast_ratio
from stylepack.schema.ir import CVTelemetry, PaletteSwatch


class ProportionalStrip(QWidget):
    """Custom QPainter widget rendering proportional area ratios of extracted OKLCH palette."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._swatches: list[PaletteSwatch] = []
        self._empty_text: str = "暂无色板数据"
        self.setMinimumHeight(40)
        self.setMaximumHeight(46)

    def set_palette_swatches(
        self, swatches: list[PaletteSwatch], empty_text: str = "暂无色板数据"
    ) -> None:
        self._swatches = list(swatches)
        self._empty_text = empty_text
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(1, 1, -1, -1)

        if not self._swatches:
            painter.setPen(QPen(QColor("#2A3140"), 1))
            painter.setBrush(QColor("#101319"))
            painter.drawRoundedRect(rect, 7, 7)
            painter.setPen(QColor("#7E889B"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._empty_text)
            return

        total = sum(s.ratio for s in self._swatches) or 1.0
        x = float(rect.left())
        w_total = float(rect.width())
        font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
        painter.setFont(font)

        for idx, sw in enumerate(self._swatches):
            seg_w = w_total * (sw.ratio / total)
            x2 = float(rect.right()) if idx == len(self._swatches) - 1 else x + seg_w
            seg_rect = rect.adjusted(
                int(round(x - rect.left())),
                0,
                int(round(x2 - rect.right())),
                0,
            )
            painter.fillRect(seg_rect, QColor(sw.hex))
            if seg_w >= 68:
                fg = "#FFFFFF" if contrast_ratio(sw.hex, "#FFFFFF") >= contrast_ratio(sw.hex, "#111111") else "#111111"
                painter.setPen(QColor(fg))
                painter.drawText(
                    seg_rect,
                    Qt.AlignmentFlag.AlignCenter,
                    f"{sw.hex} {int(round(sw.ratio * 100))}%",
                )
            x = x2

        painter.setPen(QPen(QColor("#3A404E"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 5, 5)


class PaletteBarWidget(QWidget):
    """Proportional palette strip + clickable swatch buttons (click = select as accent / copy hex)."""

    swatch_clicked = Signal(str)

    def __init__(
        self,
        interactive: bool = True,
        max_cols: Optional[int] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._interactive = interactive
        self._max_cols = max_cols if max_cols is not None else (4 if interactive else 7)
        self._active_hex: Optional[str] = None
        self._swatches: list[PaletteSwatch] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.strip = ProportionalStrip()
        layout.addWidget(self.strip)

        self.chips_container = QWidget()
        self.chips_layout = QGridLayout(self.chips_container)
        self.chips_layout.setContentsMargins(0, 0, 0, 0)
        self.chips_layout.setHorizontalSpacing(6)
        self.chips_layout.setVerticalSpacing(6)
        layout.addWidget(self.chips_container)

    def set_palette(
        self,
        swatches: list[PaletteSwatch],
        active_accent_hex: Optional[str] = None,
        empty_text: str = "暂无色板数据",
    ) -> None:
        self._swatches = list(swatches)
        self._active_hex = active_accent_hex.upper() if active_accent_hex else None
        self.strip.set_palette_swatches(self._swatches, empty_text=empty_text)
        self._rebuild_chips()

    def _rebuild_chips(self) -> None:
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

        has_chips = bool(self._swatches)
        self.chips_container.setVisible(has_chips)
        if not has_chips:
            return

        cols = max(1, self._max_cols)
        for idx, sw in enumerate(self._swatches[:7]):
            btn = QPushButton()
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            is_active = self._active_hex == sw.hex.upper()
            fg = "#FFFFFF" if contrast_ratio(sw.hex, "#FFFFFF") >= contrast_ratio(sw.hex, "#111111") else "#111111"
            border_css = "2px solid #FFFFFF" if is_active else "1px solid #3C4250"
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {sw.hex}; color: {fg}; "
                f"border: {border_css}; border-radius: 6px; padding: 6px 4px; "
                f"font-size: 11px; font-weight: 700; }}"
                f"QPushButton:hover {{ border: 2px solid #6C8CFF; }}"
            )
            label_txt = f"{sw.hex} · {int(round(sw.ratio * 100))}%"
            if is_active:
                label_txt = f"★ {label_txt}"
            btn.setText(label_txt)
            tip = (
                f"{sw.hex} | {sw.role_hint} | OKLCH({sw.oklch[0]:.2f}, {sw.oklch[1]:.3f}, {sw.oklch[2]:.1f})\n"
                + ("点击设为主强调色并重算 WCAG（同时复制色号）" if self._interactive else "点击复制 HEX 色号")
            )
            btn.setToolTip(tip)
            hx = sw.hex
            btn.clicked.connect(lambda _checked=False, color=hx: self._handle_click(color))
            self.chips_layout.addWidget(btn, idx // cols, idx % cols)

    def _handle_click(self, hex_code: str) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(hex_code)
        if self._interactive:
            self._active_hex = hex_code.upper()
            self._rebuild_chips()
        self.swatch_clicked.emit(hex_code)


class TelemetryMetersWidget(QFrame):
    """Compact CV telemetry readout panel (tone, texture, and v1.1 shading/line/detail craft metrics)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("InnerCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(6)

        self.header = QLabel("CV 确定性视觉与工艺遥测（v1.1 · 10 项纯 NumPy 物理指标）")
        self.header.setObjectName("SectionHeader")
        outer.addWidget(self.header)

        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(5)
        self._bars: dict[str, tuple[QProgressBar, QLabel]] = {}

        specs = [
            ("median_lum", "中位亮度"),
            ("flat_region", "平涂色块"),
            ("contrast", "对比跨度"),
            ("dark_outline", "暗色轮廓"),
            ("sat_p90", "饱和度 p90"),
            ("detail_conc", "细节集中度"),
            ("edge_density", "边缘密度"),
            ("margin_open", "边缘留白"),
            ("grain", "高频颗粒"),
            ("sharpness", "整体锐度"),
        ]
        for idx, (key, title) in enumerate(specs):
            row = idx // 2
            col_base = (idx % 2) * 3
            lbl = QLabel(title)
            lbl.setObjectName("MutedLabel")
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            val = QLabel("--")
            val.setMinimumWidth(38)
            val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.grid.addWidget(lbl, row, col_base)
            self.grid.addWidget(bar, row, col_base + 1)
            self.grid.addWidget(val, row, col_base + 2)
            self._bars[key] = (bar, val)

        outer.addLayout(self.grid)

        self.meta_lbl = QLabel("拖入 1~N 张参考图后自动测量")
        self.meta_lbl.setObjectName("MutedLabel")
        self.meta_lbl.setWordWrap(True)
        outer.addWidget(self.meta_lbl)

    def set_telemetry(self, cv: Optional[CVTelemetry]) -> None:
        if cv is None:
            for bar, val in self._bars.values():
                bar.setValue(0)
                val.setText("--")
            self.meta_lbl.setText("拖入 1~N 张参考图后自动测量")
            return

        cm = cv.craft_metrics
        values: dict[str, Optional[float]] = {
            "median_lum": cv.tone_profile.median_luminance,
            "contrast": cv.tone_profile.contrast_p95_p05,
            "sat_p90": cv.saturation_stats.p90,
            "edge_density": cv.texture_metrics.edge_density,
            "grain": cv.texture_metrics.high_freq_grain,
            "sharpness": cv.texture_metrics.sharpness_score,
            "flat_region": cm.flat_region_ratio if cm else None,
            "dark_outline": cm.dark_outline_ratio if cm else None,
            "detail_conc": cm.detail_concentration if cm else None,
            "margin_open": cm.margin_openness if cm else None,
        }
        for k, v in values.items():
            bar, lbl = self._bars[k]
            if v is None:
                bar.setValue(0)
                lbl.setText("--")
            else:
                bar.setValue(int(round(max(0.0, min(1.0, v)) * 100)))
                lbl.setText(f"{v:.2f}")

        tint_part = (
            f" | 暗部色偏: {cm.shadow_tint} · 亮部色偏: {cm.highlight_tint}"
            if cm is not None
            else ""
        )
        lines = [
            f"调性: {cv.tone_profile.key} ({cv.tone_profile.dynamic_range}) | "
            f"饱和分布: {cv.saturation_stats.profile} | 主比例: {cv.dominant_aspect_ratio}{tint_part}"
        ]
        if cv.multi_image_consistency is not None:
            mc = cv.multi_image_consistency
            lines.append(
                f"多图共识 ({cv.image_count} 张): 稳定性 {mc.palette_stability * 100:.0f}% | "
                f"共识色 {', '.join(mc.consistent_hexes) or '无'} | "
                f"离群色 {', '.join(mc.outlier_hexes) or '无'}"
            )
        self.meta_lbl.setText("\n".join(lines))
