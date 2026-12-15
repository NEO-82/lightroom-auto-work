import os
import sys

os.environ.setdefault("OMP_NUM_THREADS", "1")
from pathlib import Path

import torch  # noqa: F401 - load its Windows DLLs before Qt
from PySide6.QtCore import QLockFile, QStandardPaths
from PySide6.QtWidgets import QApplication, QMessageBox


def error(kind, value, tb):
    QMessageBox.critical(None, "Lightroom AI Editor", f"{kind.__name__} · {value}")


def main():
    app = QApplication(sys.argv)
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
        QMessageBox.information(None, "Lightroom AI Editor", "이미 실행 중입니다.")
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
