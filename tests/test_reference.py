from PIL import Image
from src.reference import Session, analyze, proposal, score


def render(folder, rgb):
    folder.mkdir()
    Image.new("RGB",(64,80),rgb).save(folder/"웨딩 사진.jpg",quality=95)


def test_feedback(tmp_path):
    s = Session(tmp_path, exposure=True)
    p = s.path
    (p/"busy").mkdir()
    render(p/"ref",(150,150,150))
    (p/"reference_ready").mkdir()
    assert s.poll()[0]=="reference"
    assert not (p/"accept.txt").exists()
    render(p/"p1_0",(110,110,110))
    (p/"ready_1_1_0_5000_1_0_0_0").mkdir()
    assert not s.poll()
    s.approve()
    s.pause(True)
    assert not s.poll()
    s.pause(False)
    assert s.poll()[0]=="frame"
    first = (p/"reply1_0.txt").read_text()
    assert first.startswith("apply ") and 0 < int(first.split()[-1]) <= 30
    assert not s.poll()
    render(p/"p1_1",(46,46,46))
    (p/"ready_1_1_1_5000_1_7_7_15").mkdir()
    s.poll()
    assert (p/"reply1_1.txt").read_text()=="finish 5000 1 0 0 0"
    (p/"success").mkdir()
    (p/"end").mkdir()
    assert s.poll()==("end",True)
    s.close()
    assert not p.exists() and not s.pointer.exists()


def test_bounded_and_protected(tmp_path):
    a,b = [analyze(Image.new("RGB",(80,80),c)) for c in [(180,180,180),(80,87,95)]]
    start=(4800,10,0,0,-.05)
    result=proposal(a,b,start,start,1.,False)
    assert result[4]==start[4] and result[0]>start[0] and result[0]<=5300
    assert score(a,a)==0 and score(a,b)>0
    s=Session(tmp_path)
    s.stop()
    assert (s.path/"stop").exists() and not s.poll()
    s.close()


def test_reference_dialog(tmp_path,monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    from PySide6.QtWidgets import QApplication
    from src import reference_ui
    from src.ui import Window
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(reference_ui,"ROOT",tmp_path/"작업")
    win=Window(tmp_path)
    dialog=reference_ui.ReferenceDialog(win)
    dialog.show()
    app.processEvents()
    dialog.start()
    assert dialog.session is not None and not dialog.go.isEnabled()
    assert not dialog.exposure.isChecked()
    dialog.stop()
    dialog.tick()
    assert dialog.session is None and dialog.arm.isEnabled()
    dialog.close()
    win.close()
    app.processEvents()
