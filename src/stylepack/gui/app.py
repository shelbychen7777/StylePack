"""Application entry point for StylePack Studio (PySide6 native desktop GUI)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from stylepack.gui.main_window import StylePackStudioWindow
from stylepack.gui.theme import STUDIO_QSS


def configure_studio_font(app: QApplication) -> None:
    """Ensure crisp CJK + Latin font availability on both Windows desktop and offscreen QPA."""
    win_msyh = Path(r"C:\Windows\Fonts\msyh.ttc")
    if win_msyh.is_file():
        fid = QFontDatabase.addApplicationFont(str(win_msyh))
        fams = QFontDatabase.applicationFontFamilies(fid)
        if fams:
            app.setFont(QFont(fams[0], 9))
            return
    app.setFont(QFont("Microsoft YaHei UI", 9))


def launch_gui(
    project_dir: Optional[str | Path] = None,
    global_root: Optional[str | Path] = None,
) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("StylePack Studio")
    configure_studio_font(app)
    app.setStyleSheet(STUDIO_QSS)

    win = StylePackStudioWindow(global_root=global_root, project_dir=project_dir)
    win.show()
    return app.exec()


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch StylePack Studio desktop GUI")
    parser.add_argument("--project", type=str, default=None, help="Project directory containing .styles/")
    parser.add_argument("--global-dir", type=str, default=None, help="Override global styles directory")
    args = parser.parse_args()
    proj = Path(args.project.strip().strip('"').strip("'")) if args.project else None
    gdir = Path(args.global_dir.strip().strip('"').strip("'")) if args.global_dir else None
    raise SystemExit(launch_gui(project_dir=proj, global_root=gdir))


if __name__ == "__main__":
    main()
