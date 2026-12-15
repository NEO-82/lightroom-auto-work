import pytest

from src import xmp
from src.hardware import Hardware
from src.learning import propose, train
from src.store import Store


def rows():
    return [
        dict(
            x=[i / 20] * 23,
            session=str(i // 10),
            id=str(i),
            meta={"camera": "A", "time": i, "flash": 0},
            y={
                "Temperature": 4500 + i * 10,
                "WhiteBalance": "Custom",
                "Highlights2012": -i,
                "Tint": 0,
            },
            before={},
        )
        for i in range(20)
    ]


def test_train_move(tmp_path):
    db = Store(tmp_path)
    hw = Hardware()
    hw.select("CPU")
    db.add(1, rows())
    s = db.create("새 브랜드")
    assert not db.rows(s)
    m = train(db.rows(1), None, hw, lambda *a: None)
    assert (
        m["validation"] == 10 and "Tint" in m["mae"] and "Shadows2012" not in m["mae"]
    )
    db.save_model(1, m)
    result = list(propose(rows(), m, xmp.defaults(), hw))
    assert result[0]["edits"] != result[-1]["edits"]
    archive = tmp_path / "스타일.lraibackup"
    db.backup(archive)
    db.restore(archive)
    assert db.versions(3)[1] == m
    assert train(db.rows(3), m, hw, lambda *a: None)["accepted"]
    db.save_model(3, dict(m, accepted=False))
    assert db.current(3) == 1
    with pytest.raises(ValueError):
        train(rows()[:10], None, hw, lambda *a: None)


def test_undo(tmp_path):
    db = Store(tmp_path)
    raw = tmp_path / "a.ARW"
    raw.write_bytes(b"test")
    p = xmp.sidecar(raw)
    row = dict(path=raw, id="key", edits={"Tint": 3}, hash="-")
    db.apply(1, row, "one")
    old = p.read_bytes()
    db.apply(1, dict(row, hash=xmp.digest(old), edits={"Tint": 6}), "two")
    assert db.undo() == (1, []) and p.read_bytes() == old
    assert db.undo() == (1, []) and not p.exists()
    db.apply(1, row, "three")
    p.write_bytes(b"external")
    assert db.undo()[1] and p.read_bytes() == b"external"


def test_new_location_fp32(tmp_path):
    import zipfile

    import numpy as np

    from src.hardware import Predictor, session

    a, b = tmp_path / "PC1", tmp_path / "PC2"
    a.mkdir()
    b.mkdir()
    source = Store(a)
    source.add(1, rows())
    hw = Hardware()
    hw.select("CPU")
    m = train(source.rows(1), None, hw, lambda *a: None)
    source.save_model(1, m)
    archive = tmp_path / "전송.lraibackup"
    source.backup(archive)
    with zipfile.ZipFile(archive) as z:
        x = np.array([r["x"] for r in rows()], np.float32)
        expected = session(z.read("0/0.onnx"), "CPU").run(None, {"x": x})[0]
        assert not any(name.startswith("raw/") for name in z.namelist())
    target = Store(b)
    target.restore(archive)
    actual = Predictor(target.versions(2)[1], hw)(x)
    np.testing.assert_allclose(actual, expected, atol=1e-5)
    assert target.rows(2) == source.rows(1)
    assert train(target.rows(2), m, hw, lambda *a: None)["accepted"]


def test_missing_and_as_shot():
    import numpy as np

    from src.learning import labels

    r = {
        "y": {
            "WhiteBalance": "As Shot",
            "Temperature": 5800,
            "Tint": 1,
            "Shadows2012": 0,
        }
    }
    assert np.isnan(labels(r)[:3]).all() and labels(r)[3] == 0


def test_style_operations(tmp_path):
    db = Store(tmp_path)
    db.add(1, rows())
    with db.db:
        b = db.import_style(db.export(1), "복제")
    db.rename(b, "새 브랜드")
    assert db.styles()[b] == "새 브랜드" and db.rows(b) == db.rows(1)
    cfg = db.config(b)
    cfg["Exposure2012"][0] = True
    db.configure(b, cfg)
    assert not db.config(1)["Exposure2012"][0]
    db.delete(b)
    assert not db.rows(b) and db.rows(1)
