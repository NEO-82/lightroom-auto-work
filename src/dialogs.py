from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt

from .xmp import FIELDS, LIMITS

LABELS = [
    "색온도",
    "색조",
    "하이라이트",
    "어두운 영역",
    "노출 EV",
    "대비",
    "흰색 계열",
    "검정 계열",
    "생동감",
    "채도",
]


def button(name, fn):
    b = W.QPushButton(name)
    b.clicked.connect(lambda: fn())
    return b


def confirm(parent, text):
    return (
        W.QMessageBox.question(
            parent, "확인", text, W.QMessageBox.Yes | W.QMessageBox.No, W.QMessageBox.No
        )
        == W.QMessageBox.Yes
    )


def dialog(parent, title):
    d = W.QDialog(parent)
    d.setWindowTitle(title)
    layout = W.QVBoxLayout(d)
    return d, layout


def finish(d, layout):
    btn = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
    btn.accepted.connect(d.accept)
    btn.rejected.connect(d.reject)
    layout.addWidget(btn)
    return d.exec()


def adjust(parent, config):
    d, layout = dialog(parent, "보정값 보호 설정")
    layout.addWidget(
        W.QLabel(
            "체크를 해제하면 기존 값을 보호합니다. 색온도·색조 변경 시 WB는 Custom으로 저장됩니다."
        )
    )
    grid = W.QGridLayout()
    layout.addLayout(grid)
    for i, t in enumerate(["항목", "강도 (%)", "최소", "최대"]):
        grid.addWidget(W.QLabel(t), 0, i)
    widgets = []
    for i, k in enumerate(FIELDS, 1):
        enabled, power, a, b = config[k]
        check = W.QCheckBox(LABELS[i - 1])
        check.setChecked(enabled)
        row = [check]
        for n, val in enumerate((100 * power, a, b)):
            sb = W.QDoubleSpinBox()
            sb.setDecimals(2 if k == "Exposure2012" and n else 0)
            sb.setRange(*(LIMITS[k] if n else (0, 100)))
            sb.setSingleStep(0.05 if sb.decimals() else 1)
            sb.setValue(val)
            row.append(sb)
        for j, w in enumerate(row):
            grid.addWidget(w, i, j)
        widgets.append(row)
    if finish(d, layout):
        return {
            k: [c.isChecked(), p.value() / 100, a.value(), b.value()]
            for k, (c, p, a, b) in zip(FIELDS, widgets)
        }


def approve(parent, rows):
    d, l = dialog(parent, "현재 보정값 학습하기")
    d.resize(850, 490)
    l.addWidget(
        W.QLabel(
            "작가가 확인한 사진만 선택하세요. 변경이 없는 사진도 직접 선택하면 학습합니다."
        )
    )
    table = W.QTableWidget(len(rows), 2)
    table.setHorizontalHeaderLabels(["승인 · 파일", "AI → 작가 수정"])
    table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
    table.setColumnWidth(0, 260)
    table.horizontalHeader().setStretchLastSection(True)
    l.addWidget(table)
    for i, r in enumerate(rows):
        f = W.QTableWidgetItem(r["path"].name)
        f.setCheckState(Qt.Unchecked)
        f.setToolTip(str(r["path"]))
        table.setItem(i, 0, f)
        a, b = r["ai"], r["y"]
        diff = ", ".join(
            f"{k} {a.get(k, '—')} → {b.get(k, '—')}"
            for k in (*FIELDS, "WhiteBalance")
            if a.get(k) != b.get(k)
        )
        item = W.QTableWidgetItem(diff or "변경 없음")
        item.setToolTip(diff)
        table.setItem(i, 1, item)
    if finish(d, l):
        return [
            r for i, r in enumerate(rows) if table.item(i, 0).checkState() == Qt.Checked
        ]
    return []


def hardware(parent, hw):
    d, l = dialog(parent, "하드웨어 가속 설정")
    combo = W.QComboBox()
    modes = ["자동 선택", "CPU"] + sorted(
        set(hw.training) | set(hw.inference) - {"CPU"}
    )
    modes = list(dict.fromkeys(modes))
    for prefix in ["CUDA", "ROCm", "DML"]:
        if not any(k.startswith(prefix) for k in modes):
            modes.append(prefix)
    labels = {
        "CPU": "CPU 전용",
        "CUDA": "NVIDIA CUDA",
        "ROCm": "AMD ROCm",
        "DML": "범용 GPU 가속 (DirectML)",
    }
    for i, key in enumerate(modes):
        prefix, _, idx = key.partition(":")
        combo.addItem(
            labels.get(prefix, key)
            + (" · " + idx if idx else "")
            + " "
            + hw.names.get(key, "")
        )
        if key in ["CUDA", "ROCm", "DML"]:
            combo.model().item(i).setEnabled(False)
    combo.setCurrentIndex(modes.index(hw.mode))
    l.addWidget(combo)
    box = W.QPlainTextEdit(hw.report())
    box.setReadOnly(True)
    l.addWidget(box)
    l.addWidget(
        W.QLabel(
            "GPU 연산 실패 시 CPU로 전환합니다. 그래픽 드라이버는 제조사에서 업데이트하세요."
        )
    )
    d.resize(600, 460)
    if finish(d, l):
        hw.select(modes[combo.currentIndex()])
