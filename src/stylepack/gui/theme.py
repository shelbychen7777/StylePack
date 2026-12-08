"""Refined neutral-dark creative-studio QSS theme (color-accurate neutral chrome)."""

from __future__ import annotations

from pathlib import Path

_ASSETS_DIR = Path(__file__).resolve().parent / "assets"
_CHEVRON_DOWN_URL = (_ASSETS_DIR / "chevron_down.svg").as_posix()
_CHECK_WHITE_URL = (_ASSETS_DIR / "check_white.svg").as_posix()

STUDIO_QSS = (
    """
/* === Neutral Dark Studio Base (#111318) === */
QWidget {
    background-color: #111318;
    color: #E5E9F0;
    font-family: "Microsoft YaHei", "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}

QMainWindow, QDialog {
    background-color: #111318;
}

QToolTip {
    background-color: #1F2430;
    color: #F0F4FA;
    border: 1px solid #3C465C;
    border-radius: 6px;
    padding: 5px 9px;
    font-size: 12px;
}

/* === Top Bar === */
QFrame#TopBar {
    background-color: #0E1015;
    border-bottom: 1px solid #222733;
}

QLabel#BrandTitle {
    font-size: 15px;
    font-weight: 800;
    color: #F4F7FC;
    letter-spacing: 0.2px;
    background: transparent;
}

QLabel#BrandVer {
    font-size: 10px;
    font-weight: 700;
    color: #93A8E8;
    background-color: #1C2336;
    border: 1px solid #2E3A5C;
    border-radius: 9px;
    padding: 1px 7px;
}

QLabel#BrandSub {
    font-size: 12px;
    color: #7E8799;
    background: transparent;
}

/* === Sidebar === */
QFrame#Sidebar {
    background-color: #151820;
    border-right: 1px solid #222733;
}

QLabel#SectionHeader {
    font-size: 11px;
    font-weight: 700;
    color: #8F99AC;
    letter-spacing: 0.5px;
    background: transparent;
}

QLabel#MutedLabel {
    color: #8791A4;
    font-size: 12px;
    background: transparent;
}

/* === Cards & Surfaces === */
QFrame#PanelCard {
    background-color: #191D26;
    border: 1px solid #252B38;
    border-radius: 10px;
}

QFrame#InnerCard {
    background-color: #141720;
    border: 1px solid #222835;
    border-radius: 8px;
}

QFrame#InfoBanner {
    background-color: #161C29;
    border: 1px dashed #32405E;
    border-radius: 8px;
}

/* === Inputs & Dropdowns === */
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #101319;
    color: #EEF2F8;
    border: 1px solid #272D3B;
    border-radius: 7px;
    padding: 6px 10px;
    selection-background-color: #4C6EF5;
    selection-color: #FFFFFF;
}

QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover, QComboBox:hover {
    border-color: #384154;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
    border: 1px solid #5C7CFA;
    background-color: #12161F;
}

QLineEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled {
    background-color: #14171E;
    color: #60697A;
    border-color: #202530;
}

QComboBox {
    padding-right: 26px;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border: none;
    background: transparent;
}

QComboBox::down-arrow {
    image: url(__CHEVRON_DOWN__);
    width: 12px;
    height: 12px;
    margin-right: 6px;
}

QComboBox QAbstractItemView {
    background-color: #1C202B;
    color: #EEF2F8;
    border: 1px solid #353E52;
    border-radius: 6px;
    padding: 3px;
    selection-background-color: #314068;
    selection-color: #FFFFFF;
    outline: none;
}

/* === Buttons === */
QPushButton {
    background-color: #232834;
    color: #E3E7F0;
    border: 1px solid #323949;
    border-radius: 7px;
    padding: 6px 12px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #2B3140;
    border-color: #465068;
    color: #FFFFFF;
}

QPushButton:pressed {
    background-color: #1D212B;
}

QPushButton:disabled {
    background-color: #181B22;
    color: #565F70;
    border-color: #232732;
}

QPushButton#PrimaryBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #5979FA, stop:1 #4363E6);
    color: #FFFFFF;
    border: 1px solid #6684FF;
    font-weight: 600;
}

QPushButton#PrimaryBtn:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #6886FF, stop:1 #5170F2);
    border-color: #7D98FF;
}

QPushButton#PrimaryBtn:pressed {
    background-color: #3A57D4;
}

QPushButton#PrimaryBtn:disabled {
    background-color: #1F2638;
    color: #5E6A85;
    border-color: #2A334B;
}

QPushButton#AccentOutlineBtn {
    background-color: #192236;
    color: #A6BAFF;
    border: 1px solid #364C88;
    font-weight: 500;
}

QPushButton#AccentOutlineBtn:hover {
    background-color: #212D48;
    border-color: #5C7CFA;
    color: #D2DDFF;
}

QPushButton#AccentOutlineBtn:disabled {
    background-color: #171B24;
    color: #525B6E;
    border-color: #242A38;
}

QPushButton#DangerBtn {
    background-color: #2E1A1E;
    color: #FF8E9B;
    border: 1px solid #632F39;
    font-weight: 600;
}

QPushButton#DangerBtn:hover {
    background-color: #422229;
    border-color: #8E3F4E;
    color: #FFB0B9;
}

QPushButton#DangerBtn:pressed {
    background-color: #281519;
}

QPushButton#DangerBtn:disabled {
    background-color: #181B22;
    color: #565F70;
    border-color: #232732;
}

QPushButton#SegBtn {
    background-color: #141821;
    color: #8F99AC;
    border: 1px solid #2A303E;
    border-radius: 7px;
    padding: 5px 11px;
    font-size: 12px;
}

QPushButton#SegBtn:hover {
    background-color: #1C2230;
    border-color: #3E4860;
    color: #D8DFEC;
}

QPushButton#SegBtn:checked {
    background-color: #253661;
    color: #FFFFFF;
    border-color: #5C7CFA;
    font-weight: 600;
}

QPushButton#PresetBtn {
    background-color: #171B24;
    color: #9DA7B9;
    border: 1px solid #2C3342;
    border-radius: 13px;
    padding: 3px 12px;
    font-size: 12px;
}

QPushButton#PresetBtn:hover {
    background-color: #202736;
    border-color: #45516E;
    color: #EEF2FA;
}

QPushButton#PresetBtn:checked {
    background-color: #243359;
    color: #B9CAFF;
    border-color: #5C7CFA;
    font-weight: 600;
}

/* === Main Studio Tabs (Clean Underline Navigation) === */
QTabWidget#MainTabs::pane {
    border: none;
    border-top: 1px solid #222733;
    background-color: #111318;
}

QTabWidget#MainTabs > QTabBar {
    background-color: #14171F;
}

QTabWidget#MainTabs > QTabBar::tab {
    background-color: transparent;
    color: #8892A6;
    border: none;
    border-bottom: 2px solid transparent;
    padding: 11px 22px;
    margin-right: 4px;
    font-weight: 600;
    font-size: 13px;
}

QTabWidget#MainTabs > QTabBar::tab:selected {
    color: #F5F7FC;
    border-bottom: 2px solid #5C7CFA;
    background-color: #181C26;
}

QTabWidget#MainTabs > QTabBar::tab:hover:!selected {
    color: #D2D9E6;
    background-color: #171B24;
}

/* === Nested Preview Tabs (Segmented Pill Style) === */
QTabWidget::pane {
    border: none;
    background-color: transparent;
    margin-top: 4px;
}

QTabBar::tab {
    background-color: #141821;
    color: #8D97AA;
    border: 1px solid #262C39;
    padding: 6px 14px;
    margin-right: 5px;
    border-radius: 7px;
    font-weight: 600;
    font-size: 12px;
}

QTabBar::tab:selected {
    background-color: #242B3B;
    color: #F3F6FC;
    border-color: #465475;
}

QTabBar::tab:hover:!selected {
    background-color: #1C212D;
    color: #D2D8E4;
}

/* === Lists & Splitters === */
QListWidget {
    background-color: #101319;
    border: 1px solid #222835;
    border-radius: 8px;
    padding: 5px;
    outline: none;
}

QListWidget::item {
    border-radius: 8px;
    padding: 2px;
    margin: 2px 0px;
    border: 1px solid transparent;
}

QListWidget::item:selected {
    background-color: #1E273B;
    border: 1px solid #4C6EF5;
}

QListWidget::item:hover:!selected {
    background-color: #191E2A;
    border: 1px solid #2B3345;
}

QSplitter::handle {
    background-color: #1E222D;
}

QSplitter::handle:hover {
    background-color: #4C6EF5;
}

QSplitter::handle:horizontal {
    width: 3px;
}

QSplitter::handle:vertical {
    height: 3px;
}

/* === Scrollbars === */
QScrollArea {
    border: none;
    background: transparent;
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px 0px;
}

QScrollBar::handle:vertical {
    background: #2C3240;
    border-radius: 4px;
    min-height: 28px;
}

QScrollBar::handle:vertical:hover {
    background: #424C61;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
    height: 0px;
}

QScrollBar:horizontal {
    background: transparent;
    height: 8px;
    margin: 0px 2px;
}

QScrollBar::handle:horizontal {
    background: #2C3240;
    border-radius: 4px;
    min-width: 28px;
}

QScrollBar::handle:horizontal:hover {
    background: #424C61;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: none;
    width: 0px;
}

/* === Status Bar & Badges === */
QStatusBar {
    background-color: #0E1015;
    color: #8C96A8;
    border-top: 1px solid #222733;
    font-size: 12px;
}

QLabel#BadgePass {
    background-color: #132C20;
    color: #6CE2A3;
    border: 1px solid #23593D;
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 11px;
    font-weight: 700;
}

QLabel#BadgeWarn {
    background-color: #302612;
    color: #F4C45A;
    border: 1px solid #634D1E;
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 11px;
    font-weight: 700;
}

QLabel#BadgeError {
    background-color: #36181D;
    color: #FF8796;
    border: 1px solid #6E2D38;
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 11px;
    font-weight: 700;
}

/* === Checkboxes === */
QCheckBox {
    spacing: 8px;
    background: transparent;
    color: #C7CFDE;
}

QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid #3B4357;
    background-color: #101319;
}

QCheckBox::indicator:hover {
    border-color: #5C7CFA;
}

QCheckBox::indicator:checked {
    background-color: #4C6EF5;
    border: 1px solid #7592FF;
    image: url(__CHECK_WHITE__);
}

/* === Slim Telemetry & Score Progress Bars === */
QProgressBar {
    background-color: #101319;
    border: 1px solid #252C3A;
    border-radius: 4px;
    text-align: center;
    height: 8px;
    font-size: 10px;
}

QProgressBar::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4C6EF5, stop:1 #7D9BFF);
    border-radius: 3px;
}

QProgressBar[level="high"]::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2AB56F, stop:1 #63E2A0);
}

QProgressBar[level="mid"]::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4C6EF5, stop:1 #7D9BFF);
}

QProgressBar[level="low"]::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #D6812F, stop:1 #F4B95A);
}

/* === Context Menus === */
QMenu {
    background-color: #1B202B;
    color: #E8ECF4;
    border: 1px solid #323B4E;
    border-radius: 8px;
    padding: 5px;
}

QMenu::item {
    padding: 6px 16px;
    border-radius: 5px;
}

QMenu::item:selected {
    background-color: #2A3756;
    color: #FFFFFF;
}

QMenu::separator {
    height: 1px;
    background-color: #2A3140;
    margin: 4px 8px;
}
"""
    .replace("__CHEVRON_DOWN__", _CHEVRON_DOWN_URL)
    .replace("__CHECK_WHITE__", _CHECK_WHITE_URL)
)
