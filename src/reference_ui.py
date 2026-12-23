"""Reference comparison control panel. No synthetic keyboard or mouse input."""
import os
import time
import shutil
from pathlib import Path

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

from . import jobs, learning, photos, xmp
from .dialogs import button
from .reference import Session, FIELDS

BASE = Path(__file__).resolve().parents[1]
PLUGIN = BASE / "GangnamSnap.lrplugin"
ROOT = BASE / "ReferenceWork"


def escape_pressed():
    if os.name == "nt":
        import ctypes
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)
    return False


class ReferenceDialog(W.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.host = parent
        self.session = self.worker = self.raw_folder = None
        self.next_beat = self.next_poll = 0
        self.stopping = None
        self.setWindowTitle("강남스냅 · 기준 사진 보정")
        self.resize(1050, 735)
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(24,20,24,20)
        layout.setSpacing(12)
        heading = W.QLabel("기준 사진 보정")
        heading.setStyleSheet("font-size:24px; font-weight:bold; color:#a9daca")
        layout.addWidget(heading)
        text = W.QLabel(
            "처음 한 번만  ·  Lightroom Classic의 파일 → 플러그인 관리자 → 추가에서 아래 경로를 붙여넣으세요.\n"
            "연결 대기를 누르고 Lightroom 라이브러리에서 기준 사진을 먼저 클릭한 뒤 Ctrl을 누른 채 대상 원본 1~30장을 선택하세요.\n"
            "라이브러리 → 플러그인 추가 기능 → 강남스냅 · 기준 사진 보정을 실행하고 이 창에서 기준 사진을 확인하세요.")
        text.setWordWrap(True)
        layout.addWidget(text)
        line = W.QHBoxLayout()
        self.location = W.QLineEdit(str(PLUGIN))
        self.location.setReadOnly(True)
        line.addWidget(self.location)
        line.addWidget(button("경로 복사", self.copy_path))
        line.addWidget(button("폴더 열기", lambda: G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(BASE)))))
        layout.addLayout(line)
        line = W.QHBoxLayout()
        self.strength = W.QComboBox()
        self.strength.addItems(["강도 50%", "강도 75%", "강도 100%"])
        self.strength.setCurrentIndex(1)
        self.exposure = W.QCheckBox("노출도 조정 (최대 ±0.30 EV)")
        self.optics = W.QCheckBox("색수차·프로필 교정")
        self.optics.setChecked(True)
        self.noise = W.QCheckBox("일반 노이즈 감소")
        self.noise.setChecked(True)
        self.model = W.QCheckBox("개인 AI 참고")
        self.model.setEnabled(bool(parent.db.current(parent.s)))
        self.model.setToolTip("선택한 RAW 폴더의 일치하는 원본에만 현재 스타일의 예측을 일부 반영합니다.")
        self.raw_pick = button("RAW 폴더 지정", self.pick_folder)
        self.raw_pick.setEnabled(False)
        self.model.toggled.connect(self.raw_pick.setEnabled)
        for w in (self.strength,self.exposure,self.optics,self.noise,self.model,self.raw_pick):
            line.addWidget(w)
        line.addStretch()
        layout.addLayout(line)
        self.style_name = W.QLabel("현재 스타일 · "+parent.brand.currentText()+"   |   선택한 사진에 직접 적용 · 보정 전 스냅샷 생성")
        self.style_name.setWordWrap(True)
        layout.addWidget(self.style_name)
        grid = W.QGridLayout()
        self.images, self.labels, self.pix = [], [], [None,None]
        for col, name in enumerate(["기준 사진", "Lightroom 결과"]):
            label = W.QLabel(name)
            image = W.QLabel(name+" 대기 중")
            image.setAlignment(C.Qt.AlignCenter)
            image.setMinimumSize(180,160)
            image.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Ignored)
            image.setStyleSheet("background:#121417;color:#b6c2bd;border-radius:6px")
            grid.addWidget(label,0,col)
            grid.addWidget(image,1,col)
            self.images.append(image)
            self.labels.append(label)
        layout.addLayout(grid,1)
        self.status = W.QLabel("Lightroom Classic 12 이상 · 비슷한 조명의 사진으로 먼저 시험하세요.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.progress = W.QProgressBar()
        self.progress.setRange(0,1)
        self.progress.setValue(0)
        layout.addWidget(self.progress)
        line = W.QHBoxLayout()
        self.arm = button("Lightroom 연결 대기",self.start)
        self.go = button("보정 시작",self.approve)
        self.go.setObjectName("primary")
        self.hold = button("일시정지",self.pause)
        self.cancel = button("중단 (Esc)",self.stop)
        self.back = button("닫기",self.reject)
        for w in (self.arm,self.go,self.hold,self.cancel,self.back):
            line.addWidget(w)
        layout.addLayout(line)
        self.timer = C.QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self.tick)
        self.controls(False)

    def controls(self, running):
        for w in (self.arm,self.strength,self.exposure,self.optics,self.noise,self.back):
            w.setDisabled(running)
        self.model.setEnabled(not running and bool(self.host.db.current(self.host.s)))
        self.raw_pick.setEnabled(not running and self.model.isChecked())
        self.go.setEnabled(False)
        self.hold.setEnabled(False)
        self.hold.setText("일시정지")
        self.cancel.setEnabled(running)

    def copy_path(self):
        W.QApplication.clipboard().setText(str(PLUGIN))
        self.status.setText("플러그인 경로를 복사했습니다.")

    def pick_folder(self):
        chosen = W.QFileDialog.getExistingDirectory(self, "선택한 사진의 RAW 폴더")
        if chosen:
            self.raw_folder = Path(chosen).resolve()
            self.style_name.setText(self.host.brand.currentText()+" · "+str(self.raw_folder))

    def model_hint(self, source, current):
        if not source.is_file() or source.stat().st_size > 4096:
            return
        try:
            raw = Path(source.read_text("utf8"))
            if (not raw.is_absolute() or raw.drive.startswith("\\\\")
                    or raw.suffix.lower() not in xmp.RAW or raw.parent != self.raw_folder
                    or raw.resolve().parent != self.raw_folder or not raw.is_file()):
                return
            before = dict(zip(FIELDS,current))
            row = dict(photos.analyze(raw), before=before)
            return next(learning.propose([row],self.model_data,self.settings,self.host.hw))["edits"]
        except Exception:
            return None  # The independent render-based comparison stays available.

    def start(self):
        if not (PLUGIN/"Match.lua").is_file():
            return self.status.setText("플러그인 파일이 없습니다. 설치 파일을 다시 실행하세요.")
        if self.model.isChecked() and not self.raw_folder:
            return self.status.setText("개인 AI를 사용하려면 먼저 촬영 RAW 폴더를 지정하세요.")
        try:
            if self.model.isChecked():
                db,s = self.host.db,self.host.s
                self.model_data = db.versions(s)[db.current(s)]
                self.settings = db.config(s)
            ROOT.mkdir(exist_ok=True)
            for old in ROOT.iterdir():
                if len(old.name)==32 and all(c in "0123456789abcdef" for c in old.name) and not old.is_symlink():
                    if (old/"end").is_dir() or ((old/"stop").exists() and time.time()-old.stat().st_mtime>86400):
                        shutil.rmtree(old,ignore_errors=True)
            self.session = Session(ROOT,(.5,.75,1.)[self.strength.currentIndex()],
                                   self.exposure.isChecked(), self.model_hint if self.model.isChecked() else None,
                                   self.optics.isChecked(), self.noise.isChecked())
        except Exception as e:
            return self.status.setText("시작할 수 없습니다 · "+str(e))
        self.controls(True)
        self.stopping = None
        self.used = 0
        self.go.setText("보정 시작")
        self.progress.setValue(0)
        self.pix = [None,None]
        for i,name in enumerate(["기준 사진","Lightroom 결과"]):
            self.labels[i].setText(name)
            self.images[i].setText(name+" 대기 중")
        self.status.setText("연결 대기 중 · Lightroom의 라이브러리 메뉴에서 강남스냅 플러그인을 실행하세요.")
        self.timer.start()

    def approve(self):
        try:
            self.session.approve()
            self.go.setEnabled(False)
            self.hold.setEnabled(True)
            self.status.setText("선택한 사진에 직접 보정 중입니다. Lightroom에서 선택이나 설정을 바꾸지 마세요.")
        except Exception as e:
            self.stop(str(e))

    def pause(self):
        try:
            self.session.pause(not self.session.paused)
            self.hold.setText("재개" if self.session.paused else "일시정지")
            self.status.setText("일시정지 요청 · 진행 중인 렌더링 후 대기합니다." if self.session.paused else "보정 재개")
        except Exception as e:
            self.stop(str(e))

    def stop(self, reason="중단 요청 · 이미 적용한 보정은 유지됩니다."):
        if not self.session or self.stopping is not None:
            return
        self.stopping = time.monotonic()
        try:
            self.session.stop()
        except OSError as e:
            reason = str(e)
        self.go.setEnabled(False)
        self.hold.setEnabled(False)
        self.cancel.setEnabled(False)
        self.status.setText(reason)

    def reject(self):
        if self.session:
            self.stop()
        else:
            super().reject()

    def closeEvent(self, event):
        if self.session:
            self.stop()
            event.ignore()
        else:
            super().closeEvent(event)

    def finish(self):
        self.timer.stop()
        try:
            self.session.close()
        except OSError as e:
            self.status.setText("작업 종료 · 임시 파일 정리 확인 필요 · "+str(e))
        self.session = None
        self.controls(False)

    def tick(self):
        now = time.monotonic()
        s = self.session
        if not s:
            return
        try:
            if escape_pressed():
                self.stop()
            if self.stopping is not None:
                if not self.worker and ((s.path/"end").exists() or not (s.path/"busy").exists() or now-self.stopping>5):
                    self.finish()
                return
            if now >= self.next_beat:
                s.heartbeat()
                self.next_beat = now+1
            if self.worker or now < self.next_poll or s.paused:
                return
            self.next_poll = now+.35
            if not (s.path/"busy").exists():
                return
            if not (s.path/"end").exists():
                self.progress.setValue(len(list(s.path.glob("done_*"))))
                if s.ref is not None and not s.approved:
                    return
                if s.ref is None and not (s.path/"reference_ready").exists():
                    self.status.setText("연결됨 · Lightroom에서 기준 사진을 렌더링하고 있습니다.")
                    return
                i,k = s.expected
                if s.ref is not None and not any(p.name.split("_")[3:4]==[str(k)] for p in s.path.glob(f"ready_{i}_*")):
                    return
            self.worker = jobs.Job(lambda j: s.poll())
            self.worker.finished.connect(self.result)
            self.worker.start()
        except Exception as e:
            self.stop(str(e))

    def result(self):
        worker,self.worker = self.worker,None
        if self.stopping is not None:
            return
        if worker.error:
            return self.stop(worker.error)
        result = worker.value
        if not result:
            return
        try:
            if result[0]=="end":
                count = len(list(self.session.path.glob("done_*")))
                self.progress.setValue(count)
                note = f" · 개인 AI 참고 {self.used}장" if self.model.isChecked() else ""
                missing = (self.session.path/"settings_incomplete").exists()
                self.status.setText((f"완료 · 선택한 사진 {count}장{note} · Lightroom에서 결과를 확인하세요."
                                     if result[1] else f"중단 · {count}장 완료 · Lightroom의 오류 안내를 확인하세요."))
                if missing:
                    self.status.setText(self.status.text()+" · 일부 기준 설정을 읽지 못했습니다. 렌즈·노이즈 항목을 확인하세요.")
                self.finish()
                return
            kind,im,name,*meta = result
            col = int(kind=="frame")
            q = G.QImage(im.tobytes(),im.width,im.height,im.width*3,G.QImage.Format_RGB888).copy()
            self.pix[col] = G.QPixmap.fromImage(q)
            self.fit()
            if not col:
                n = int(next(self.session.path.glob("count_*")).name.split("_")[1])
                self.progress.setRange(0,n)
                self.labels[0].setText("기준 · "+name)
                self.go.setText(f"{n}장 보정 시작")
                self.go.setEnabled(True)
                self.status.setText("기준 사진과 작업 장수를 확인하세요. 선택한 사진에 직접 적용하며 보정 전 스냅샷을 만듭니다.")
            else:
                i,n,k,final,best,wb,prior = meta
                self.used += int(prior)
                self.labels[1].setText("작업 · "+name)
                message = (f"비교 완료 · {best}차 결과 선택" if best else "처음 값 유지") if final else f"{k+1}차 조정 중"
                if not wb:
                    message += " · 색온도 비교 보류"
                if self.model.isChecked():
                    message += f" · 개인 AI 참고 {self.used}장"
                self.status.setText(f"{i} / {n}장 · "+message)
        except Exception as e:
            self.stop(str(e))

    def fit(self):
        for widget,pix in zip(self.images,self.pix):
            if pix:
                widget.setPixmap(pix.scaled(widget.size(),C.Qt.KeepAspectRatio,C.Qt.SmoothTransformation))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"images"):
            self.fit()
