import hashlib
import os
import shutil
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from src import hardware, jobs, photos, xmp
from src.learning import propose
from src.store import Store


def test_pause_resume_cancel():
    j = jobs.Job(lambda job: job.tick("대기", 1, 2))
    j.gate.clear()
    j.start()
    assert not j.wait(30)
    j.gate.set()
    assert j.wait(2000) and not j.cancelled
    j.gate.clear()
    j.start()
    j.cancel()
    assert j.wait(2000) and j.cancelled


def test_fallback(monkeypatch):
    hw = hardware.Hardware()
    hw.infer = "DML:99"
    original = hardware.session

    def session(data, mode):
        if mode != "CPU":
            raise MemoryError()
        return original(data, mode)

    monkeypatch.setattr(hardware, "session", session)
    run = hardware.Predictor(dict(w=[[1]], b=[1]), hw)
    assert run([[3]])[0, 0] == 4 and hw.infer == "CPU"
    assert hardware.limits(8, 0)["workers"] == 1
    assert hardware.limits(8, 4)["batch"] < hardware.limits(64, 16)["batch"]


def test_large_queue():
    job = jobs.Job(None)
    results = list(jobs.pooled(job, list(range(5000)), 3, lambda i: 500 // i, "큐"))
    assert len(results) == 4999 and 0 in job.failed


def test_ui(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from src.ui import THEME, Window

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(THEME)
    p = tmp_path / "한글.jpg"
    Image.new("RGB", (200, 300), "navy").save(p)
    win = Window(tmp_path)
    win.show()
    win.load(tmp_path)
    until = time.time() + 10
    while (win.job or win.viewer) and time.time() < until:
        app.processEvents()
        time.sleep(0.01)
    assert win.current == p and len(win.scene.items()) == 1
    assert not win.items[p].icon().isNull()
    win.close()


def test_corrupt_archive(tmp_path):
    db = Store(tmp_path)
    p = tmp_path / "x.lraibackup"
    db.backup(p)
    from zipfile import ZipFile

    with ZipFile(p) as z:
        files = {k: z.read(k) for k in z.namelist()}
    with ZipFile(p, "w") as z:
        for k, v in files.items():
            z.writestr(k, v + b" " if k == "database.json" else v)
    with pytest.raises(ValueError):
        db.restore(p)
    assert len(db.styles()) == 1


def test_timing():
    hw = hardware.Hardware()
    model = {
        "w": np.zeros((23, 10)),
        "b": np.array([5000, 0, -10, 10, 0, 0, 0, 0, 0, 0]),
        "mean": np.zeros(23),
        "sd": np.ones(23),
        "mae": {"Temperature": 20},
        "size": 40,
        "validation": 10,
    }
    model["w"][0, 0] = 1000
    rows = [
        dict(
            x=[i * 0.03] * 23,
            meta=dict(camera="A", flash=i // 2, time=10 + i),
            before={},
        )
        for i in range(3)
    ]
    pred = list(propose(rows, model, xmp.defaults(), hw))
    assert [r["edits"]["Temperature"] for r in pred] == [5000, 5024, 5060]


def example(key):
    if not os.getenv(key):
        pytest.skip(key + " 실제 파일 없음")
    return Path(os.environ[key])


def test_pipeline(tmp_path):
    raw = example("LRAI_RAW")
    hw = hardware.Hardware()
    db = Store(tmp_path)
    s = 1
    for group in range(2):
        paths = []
        for i in range(4):
            p = tmp_path / f"본식{group}-{i}{raw.suffix}"
            shutil.copyfile(raw, p)
            # Distinct test fixtures from one public frame, not independent validation data.
            with p.open("ab") as f:
                f.write(bytes([i, group]))
            p.with_suffix(".xmp").write_bytes(
                xmp.render(None, dict(Temperature=5100 + i, Highlights2012=-10))
            )
            paths.append(p)
        job = jobs.Job(None)
        rows = jobs.collect(job, paths, db, hw, s, "learn")
        assert len(rows) == 4, job.failed
        for r in rows:
            r.pop("path")
            r["session"] = str(group)
        db.add(s, rows)
    assert jobs.retrain(job, db, s, hw)["accepted"]
    new = tmp_path / ("새 사진" + raw.suffix)
    shutil.copyfile(raw, new)
    original = hashlib.sha256(new.read_bytes()).hexdigest()
    result = []
    job.result.connect(result.append)
    jobs.collect(job, [new], db, hw, s, "predict")
    db.apply(s, result[0], "a")
    side = xmp.sidecar(new)
    assert xmp.values(side.read_bytes())["Highlights2012"] == -10
    side.write_bytes(xmp.render(side.read_bytes(), {"Highlights2012": -5}))
    feedback = jobs.collect(job, [new], db, hw, s, "feedback")
    assert (
        feedback[0]["ai"]["Highlights2012"] == -10
        and feedback[0]["y"]["Highlights2012"] == -5
    )
    assert not jobs.collect(job, [new], db, hw, s, "learn")
    assert original == hashlib.sha256(new.read_bytes()).hexdigest()


@pytest.mark.parametrize("key", ["LRAI_A7M5_COMPRESSED", "LRAI_A7M5_LOSSLESS"])
def test_sony(key):
    p = example(key)
    assert "ILCE-7M5" in photos.analyze(p)["meta"]["camera"]
    assert photos.decode(p)[2] == "RAW"


def test_unc():
    p = example("LRAI_UNC")
    assert str(p).startswith("\\\\") and photos.analyze(p)["x"]


def test_cuda():
    import torch

    if not torch.cuda.is_available():
        pytest.skip("CUDA/ROCm 없음")
    hardware.probe_train("cuda:0")


def test_cpu_without_dml_runtime(monkeypatch):
    monkeypatch.setattr(hardware, "ort", None)
    hw = hardware.Hardware()
    hw.select("CPU")
    assert not hw.cpu_onnx
    assert hardware.Predictor(dict(w=[[2]], b=[3]), hw)([[4]])[0, 0] == 11


def test_training_fallback(monkeypatch):
    from src import learning

    hw = hardware.Hardware()
    hw.train = "DML:0"
    hw.training["DML:0"] = "not-a-device"
    rows = [dict(x=[i] * 23, session=i // 6, y={"Shadows2012": i}) for i in range(12)]
    model = learning.train(rows, None, hw, lambda *args: None)
    assert hw.train == "CPU" and model["accepted"] and hw.errors


def test_transport_failure(tmp_path, monkeypatch):
    raw = tmp_path / "원본.NEF"
    raw.write_bytes(b"photo")
    side = xmp.sidecar(raw)
    old = xmp.render(None, {"Vibrance": 7})
    side.write_bytes(old)

    def fail(*args):
        raise OSError("network disconnected")

    monkeypatch.setattr(xmp.os, "replace", fail)
    with pytest.raises(OSError):
        xmp.replace(side, old, xmp.render(old, {"Tint": 0}))
    assert side.read_bytes() == old and raw.read_bytes() == b"photo"
    assert len(list(tmp_path.iterdir())) == 2


def test_window_predict_save_undo(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from src import learning, ui
    from src.store import signature

    app = QApplication.instance() or QApplication([])
    w = ui.Window(tmp_path)
    notices = []
    w.info = notices.append
    monkeypatch.setattr(ui, "confirm", lambda *args: True)

    def wait():
        until = time.monotonic() + 12
        while (w.job or w.viewer) and time.monotonic() < until:
            app.processEvents()
            time.sleep(0.005)
        assert not w.job and not w.viewer

    path = tmp_path / "한국어.arw"
    Image.new("RGB", (100, 130)).save(path, "JPEG")
    rows = [
        dict(
            id=str(i),
            session=str(i // 8),
            x=[i * 0.01] * 23,
            y={"Highlights2012": -8},
            meta={"time": 0, "camera": "B", "flash": 0},
        )
        for i in range(16)
    ]
    w.db.add(1, rows)
    w.db.save_model(1, learning.train(rows, None, w.hw, lambda *args: None))
    w.db.put("cache", signature(path), {k: rows[0][k] for k in ["id", "x", "meta"]})
    w.show()
    w.load(tmp_path)
    wait()
    w.predict()
    wait()
    assert w.results[path]["review"]
    w.save()
    assert not xmp.sidecar(path).exists()
    assert w.current_save.isEnabled() and not w.current_save.isChecked()
    w.current_save.click()
    assert w.items[path].checkState() == ui.Qt.Checked
    w.current_save.click()
    assert w.items[path].checkState() == ui.Qt.Unchecked
    w.current_save.click()
    assert w.items[path].checkState() == ui.Qt.Checked
    w.save()
    wait()
    assert xmp.values(xmp.sidecar(path).read_bytes())["Highlights2012"] == -8
    w.undo()
    wait()
    assert not xmp.sidecar(path).exists()
    w.close()



def test_folder_navigation_does_not_scan(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from src.ui import Window
    app = QApplication.instance() or QApplication([])
    w = Window(tmp_path)
    p = tmp_path / "session"
    p.mkdir()
    child = p / "nested"
    child.mkdir()
    Image.new("RGB", (40, 40)).save(p / "top.jpg")
    Image.new("RGB", (40, 40)).save(child / "nested.jpg")
    w.show()
    w.show_work()
    w.select_recent(p)
    app.processEvents()
    assert w.job is None and not w.paths
    assert not w.recursive.isChecked()
    w.load(p)
    until = time.monotonic() + 12
    while (w.job or w.viewer) and time.monotonic() < until:
        app.processEvents()
        time.sleep(0.01)
    assert w.paths == [p / "top.jpg"]
    assert w.job is None and w.viewer is None
    w.close()


def test_model_deployment_without_samples(tmp_path):
    from src import distribution, learning
    source_dir=tmp_path / "source"
    source_dir.mkdir()
    target_dir=tmp_path / "target"
    target_dir.mkdir()
    a=Store(source_dir)
    hw=hardware.Hardware()
    rows=[dict(id=str(i),x=[i*.01]*23,session=str(i//10),y={"Highlights2012":-8}) for i in range(20)]
    a.add(1,rows)
    m=learning.train(rows,None,hw,lambda *a: None)
    a.save_model(1,m)
    f=tmp_path/"style.lraimodel"
    distribution.export(a,1,f)
    raw=f.read_text("utf8")
    assert '"rows"' not in raw and '"records"' not in raw and '"held"' not in raw
    b=Store(target_dir)
    style=distribution.install(b,f)
    assert b.current(style)==1 and not b.rows(style)
    assert distribution.is_deployment(b,style)
    assert distribution.install(b,f)==style
    assert b.versions(style)[1]["w"]==m["w"] and b.config(style)==a.config(1)


def test_mode_specific_ui(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    from PySide6.QtWidgets import QApplication
    from src.ui import Window
    app=QApplication.instance() or QApplication([])
    w=Window(tmp_path)
    w.learn()
    assert w.pages.currentWidget()==w.workflow_page
    assert not w.workflow_start.isEnabled()
    assert w.workflow_mode=="learn"
    w.choose()
    assert w.workflow_mode=="predict"
    assert not w.workflow_start.isEnabled()
    w.data_actions()
    assert w.pages.currentWidget()==w.manage_page
    w.close()


def test_bulk_xmp_selection(tmp_path, monkeypatch):
    """A full wedding must not require checking 1,600 cards individually."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from src import ui

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(ui.THEME)
    monkeypatch.setattr(ui.Window, "start_preview", lambda self: None)
    win = ui.Window(tmp_path)
    win.thumbnail_cancelled = True
    paths = [tmp_path / f"본식_{i:04}.ARW" for i in range(1643)]
    win.show_work()
    win.populate(paths, warm_thumbs=False)
    win.show()
    try:
        # 10 failed or unprocessed, one with no proposed edits.
        for i, p in enumerate(paths[:1633]):
            win.result(dict(path=p, edits={"Tint": 4} if i else {},
                            review=["검증 표본 부족"] if i % 2 else []))
        win.refresh_save_selection()
        assert len(win.eligible_save()) == 1632
        assert win.select_all_save.isEnabled()
        win.select_all_save.click()
        assert all(win.items[p].checkState() == Qt.Checked for p in paths[1:1633])
        assert all(win.items[p].data(Qt.CheckStateRole) is None
                   for p in paths[:1] + paths[1633:])
        assert "1,632장" in win.save_count.text()
        win.clear_save.click()
        assert not any(item.checkState() == Qt.Checked for _, _, item in win.eligible_save())
        win.select_recommended.click()
        assert all((item.checkState() == Qt.Checked) == (not r["review"])
                   for _, r, item in win.eligible_save())
        win.clear_save.click()
        win.activateWindow()
        win.strip.setFocus()
        app.processEvents()
        QTest.keyClick(win.strip, Qt.Key_A, Qt.ControlModifier)
        app.processEvents()
        assert all(item.checkState() == Qt.Checked for _, _, item in win.eligible_save())
        # Deselecting one photo must still work after bulk selection.
        win.items[paths[1]].setCheckState(Qt.Unchecked)
        captured = []
        monkeypatch.setattr(ui, "confirm", lambda _, msg: captured.append(msg) or True)
        monkeypatch.setattr(win, "run", lambda task, **kwargs: captured.append(task))
        win.save()
        assert "1,631장" in captured[0] and "확인 필요 사진" in captured[0]
        saved_rows = []
        monkeypatch.setattr(jobs, "save", lambda job, db, s, rows: saved_rows.extend(rows))
        captured[1](None)
        assert {r["path"] for r in saved_rows} == set(paths[2:1633])
        win.result(paths[2])
        win.refresh_save_selection()
        assert win.items[paths[2]].data(Qt.CheckStateRole) is None
        assert len(win.eligible_save()) == 1631
    finally:
        win.close()
        app.processEvents()


def test_parallel_database_cache_access(tmp_path):
    """Exercise concurrent read/write while keeping training data intact."""
    from concurrent.futures import ThreadPoolExecutor

    db = Store(tmp_path)
    db.add(1, [dict(id="original", session="before")])
    db.save_model(1, {"accepted": True, "tag": "v1"})

    def worker(worker_id):
        for n in range(100):
            k = f"{worker_id}:{n}"
            value = {"worker": worker_id, "n": n}
            db.put("cache", k, value)
            assert db.get("cache", k) == value
            assert db.current(1) == 1
            assert db.rows(1)[0]["id"] == "original"

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(worker, range(8)))
    assert db.db.execute("pragma integrity_check").fetchone() == ("ok",)
    assert db.db.execute("select count(*) from cache").fetchone() == (800,)
    db.db.close()
    reopened = Store(tmp_path)
    assert reopened.current(1) == 1
    assert reopened.versions(1)[1]["tag"] == "v1"
    assert reopened.rows(1)[0]["id"] == "original"
    reopened.db.close()
