import os
import sys

os.environ.setdefault("OMP_NUM_THREADS", "1")
from pathlib import Path

import torch  # noqa: F401 - load its Windows DLLs before Qt
from PySide6.QtCore import QLockFile, QStandardPaths
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtGui import QIcon, QPixmap
from src.branding import APP_NAME, ICON_PNG


def error(kind, value, tb):
    QMessageBox.critical(None, APP_NAME, f"{kind.__name__} · {value}")


def main():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GangnamSnap.AILightroomEditor")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationDisplayName(APP_NAME)
    image = QPixmap()
    image.loadFromData(ICON_PNG, "PNG")
    app.setWindowIcon(QIcon(image))
    if "--smoke" not in sys.argv and "--probe" not in sys.argv:
        sys.excepthook = error
    if "--probe" in sys.argv:
        from src.hardware import Hardware

        Hardware()
        return 0
    lock = QLockFile(
        str(
            Path(QStandardPaths.writableLocation(QStandardPaths.TempLocation))
            / "LightroomAIEditor.lock"
        )
    )
    if not lock.tryLock(0):
        QMessageBox.information(None, APP_NAME, "이미 실행 중입니다.")
        return 1
    from src.ui import THEME, Window

    app.setStyle("Fusion")
    app.setStyleSheet(THEME)
    window = Window()
    window.showMaximized()
    if "--smoke" in sys.argv:
        app.processEvents()
        window.close()
        return 0
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

