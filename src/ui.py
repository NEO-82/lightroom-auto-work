import os
import time
from collections import OrderedDict
from pathlib import Path

import psutil
from PySide6 import QtGui as G
from PySide6 import QtWidgets as W
from PySide6.QtCore import QSettings, QSize, Qt, QTimer, QPoint

from . import dialogs as dlg
from . import jobs, photos, xmp, distribution
from .branding import APP_NAME, APP_VERSION, ICON_PNG
from .filmstrip import Filmstrip
from .dialogs import button, confirm
from .hardware import GB, Hardware, sensors
from .store import Store, home

THEME = """
QWidget {background:#202226;color:#e2e5e9;font: 14px 'Malgun Gothic';}
QMainWindow, QToolBar {background:#191b1e;}
QToolBar {spacing:6px; padding:10px;border:0;}
QPushButton,QToolButton,QComboBox,QDoubleSpinBox {background:#32353b;border:1px solid #40454b;border-radius:5px;padding:7px;}
QPushButton:hover,QToolButton:hover {background:#454b55;}
QPushButton:disabled,QToolButton:disabled {color:#a0a5ad;}
QPushButton#homeAction {text-align:left;padding:18px;background:#30363c;border-radius:9px;border:1px solid #505a65;color:#f0f4f6;font-size:17px;font-weight:bold;}
QPushButton#homeAction:hover {background:#3d514e;border-color:#a9daca;}
QPushButton#primary {background:#a9daca;color:#152822;font-weight:bold;}
QPushButton#primary:disabled {background:#536861;}
QLabel#heading {color:#a9daca;font-size:14px;font-weight:bold;padding-top:8px;}
QListWidget,QTreeView,QTableView,QPlainTextEdit,QLineEdit {background:#191b1e;border:0;selection-background-color:#446159;}
QListWidget::item {padding:4px;}
QListWidget::item:selected {background:#324a44;border:1px solid #a9daca;}
QHeaderView::section {background:#2c2e32;padding:5px;border:0;}
QProgressBar {background:#35393c;border:0;height:5px;}
QProgressBar::chunk {background:#a9daca;}
QGraphicsView {background:#101113;border:0;}
QToolTip {background:#35393c;color:white;}
"""


def pixmap(a):
    h, w, _ = a.shape
    return G.QPixmap.fromImage(
        G.QImage(a.tobytes(), w, h, w * 3, G.QImage.Format_RGB888).copy()
    )


def panel(parent):
    w = W.QWidget()
    parent.addWidget(w)
    return W.QVBoxLayout(w)


def row(layout, *widgets):
    line = W.QHBoxLayout()
    layout.addLayout(line)
    for w in widgets:
        line.addWidget(w)


def heading(text):
    label = W.QLabel(text)
    label.setObjectName("heading")
    return label


class Window(W.QMainWindow):
    def __init__(self, folder=None):
        super().__init__()
        self.setWindowTitle(APP_VERSION)
        icon = G.QPixmap()
        icon.loadFromData(ICON_PNG, "PNG")
        self.setWindowIcon(G.QIcon(icon))
        self.resize(1420, 900)
        self.db = Store(folder or home())
        self.default_style = None
        bundled = Path(__file__).resolve().parents[1] / "deployment-style.lraimodel"
        if bundled.is_file():
            try:
                empty = not any(self.db.current(i) or self.db.rows(i) for i in self.db.styles())
                deployed = distribution.install(self.db, bundled)
                if empty or not any(self.db.current(i) and not distribution.is_deployment(self.db, i) for i in self.db.styles()):
                    self.default_style = deployed
            except Exception as e:
                W.QMessageBox.warning(self, APP_NAME, "내장 AI 모델을 읽을 수 없습니다: " + str(e))
        self.machine = QSettings("LRAI", "Editor")
        self.hw = Hardware()
        self.hw.select(self.machine.value("backend", "자동 선택"))
        self.kind = ""
        self.job = None
        self.paths = []
        self.items = {}
        self.results = {}
        self.cache = OrderedDict()
        self.pending = None
        self.viewer = None
        self.errors = {}
        self.stats = ""
        self.sensor = None
        self.folder = None
        self.pending_load = None
        self.thumb_attempted = set()
        self.thumbnail_cancelled = False
        self.thumb_timer = QTimer(self)
        self.thumb_timer.setSingleShot(True)
        self.thumb_timer.setInterval(120)
        self.thumb_timer.timeout.connect(self.visible_thumbs)
        self.toolbar = self.addToolBar("작업")
        self.toolbar.setMovable(False)
        for t, fn in [
            ("홈", self.show_home),
            ("사진 폴더 변경", self.choose),
            ("AI 자동 보정", self.predict),
            ("XMP 저장", self.save),
            ("작업 되돌리기", self.undo),
            ("폴더 탐색", self.toggle_sidebar),
            ("세부 보기", self.toggle_details),
            ("고급 설정", self.settings),
        ]:
            b = button(t, fn)
            if t == "AI 자동 보정":
                b.setObjectName("primary")
            self.toolbar.addWidget(b)
        menu = self.menuBar().addMenu("관리")
        for title, fn in [
            ("AI 학습 데이터 백업", self.backup),
            ("AI 학습 데이터 복원", self.restore),
            ("배포용 AI 내보내기", self.export_model),
            ("배포용 AI 가져오기", self.import_model),
            ("데이터 저장 위치 변경", self.relocate),
        ]:
            menu.addAction(title, lambda checked=False, f=fn: f())
        body = W.QWidget()
        self.pages = W.QStackedWidget()
        self.setCentralWidget(self.pages)
        self.pages.addWidget(body)
        base = W.QVBoxLayout(body)
        split = W.QSplitter()
        base.addWidget(split, 1)
        left = panel(split)
        left.addWidget(heading("브랜드 스타일"))
        self.brand = W.QComboBox()
        left.addWidget(self.brand)
        self.brand.currentIndexChanged.connect(self.style_changed)
        self.manage_button = button("관리", self.manage)
        self.versions_button = button("모델 이력", self.versions)
        row(left, self.manage_button, self.versions_button)
        left.addWidget(heading("폴더 탐색기"))
        self.tree = W.QTreeView()
        self.fs = W.QFileSystemModel()
        from PySide6.QtCore import QDir

        self.fs.setFilter(QDir.AllDirs | QDir.NoDotAndDotDot | QDir.Drives)
        self.fs.setRootPath("")
        self.tree.setModel(self.fs)
        self.tree.setHeaderHidden(True)
        for i in range(1, 4):
            self.tree.hideColumn(i)
        # QFileSystemModel enumerates directories only. Selecting or expanding a
        # directory must never trigger a photo scan.
        left.addWidget(self.tree, 1)
        self.tree.selectionModel().currentChanged.connect(self.folder_selected)
        self.selected_folder = W.QLabel("폴더를 선택하세요")
        self.selected_folder.setWordWrap(True)
        left.addWidget(self.selected_folder)
        self.recursive = W.QCheckBox("하위 폴더 포함")
        self.recursive.setChecked(False)
        left.addWidget(self.recursive)
        self.file_filter = W.QComboBox()
        self.file_filter.addItems(["전체 사진", "RAW만", "JPG만"])
        left.addWidget(self.file_filter)
        self.open_folder = button("선택한 폴더 불러오기", self.open_selected)
        self.open_folder.setObjectName("primary")
        left.addWidget(self.open_folder)
        self.lists = {}
        for key in ["최근 작업 폴더", "학습 폴더"]:
            left.addWidget(heading(key))
            self.lists[key] = W.QListWidget()
            self.lists[key].setMaximumHeight(96)
            self.lists[key].itemDoubleClicked.connect(
                lambda i: self.select_recent(Path(i.text()))
            )
            left.addWidget(self.lists[key])
            self.recent(key)
        self.sidebar = left.parentWidget()
        center = panel(split)
        self.title = W.QLabel("사진 불러오기에서 촬영 폴더를 선택하세요")
        center.addWidget(self.title)
        self.scene = W.QGraphicsScene(self)
        self.view = W.QGraphicsView(self.scene)
        self.view.setDragMode(W.QGraphicsView.ScrollHandDrag)
        self.view.setRenderHint(G.QPainter.SmoothPixmapTransform)
        center.addWidget(self.view, 1)
        self.compare = W.QCheckBox("예상 보정 결과 · Lightroom과 다를 수 있음")
        self.compare.toggled.connect(self.draw)
        row(
            center,
            button("이전", lambda: self.navigate(-1)),
            button("다음", lambda: self.navigate(1)),
            self.compare,
            button("−", lambda: self.view.scale(0.8, 0.8)),
            button("맞춤", self.fit),
            button("+", lambda: self.view.scale(1.25, 1.25)),
        )
        self.strip = Filmstrip()
        self.strip.currentRowChanged.connect(self.preview)
        self.strip.horizontalScrollBar().valueChanged.connect(self.schedule_thumbs)
        self.strip.itemChanged.connect(self.selection_changed)
        self.thumb_size = W.QComboBox()
        self.thumb_size.addItems(["작게", "보통", "크게"])
        self.thumb_size.setCurrentIndex(1)
        self.thumb_size.currentIndexChanged.connect(self.resize_strip)
        self.current_save = W.QCheckBox("현재 사진 저장 선택")
        self.current_save.setEnabled(False)
        self.current_save.toggled.connect(self.toggle_current_save)
        strip_controls = W.QHBoxLayout()
        strip_controls.addWidget(W.QLabel("썸네일 크기"))
        strip_controls.addWidget(self.thumb_size)
        strip_controls.addSpacing(20)
        strip_controls.addWidget(self.current_save)
        strip_controls.addStretch()
        self.select_all_save = button("전체 선택", lambda: self.select_save("all"))
        self.select_recommended = button("확인 필요 제외", lambda: self.select_save("recommended"))
        self.clear_save = button("선택 해제", lambda: self.select_save("none"))
        self.select_all_save.setToolTip("보정값이 있는 모든 사진 선택 · 확인 필요 사진 포함 (Ctrl+A)")
        self.select_recommended.setToolTip("확인 필요 표시가 없는 보정 결과만 선택")
        self.save_count = W.QLabel("저장 선택 0장 / 가능 0장")
        for w in (self.select_all_save, self.select_recommended, self.clear_save, self.save_count):
            strip_controls.addWidget(w)
        self.select_shortcut = G.QShortcut(G.QKeySequence("Ctrl+A"), self.strip)
        self.select_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.select_shortcut.activated.connect(lambda: self.select_save("all"))
        self.selection_locked = False
        self.selection_timer = QTimer(self)
        self.selection_timer.setSingleShot(True)
        self.selection_timer.setInterval(50)
        self.selection_timer.timeout.connect(self.refresh_save_selection)
        center.addLayout(strip_controls)
        center.addWidget(self.strip)
        right = panel(split)
        self.details = right.parentWidget()
        right.addWidget(heading("사진 정보"))
        self.exif = W.QLabel()
        self.exif.setWordWrap(True)
        right.addWidget(self.exif)
        right.addWidget(heading("보정값  /  현재 → 예상"))
        self.fields = []
        for label in dlg.LABELS:
            field = W.QLabel("—")
            field.setAlignment(Qt.AlignRight)
            row(right, W.QLabel(label), field)
            self.fields.append(field)
        self.review = W.QLabel()
        self.review.setWordWrap(True)
        self.review.setStyleSheet("color:#efc18b")
        right.addWidget(self.review)
        self.options = button("강도 · 허용 범위 · 보호", self.adjust)
        right.addWidget(self.options)
        right.addStretch()
        self.model_info = W.QLabel()
        self.model_info.setWordWrap(True)
        right.addWidget(self.model_info)
        self.retry = button("실패 사진 다시 처리", self.retry_failed)
        right.addWidget(self.retry)
        self.sidebar.setMinimumWidth(255)
        split.setSizes([275, 850, 295])
        split.setStretchFactor(1, 1)
        self.progress = W.QProgressBar()
        self.progress.setTextVisible(False)
        base.addWidget(self.progress)
        self.status = W.QLabel("대기 중")
        self.status.setMinimumWidth(0)
        self.usage = W.QLabel()
        self.usage.setWordWrap(True)
        self.usage.setMaximumWidth(410)
        self.pause = button("일시정지", self.toggle)
        self.stop = button("취소", lambda: self.job.cancel())
        row(
            base,
            self.status,
            self.usage,
            self.pause,
            self.stop,
            button("오류 보기", self.show_errors),
        )
        self.sidebar.hide()
        self.details.hide()
        self.build_home()
        self.build_workflow()
        self.build_manage()
        self.reload(self.default_style or self.db.get("pref","selected-style"))
        self.busy(False)
        self.show_home()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.monitor)
        self.timer.start(3000)
        self.monitor()

    def build_home(self):
        page = W.QWidget()
        layout = W.QVBoxLayout(page)
        layout.setContentsMargins(48, 35, 48, 35)
        layout.addStretch()
        title = W.QLabel(APP_NAME)
        title.setStyleSheet("font-size:32px;font-weight:bold;color:#a9daca;")
        layout.addWidget(title, 0, Qt.AlignHCenter)
        subtitle = W.QLabel("원하는 작업을 선택하세요")
        layout.addWidget(subtitle, 0, Qt.AlignHCenter)
        self.home_status = W.QLabel()
        layout.addWidget(self.home_status, 0, Qt.AlignHCenter)
        for title, desc, fn in [
            ("기준 사진 보정  ·  Lightroom Classic", "기준 사진 1장과 비교해 가상 복사본 1~30장 보정", self.open_reference),
            ("내 보정 스타일 학습하기", "Lightroom에서 저장한 RAW + XMP로 나만의 AI 만들기", self.learn),
            ("새로운 사진 자동 보정하기", "사진 폴더 선택 → AI 보정 → 결과 검토 → XMP 저장", self.choose),
            ("AI 추가 학습하기", "수정한 XMP를 다시 불러와 기존 스타일 개선", self.choose_feedback),
            ("AI 학습 데이터 관리", "스타일 관리, 모델 이력, 다른 PC로 이전", self.data_actions),
        ]:
            b = button(title + "\n" + desc, fn)
            b.setObjectName("homeAction")
            b.setMinimumHeight(76)
            b.setFixedWidth(620)
            layout.addWidget(b, 0, Qt.AlignHCenter)
        layout.addStretch()
        self.home_page = page
        self.pages.addWidget(page)

    def open_reference(self):
        if not self.job:
            from .reference_ui import ReferenceDialog
            dialog = ReferenceDialog(self)
            dialog.exec()
            dialog.deleteLater()

    def show_home(self):
        if self.job:
            return
        self.home_status.setText(self.brand.currentText() + " · " + self.model_info.text())
        self.pages.setCurrentWidget(self.home_page)
        self.toolbar.hide()

    def show_work(self):
        self.pages.setCurrentIndex(0)
        self.toolbar.show()

    def choose_feedback(self):
        self.open_workflow("feedback")

    def toggle_sidebar(self):
        self.sidebar.setVisible(not self.sidebar.isVisible())

    def toggle_details(self):
        self.details.setVisible(not self.details.isVisible())

    def build_workflow(self):
        page = W.QWidget()
        root = W.QVBoxLayout(page)
        root.setContentsMargins(32, 24, 32, 24)
        root.addWidget(button("← 홈", self.show_home), 0, Qt.AlignLeft)
        root.addStretch()
        content = W.QWidget()
        content.setMinimumWidth(520)
        content.setMaximumWidth(760)
        layout = W.QVBoxLayout(content)
        layout.setSpacing(14)
        self.workflow_title = heading("")
        self.workflow_title.setStyleSheet("font-size:27px;font-weight:bold;color:#a9daca")
        layout.addWidget(self.workflow_title)
        self.workflow_help = W.QLabel()
        self.workflow_help.setWordWrap(True)
        layout.addWidget(self.workflow_help)
        layout.addWidget(heading("보정 스타일"))
        self.workflow_brand = W.QComboBox()
        self.workflow_brand.currentIndexChanged.connect(self.select_workflow_style)
        self.new_style_button = button("새 스타일 만들기", self.new_style)
        row(layout, self.workflow_brand, self.new_style_button)
        self.workflow_model = W.QLabel()
        layout.addWidget(self.workflow_model)
        self.workflow_folder = W.QLabel("선택된 폴더 없음")
        self.workflow_folder.setWordWrap(True)
        self.workflow_pick = button("사진 폴더 선택", self.pick_workflow_folder)
        layout.addWidget(self.workflow_pick)
        layout.addWidget(self.workflow_folder)
        self.workflow_recursive = W.QCheckBox("하위 폴더도 포함")
        self.workflow_recursive.toggled.connect(self.rescan_workflow)
        layout.addWidget(self.workflow_recursive)
        self.workflow_count = W.QLabel("사진 0장")
        self.workflow_count.setStyleSheet("font-size:20px;font-weight:bold;")
        layout.addWidget(self.workflow_count)
        self.workflow_session = W.QLineEdit()
        self.workflow_session.setPlaceholderText("예식 이름 (같은 예식은 같은 이름)")
        self.workflow_session.textChanged.connect(self.refresh_workflow)
        layout.addWidget(self.workflow_session)
        self.workflow_start = button("시작", self.start_workflow)
        self.workflow_start.setObjectName("primary")
        self.workflow_start.setMinimumHeight(48)
        layout.addWidget(self.workflow_start)
        self.workflow_progress = W.QProgressBar()
        self.workflow_progress.setMinimumHeight(24)
        self.workflow_progress.setStyleSheet("QProgressBar {height:24px;text-align:center;}")
        layout.addWidget(self.workflow_progress)
        self.workflow_status = W.QLabel("대기 중")
        self.workflow_status.setWordWrap(True)
        layout.addWidget(self.workflow_status)
        self.workflow_cancel = button("작업 취소", lambda: self.job.cancel() if self.job else None)
        row(layout, self.workflow_cancel, button("오류 보기", self.show_errors))
        root.addWidget(content, 0, Qt.AlignHCenter)
        root.addStretch()
        self.workflow_page = page
        self.pages.addWidget(page)
        self.workflow_mode = None
        self.workflow_path = None
        self.workflow_paths = []
        self.workflow_ready = False

    def build_manage(self):
        page = W.QWidget()
        layout = W.QVBoxLayout(page)
        layout.addWidget(button("← 홈", self.show_home), 0, Qt.AlignLeft)
        layout.addStretch()
        title = heading("AI 학습 데이터 관리")
        title.setStyleSheet("font-size:28px;font-weight:bold;color:#a9daca")
        layout.addWidget(title, 0, Qt.AlignHCenter)
        self.manage_brand = W.QComboBox()
        self.manage_brand.currentIndexChanged.connect(self.select_manage_style)
        self.manage_brand.setFixedWidth(600)
        layout.addWidget(self.manage_brand, 0, Qt.AlignHCenter)
        for label, fn in [
            ("배포용 AI 내보내기 · 모델만", self.export_model),
            ("배포용 AI 가져오기 · 바로 자동 보정", self.import_model),
            ("전체 학습 데이터 백업 · 재학습용", self.backup),
            ("전체 학습 데이터 복원", self.restore),
            ("스타일 관리", self.manage),
            ("모델 이력", self.versions),
            ("고급 설정", self.settings),
            ("데이터 저장 위치", self.relocate),
            ("마지막 XMP 저장 되돌리기", self.undo),
        ]:
            b = button(label, fn)
            b.setFixedWidth(600)
            b.setMinimumHeight(36)
            layout.addWidget(b, 0, Qt.AlignHCenter)
        self.manage_status = W.QLabel("")
        layout.addWidget(self.manage_status, 0, Qt.AlignHCenter)
        layout.addStretch()
        self.manage_page = page
        self.pages.addWidget(page)

    def sync_style_lists(self):
        for combo in (self.workflow_brand, self.manage_brand):
            combo.blockSignals(True)
            combo.clear()
            for i, name in self.db.styles().items():
                combo.addItem(name, i)
            combo.setCurrentIndex(combo.findData(self.s))
            combo.blockSignals(False)

    def select_workflow_style(self):
        if self.workflow_brand.currentData() is not None:
            self.brand.setCurrentIndex(self.brand.findData(self.workflow_brand.currentData()))
            self.refresh_workflow()

    def select_manage_style(self):
        if self.manage_brand.currentData() is not None:
            self.brand.setCurrentIndex(self.brand.findData(self.manage_brand.currentData()))

    def new_style(self):
        name, ok = W.QInputDialog.getText(self, "새 스타일", "스타일 이름")
        if ok and name.strip():
            try:
                self.reload(self.db.create(name))
            except Exception as e:
                self.info(e)

    def open_workflow(self, mode):
        if self.job:
            return
        self.workflow_mode = mode
        self.workflow_path = None
        self.workflow_paths = []
        self.workflow_ready = False
        self.workflow_session.clear()
        self.workflow_recursive.blockSignals(True)
        self.workflow_recursive.setChecked(False)
        self.workflow_recursive.blockSignals(False)
        labels = {
            "learn": ("내 보정 스타일 학습하기", "Lightroom에서 보정한 RAW와 XMP를 같은 폴더에 저장하세요. 한 예식씩 선택하며, 다른 예식 두 팀 이상이 필요합니다.", "AI 학습 시작"),
            "predict": ("새로운 사진 자동 보정하기", "보정할 RAW 폴더와 학습된 스타일을 선택하세요. 결과 검토 후 XMP를 저장합니다.", "AI 자동 보정 시작"),
            "feedback": ("AI 추가 학습하기", "AI가 보정한 사진을 Lightroom에서 수정하고 XMP를 저장한 폴더를 선택하세요.", "추가 학습 시작"),
        }
        title, help_text, action = labels[mode]
        self.workflow_title.setText(title)
        self.workflow_help.setText(help_text)
        self.workflow_start.setText(action)
        self.workflow_folder.setText("선택된 폴더 없음")
        self.workflow_count.setText("사진 0장")
        self.workflow_status.setText("폴더를 선택하세요.")
        self.workflow_progress.setValue(0)
        self.workflow_session.setVisible(mode != "predict")
        self.sync_style_lists()
        self.pages.setCurrentWidget(self.workflow_page)
        self.toolbar.hide()
        self.refresh_workflow()

    def refresh_workflow(self, *_):
        if not hasattr(self, "workflow_start"):
            return
        active = bool(self.s and self.db.current(self.s))
        deployed = bool(self.s and distribution.is_deployment(self.db,self.s))
        self.workflow_model.setText(self.model_info.text() + (" · 배포용 (자동 보정 전용)" if deployed else ""))
        can = self.workflow_ready and bool(self.workflow_paths) and not self.job
        if self.workflow_mode == "predict":
            can = can and active
            if not active:
                self.workflow_status.setText("먼저 다른 예식 두 팀 이상으로 스타일을 학습하거나 배포용 AI를 가져오세요.")
        else:
            can = can and not deployed and bool(self.workflow_session.text().strip())
            if deployed:
                self.workflow_status.setText("배포 모델은 자동 보정 전용입니다. 추가 학습은 전체 학습 데이터 백업을 복원하세요.")
        self.workflow_start.setEnabled(bool(can))

    def pick_workflow_folder(self):
        d = W.QFileDialog.getExistingDirectory(self, "작업할 사진 폴더")
        if not d:
            return
        p = Path(d)
        if not p.name or p.parent == p:
            return self.info("디스크 전체가 아닌 예식 폴더를 선택하세요.")
        self.workflow_path = p
        self.workflow_folder.setText(str(p))
        if self.workflow_mode != "predict":
            self.workflow_session.setText(p.name)
        self.rescan_workflow()

    def rescan_workflow(self, *_):
        if not self.workflow_path or self.job:
            return
        self.workflow_ready = False
        self.workflow_paths = []
        path, mode = self.workflow_path, self.workflow_mode
        recursive = self.workflow_recursive.isChecked()
        self.workflow_count.setText("확인 중…")
        self.run(lambda j: self.workflow_scan(j, path, recursive, mode), self.workflow_scanned, "scan")

    def workflow_scan(self, job, path, recursive, mode):
        paths = list(xmp.scan(path, recursive, job.check, xmp.RAW))
        if mode == "predict":
            return paths, len(paths)
        indexes = {}
        pairs = []
        for i, p in enumerate(paths, 1):
            job.check()
            try:
                side = xmp.sidecar(p, indexes)
                if side.is_file() and xmp.values(xmp.read(side)).keys() & set(xmp.FIELDS):
                    pairs.append(p)
            except (OSError, ValueError):
                pass
            job.tick("RAW + XMP 확인", i, len(paths))
        return pairs, len(paths)

    def workflow_scanned(self, result):
        self.workflow_paths, total = result
        self.workflow_ready = True
        if self.workflow_mode == "predict":
            self.workflow_count.setText(f"RAW 사진 {len(self.workflow_paths)}장")
        else:
            self.workflow_count.setText(f"학습 후보 {len(self.workflow_paths)}장 / RAW {total}장")
        self.workflow_status.setText("사진 확인 완료" if self.workflow_paths else "지원되는 사진 또는 보정 XMP가 없습니다.")
        self.refresh_workflow()

    def start_workflow(self):
        if self.job or not self.workflow_paths or not self.workflow_start.isEnabled():
            return
        paths = list(self.workflow_paths)
        if self.workflow_mode == "predict":
            self.folder = self.workflow_path
            self.recent("최근 작업 폴더", self.folder)
            self.selected_folder.setText(str(self.folder))
            self.show_work()
            self.sidebar.hide()
            self.details.hide()
            self.populate(paths, warm_thumbs=False)
            self.predict()
        else:
            self.recent("학습 폴더", self.workflow_path)
            self.collect(paths, self.workflow_mode)

    def data_actions(self):
        if self.job:
            return
        self.sync_style_lists()
        self.pages.setCurrentWidget(self.manage_page)
        self.toolbar.hide()

    def export_model(self):
        if not self.db.current(self.s):
            return self.info("먼저 보정 스타일을 학습하세요.")
        p, _ = W.QFileDialog.getSaveFileName(self, "배포용 AI 모델 내보내기", "GangnamSnap.lraimodel", "*.lraimodel")
        if p:
            try:
                path = Path(p)
                if path.suffix.lower() != distribution.EXT:
                    path = path.with_suffix(distribution.EXT)
                distribution.export(self.db, self.s, path)
                self.info("배포용 모델 저장 완료. 고객 사진과 학습 자료는 포함하지 않습니다.")
            except Exception as e:
                self.info(e)

    def import_model(self):
        p, _ = W.QFileDialog.getOpenFileName(self, "배포용 AI 가져오기", "", "*.lraimodel")
        if p:
            try:
                self.reload(distribution.install(self.db, Path(p)))
                self.info("AI 모델 가져오기 완료. 바로 자동 보정할 수 있습니다.")
            except Exception as e:
                self.info(e)

    def folder_selected(self, current, previous):
        if not hasattr(self, "selected_folder"):
            return
        path = self.fs.filePath(current)
        self.selected_folder.setText(path or "폴더를 선택하세요")

    def select_recent(self, path):
        ix = self.fs.index(str(path))
        if ix.isValid():
            self.tree.setCurrentIndex(ix)
            self.tree.scrollTo(ix)

    def open_selected(self):
        ix = self.tree.currentIndex()
        if ix.isValid():
            self.load(Path(self.fs.filePath(ix)))
        else:
            self.info("먼저 사진이 있는 폴더를 선택하세요.")

    @property
    def s(self):
        return self.brand.currentData()

    @property
    def current(self):
        n = self.strip.currentRow()
        return self.paths[n] if 0 <= n < len(self.paths) else None

    def info(self, text):
        W.QMessageBox.information(self, APP_NAME, str(text))

    def monitor(self):
        self.usage.setText(
            f"학습 {self.hw.train}  ·  추론 {self.hw.infer} {self.hw.names.get(self.hw.infer, '')}   RAM {psutil.virtual_memory().percent}%  {self.stats}"
        )
        if os.name == "nt" and not self.sensor:
            self.sensor = jobs.Job(lambda j: sensors())
            self.sensor.finished.connect(self.read_sensors)
            self.sensor.start()

    def read_sensors(self):
        v = self.sensor.value or {}
        if v.get("Load") is not None:
            self.stats = f"GPU 최대 엔진 {v['Load']}% · 전용 {(v.get('Memory') or 0) / GB:.1f} GB"
        self.sensor = None

    def recent(self, key, path=None):
        data = self.db.get("pref", key, [])
        if path:
            data = [str(path)] + [d for d in data if d != str(path)][:6]
            self.db.put("pref", key, data)
        self.lists[key].clear()
        self.lists[key].addItems(data)

    def reload(self, s=None):
        self.brand.blockSignals(True)
        self.brand.clear()
        for i, name in self.db.styles().items():
            self.brand.addItem(name, i)
        self.brand.setCurrentIndex(max(0, self.brand.findData(s)))
        self.brand.blockSignals(False)
        self.style_changed()
        self.sync_style_lists()

    def style_changed(self):
        if self.s is not None:
            self.db.put("pref","selected-style", self.s)
        self.reset()

    def reset(self):
        self.results.clear()
        for p, item in self.items.items():
            item.setText(p.name)
            item.setData(Qt.CheckStateRole, None)
        v = self.db.current(self.s)
        self.model_info.setText(
            f"학습 자료 {len(self.db.rows(self.s))}장 · "
            + (f"모델 v{v}" if v else "활성 모델 없음")
        )
        self.draw()
        self.refresh_save_selection()
        self.refresh_workflow()

    def busy(self, on):
        self.selection_locked = on and getattr(self, "active_kind", "") != "thumb"
        self.strip.save_selection_enabled = not self.selection_locked
        self.refresh_save_selection()
        for w in (self.toolbar, self.menuBar(), self.options, self.retry,
                  self.brand, self.manage_button, self.versions_button):
            w.setDisabled(on)
        # Allow explicit selection of a replacement folder during scans/thumbnails.
        self.sidebar.setDisabled(on and self.active_kind not in ("scan", "thumb"))
        for w in (self.pause, self.stop):
            w.setEnabled(on)
        self.pause.setText("일시정지")
        if hasattr(self, "workflow_page"):
            for w in (self.workflow_pick, self.workflow_recursive, self.workflow_brand,
                      self.workflow_session, self.new_style_button):
                w.setEnabled(not on)
            self.workflow_cancel.setEnabled(on)
            self.refresh_workflow()
        if hasattr(self,"manage_page"):
            for w in self.manage_page.findChildren(W.QPushButton):
                w.setEnabled(not on)
            self.manage_brand.setEnabled(not on)

    def run(self, task, done=None, kind=""):
        if self.job:
            return
        if kind not in ("train", "thumb"):
            self.kind = kind
        self.active_kind = kind
        if kind not in ("train", "thumb"):
            self.errors = {}
        self.done = done
        self.started = time.monotonic()
        self.busy(True)
        if kind not in ("scan", "thumb", "predict", "save", "feedback", "learn", "train"):
            self.pause.setEnabled(False)
            self.stop.setEnabled(False)
        self.status.setText("작업 준비 중")
        self.workflow_status.setText("작업 준비 중")
        self.workflow_start.setEnabled(False)
        self.job = jobs.Job(task)
        self.job.progress.connect(self.tick)
        self.job.result.connect(self.result)
        self.job.thumb.connect(self.thumbnail)
        self.job.finished.connect(self.complete)
        self.job.start()

    def tick(self, name, n, total):
        self.progress.setRange(0, total)
        self.progress.setValue(n)
        self.workflow_progress.setRange(0,total)
        self.workflow_progress.setValue(n)
        speed = n / max(time.monotonic() - self.started, 0.001)
        self.status.setText(
            f"{name}   전체 {total}   진행 {n}   남음 {total - n}   {speed:.1f}/초   오류 {len(self.job.failed)}"
        )
        self.workflow_status.setText(self.status.text())
        self.manage_status.setText(self.status.text())

    def complete(self):
        j = self.job
        finished_kind = self.active_kind
        if finished_kind not in ("train", "thumb"):
            self.errors = j.failed
        self.job = None
        self.busy(False)
        self.monitor()
        self.status.setText(
            ("취소됨" if j.cancelled else "작업 종료")
            + f"   전체 {len(self.paths)}   예측 {len(self.results)}   오류 {len(self.errors)}   {time.monotonic() - self.started:.1f}초"
        )
        self.workflow_status.setText("취소됨" if j.cancelled else ("오류: " + j.error if j.error else "작업 완료"))
        self.manage_status.setText(self.workflow_status.text())
        if self.pending_load:
            request = self.pending_load
            self.pending_load = None
            self.load(*request)
            return
        if finished_kind == "thumb" and j.cancelled:
            self.thumbnail_cancelled = True
        if j.error:
            self.info(j.error)
        elif not j.cancelled and self.done:
            self.done(j.value)
        if not self.job and not self.thumbnail_cancelled:
            self.schedule_thumbs()

    def show_errors(self):
        errors = self.job.failed if self.job else self.errors
        if not errors:
            return self.info("오류 없음")
        dialog = W.QDialog(self)
        dialog.setWindowTitle(f"오류 보기 · {len(errors)}장")
        dialog.resize(820, 540)
        layout = W.QVBoxLayout(dialog)
        report = W.QPlainTextEdit()
        report.setReadOnly(True)
        report.setPlainText("\n\n".join(f"{p}\n{e}" for p, e in errors.items()))
        layout.addWidget(report)
        row(layout, button("전체 복사", lambda: W.QApplication.clipboard().setText(report.toPlainText())),
            button("닫기", dialog.accept))
        dialog.exec()

    def retry_failed(self):
        paths = list(self.errors)
        if not paths:
            return self.info("실패한 사진 없음")
        if self.kind == "predict":
            self.predict(paths)
        elif self.kind == "save":
            self.save(paths)
        elif self.kind in ("learn", "feedback"):
            self.collect(paths, self.kind)
        else:
            self.thumbnail_cancelled = False
            self.thumb_attempted.difference_update(paths)
            self.thumbs(paths)

    def toggle(self):
        if self.job.gate.is_set():
            self.job.gate.clear()
            self.pause.setText("재개")
        else:
            self.job.gate.set()
            self.pause.setText("일시정지")

    def choose(self):
        self.open_workflow("predict")

    def load(self, path, recursive=None, filter_index=None):
        path = Path(path)
        if not path.name or path.parent == path:
            return self.info("디스크 전체는 불러올 수 없습니다. 사진이 있는 하위 폴더를 선택하세요.")
        if recursive is None:
            recursive = self.recursive.isChecked()
        if filter_index is None:
            filter_index = self.file_filter.currentIndex()
        if self.job:
            if self.active_kind in ("scan", "thumb"):
                self.pending_load = (path, recursive, filter_index)
                self.job.cancel()
            return
        self.show_work()
        self.thumb_timer.stop()
        self.thumbnail_cancelled = False
        self.folder = path
        self.populate([])
        self.selected_folder.setText(str(path))
        self.recent("최근 작업 폴더", path)
        extensions = [None, xmp.RAW | {".dng"}, {".jpg", ".jpeg"}][filter_index]
        self.run(lambda j: list(xmp.scan(path, recursive, j.check, extensions)), self.populate, "scan")

    def populate(self, paths, warm_thumbs=True):
        self.strip.blockSignals(True)
        self.strip.clear()
        self.pending = None
        self.exif.clear()
        self.scene.clear()
        self.items = {}
        self.results.clear()
        self.paths = paths
        self.cache.clear()
        self.thumb_attempted.clear()
        self.draw()
        self.title.setText(f"사진 {len(paths)}장 · {self.folder}")
        self.strip.setUpdatesEnabled(False)
        for p in paths:
            item = W.QListWidgetItem(p.name, self.strip)
            item.setToolTip(str(p))
            self.items[p] = item
        self.strip.setUpdatesEnabled(True)
        self.strip.blockSignals(False)
        self.refresh_save_selection()
        if paths:
            self.strip.setCurrentRow(0)
            if warm_thumbs:
                self.visible_thumbs()

    def resize_strip(self, index):
        self.strip.set_thumbnail_size(index)
        self.schedule_thumbs()

    def sync_current_save(self, *_):
        item = self.strip.currentItem()
        eligible = bool(item and self.results.get(self.current, {}).get("edits")
                        and item.data(Qt.CheckStateRole) is not None)
        enabled = eligible and not self.selection_locked
        self.current_save.blockSignals(True)
        self.current_save.setEnabled(enabled)
        self.current_save.setChecked(eligible and item.checkState() == Qt.Checked)
        self.current_save.blockSignals(False)

    def toggle_current_save(self, checked):
        item = self.strip.currentItem()
        if not self.selection_locked and item and self.results.get(self.current, {}).get("edits") and item.data(Qt.CheckStateRole) is not None:
            item.setCheckState(Qt.Checked if checked else Qt.Unchecked)

    def eligible_save(self):
        return [(p, r, self.items[p]) for p, r in self.results.items()
                if p in self.items and r.get("edits")
                and self.items[p].data(Qt.CheckStateRole) is not None]

    def selection_changed(self, *_):
        self.sync_current_save()
        # Prediction and thumbnail results arrive in bursts. Coalesce bulk counts.
        if not self.selection_timer.isActive():
            self.selection_timer.start()

    def refresh_save_selection(self):
        eligible = self.eligible_save()
        selected = sum(item.checkState() == Qt.Checked for _, _, item in eligible)
        review = sum(bool(r.get("review")) for _, r, _ in eligible)
        self.save_count.setText(f"저장 선택 {selected:,}장 / 가능 {len(eligible):,}장 · 확인 필요 {review:,}장")
        allowed = bool(eligible) and not self.selection_locked
        self.select_all_save.setEnabled(allowed)
        self.select_shortcut.setEnabled(allowed)
        self.select_recommended.setEnabled(allowed)
        self.clear_save.setEnabled(allowed and selected > 0)
        self.sync_current_save()

    def select_save(self, mode):
        if self.selection_locked:
            return
        self.strip.blockSignals(True)
        self.strip.setUpdatesEnabled(False)
        try:
            for _, result, item in self.eligible_save():
                checked = mode == "all" or (mode == "recommended" and not result.get("review"))
                item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        finally:
            self.strip.setUpdatesEnabled(True)
            self.strip.blockSignals(False)
        self.strip.viewport().update()
        self.refresh_save_selection()

    def schedule_thumbs(self, *_):
        if self.pages.currentIndex() == 0 and self.paths and not self.thumbnail_cancelled:
            self.thumb_timer.start()

    def visible_thumbs(self):
        if self.pages.currentIndex() != 0 or self.job or not self.paths or self.thumbnail_cancelled:
            return
        first = self.strip.first_visible_row()
        count = max(1, self.strip.viewport().width() // max(1, self.strip.gridSize().width()) + 2)
        start, end = max(0, first - 3), min(len(self.paths), first + count + 3)
        paths = [p for p in self.paths[start:end] if p not in self.thumb_attempted]
        if paths:
            self.thumbs(paths)

    def thumbs(self, paths):
        self.thumb_attempted.update(paths)
        self.run(
            lambda j: jobs.thumbnails(
                j, paths, min(self.hw.plan["workers"], 4), self.hw.plan["cache"] / 2
            ),
            kind="thumb",
        )

    def thumbnail(self, path, img, label):
        item = self.items.get(path)
        if item is None:
            return
        item.setIcon(G.QIcon(pixmap(img)))
        item.setToolTip(str(path) + "\n" + label)

    def navigate(self, step):
        self.strip.setCurrentRow(
            max(0, min(len(self.paths) - 1, self.strip.currentRow() + step))
        )

    def preview(self):
        self.pending = self.current
        self.schedule_thumbs()
        self.scene.clear()
        self.exif.clear()
        self.draw()
        if self.pending and not self.viewer:
            self.start_preview()

    def start_preview(self):
        path = self.pending
        self.pending = None
        if path in self.cache:
            return self.draw()
        self.title.setText("불러오는 중…")
        self.viewer = jobs.Job(
            lambda j: (path, photos.decode(path, 1600, True), photos.metadata(path))
        )
        self.viewer.finished.connect(self.preview_done)
        self.viewer.start()

    def preview_done(self):
        if self.viewer.error:
            if self.current:
                self.title.setText(self.viewer.error)
        else:
            p, img, m = self.viewer.value
            self.cache[p] = (img, m)
            while len(self.cache) > max(1, self.hw.plan["cache"] // 18):
                self.cache.popitem(last=False)
            self.draw()
        self.viewer = None
        if self.pending:
            self.start_preview()

    def fit(self):
        self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)

    def draw(self):
        self.sync_current_save()
        path = self.current
        result = self.results.get(path, {})
        edits = result.get("edits", {})
        for k, w in zip(xmp.FIELDS, self.fields):
            w.setText(
                f"{result.get('before', {}).get(k, '—')} → {edits.get(k, '유지')}"
            )
        self.review.setText(" · ".join(result.get("review", [])))
        if path not in self.cache:
            return
        (rgb, _, label), m = self.cache[path]
        self.title.setText(path.name + "   /   " + label)
        self.exif.setText(
            f"{m['camera']}   ISO {m['iso'] or '—'}\nf/{m['aperture'] or '—'}   {m['speed'] or '—'} s"
        )
        self.scene.clear()
        self.scene.addPixmap(
            pixmap(
                photos.simulate(rgb, edits)
                if self.compare.isChecked() and edits
                else rgb
            )
        )
        self.scene.setSceneRect(self.scene.itemsBoundingRect())
        self.fit()

    def result(self, r):
        if isinstance(r, Path):
            self.items[r].setText("저장됨 · " + r.name)
            self.items[r].setData(Qt.CheckStateRole, None)
            self.results.pop(r, None)
            self.selection_changed()
            if r == self.current:
                self.draw()
            return
        p = r["path"]
        self.results[p] = r
        item = self.items[p]
        item.setText(("확인 · " if r["review"] else "") + p.name)
        if r["edits"]:
            item.setCheckState(Qt.Unchecked if r["review"] else Qt.Checked)
        else:
            item.setData(Qt.CheckStateRole, None)
        self.selection_changed()
        if p == self.current:
            self.draw()

    def predict(self, paths=None):
        if not self.db.current(self.s):
            return self.info("보정 스타일 학습으로 두 세션 이상 등록하세요.")
        if not self.paths:
            return self.info("먼저 작업할 RAW 사진 폴더를 불러오세요.")
        if not paths:
            self.reset()
        self.collect(paths or self.paths, "predict")

    def learn(self):
        self.open_workflow("learn")

    def feedback(self):
        if not self.paths:
            return self.info("수정한 RAW와 XMP가 있는 폴더를 먼저 선택하세요.")
        self.collect(self.paths, "feedback")

    def collect(self, paths, kind):
        s = self.s
        self.run(
            lambda j: jobs.collect(j, paths, self.db, self.hw, s, kind),
            (lambda rows: self.enroll(rows, kind)) if kind != "predict" else None,
            kind,
        )

    def enroll(self, rows, kind):
        if not rows:
            if self.errors:
                raw_errors = sum("RAW 해석 실패" in str(e) or "RAW 엔진" in str(e) for e in self.errors.values())
                msg = (
                    f"학습 가능한 사진 0장 · RAW 해석 실패 {raw_errors}장 · 기타 오류 {len(self.errors) - raw_errors}장.\n"
                    "XMP를 다시 저장하기 전에 오류 보기에서 실패 원인을 확인하세요."
                )
            else:
                msg = "새로 등록할 보정 RAW + XMP가 없습니다. 이미 학습한 사진은 제외됩니다."
            self.workflow_status.setText(msg)
            return self.info(msg)
        if self.errors:
            self.info(f"학습 가능 {len(rows)}장 · 실패 {len(self.errors)}장. 실패한 사진은 제외합니다. 오류 보기에서 확인하세요.")
        if kind == "feedback":
            rows = dlg.approve(self, rows)
        if not rows:
            return
        session, ok = W.QInputDialog.getText(
            self,
            "촬영 세션",
            f"{len(rows)}장 등록 및 재학습 · 같은 예식은 항상 같은 세션명을 입력하세요.",
            text=self.workflow_session.text() if self.pages.currentWidget() == self.workflow_page else "",
        )
        if not ok or not session.strip():
            return
        for r in rows:
            r.pop("path")
            r["session"] = xmp.digest(session.strip().casefold().encode())
        self.db.add(self.s, rows)
        self.reset()
        if len({r["session"] for r in self.db.rows(self.s)}) < 2:
            self.info("첫 예식 학습 자료가 등록됐습니다. 다른 예식 폴더를 한 개 더 추가하면 AI 학습을 시작합니다.")
            self.workflow_status.setText("첫 예식 등록 완료 · 다른 예식 폴더를 선택하세요.")
            return
        self.retrain()

    def retrain(self):
        if distribution.is_deployment(self.db,self.s):
            return self.info("배포용 AI는 자동 보정 전용입니다. 원래 전체 학습 데이터를 복원해 재학습하세요.")
        self.reset()
        s = self.s
        self.run(lambda j: jobs.retrain(j, self.db, s, self.hw), self.trained, "train")

    def trained(self, m):
        self.reset()
        self.info(
            ("새 모델 활성화" if m["accepted"] else "검증 오차 증가 · 기존 모델 유지")
            + "\n"
            + self.metrics(m)
        )

    def metrics(self, m):
        return (
            f"학습 {m['size']}장 · 검증 {m['validation']}장\n평균 절대 오차\n"
            + "\n".join(f"{k}  {v:.3f}" for k, v in m["mae"].items())
        )

    def save(self, paths=None):
        if self.job:
            return
        rows = [
            self.results[p]
            for p in paths or self.paths
            if p in self.results
            and self.results[p]["edits"]
            and self.items[p].checkState() == Qt.Checked
        ]
        if not rows:
            return self.info(
                "저장할 사진을 ‘전체 선택’, ‘확인 필요 제외’ 또는 썸네일 체크로 선택하세요. 보정값이 없는 사진은 저장할 수 없습니다."
            )
        review_count = sum(bool(r.get("review")) for r in rows)
        review_note = (f"\n확인 필요 사진 {review_count:,}장 포함 · 저장 전 확인하세요." if review_count else "")
        if confirm(
            self,
            f"선택한 {len(rows):,}장의 XMP를 백업 후 저장할까요?{review_note}\n"
            "선택하지 않은 사진과 보정에 실패한 사진은 변경하지 않습니다.\n"
            "Lightroom의 편집 내용을 먼저 파일에 저장하세요.",
        ):
            s = self.s
            self.run(lambda j: jobs.save(j, self.db, s, rows), kind="save")

    def undo(self):
        if confirm(self, "전체 스타일 중 마지막 저장 작업을 되돌릴까요?"):
            self.run(lambda j: self.db.undo(), self.undone)

    def undone(self, r):
        self.reset()
        self.info(f"{r[0]}장 복원\n" + "\n".join(r[1][:10]))

    def adjust(self):
        cfg = dlg.adjust(self, self.db.config(self.s))
        if cfg:
            self.db.configure(self.s, cfg)
            self.reset()

    def settings(self):
        dlg.hardware(self, self.hw)
        self.machine.setValue("backend", self.hw.mode)
        self.monitor()

    def manage(self):
        cmd, ok = W.QInputDialog.getItem(
            self,
            "브랜드 스타일",
            "관리",
            ["생성", "이름 변경", "복제", "삭제", "스타일 백업", "재학습"],
            0,
            False,
        )
        if not ok:
            return
        if cmd == "재학습":
            return self.retrain()
        if cmd == "스타일 백업":
            return self.backup([self.s])
        if cmd == "삭제":
            if confirm(self, "현재 스타일과 학습 자료를 삭제할까요?"):
                self.db.delete(self.s)
                self.reload()
            return
        name, ok = W.QInputDialog.getText(self, cmd, "스타일 이름")
        if not ok or not name.strip():
            return
        s = self.s
        if cmd == "생성":
            s = self.db.create(name)
        elif cmd == "복제":
            with self.db.lock, self.db.db:
                s = self.db.import_style(self.db.export(s), name)
        else:
            self.db.rename(s, name)
        self.reload(s)

    def versions(self):
        versions = self.db.versions(self.s)
        if not versions:
            return self.info("저장된 모델 없음")
        key, ok = W.QInputDialog.getItem(
            self, "모델 이력", "버전 선택", [str(i) for i in versions], 0, False
        )
        if ok and confirm(
            self, self.metrics(versions[int(key)]) + "\n이 버전으로 전환할까요?"
        ):
            self.db.activate(self.s, int(key))
            self.reset()

    def backup(self, ids=None):
        path, _ = W.QFileDialog.getSaveFileName(
            self, "학습 데이터 백업", "", "*.lraibackup"
        )
        if path:
            p = Path(path)
            if p.suffix != ".lraibackup":
                p = Path(path + ".lraibackup")
            raws = (
                self.paths
                if self.paths
                and confirm(
                    self, "열린 폴더의 원본 RAW도 포함할까요? 기본값은 제외입니다."
                )
                else []
            )
            self.run(
                lambda j: self.db.backup(p, ids, raws), lambda _: self.info("백업 완료")
            )

    def restore(self):
        p, _ = W.QFileDialog.getOpenFileName(
            self, "학습 데이터 복원", "", "*.lraibackup"
        )
        if p:
            self.hw = Hardware()
            self.machine.setValue("backend", "자동 선택")
            self.run(lambda j: self.db.restore(Path(p)), lambda _: self.reload())

    def relocate(self):
        d = W.QFileDialog.getExistingDirectory(self, "데이터를 복사할 빈 폴더")
        if not d:
            return
        if any(Path(d).iterdir()) or Path(d).resolve().is_relative_to(
            Path(__file__).resolve().parents[1]
        ):
            return self.info("프로그램 외부의 빈 폴더를 선택하세요.")
        from sqlite3 import connect

        dest = connect(Path(d) / "editor.sqlite")
        try:
            with self.db.lock:
                self.db.db.backup(dest)
        finally:
            dest.close()
        root = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LightroomAIEditor"
        (root / "location.txt").write_text(d, "utf8")
        with self.db.lock:
            self.db.db.close()
        self.db = Store(Path(d))
        self.info("저장 위치 변경 완료 · 기존 복사본 유지")

    def closeEvent(self, event):
        if self.job or self.viewer:
            event.ignore()
            self.status.setText("실행 중인 작업이 끝난 뒤 종료하세요.")
            return
        self.timer.stop()
        self.thumb_timer.stop()
        self.selection_timer.stop()
        if self.sensor:
            self.sensor.wait()
        with self.db.lock:
            self.db.db.close()
        event.accept()

