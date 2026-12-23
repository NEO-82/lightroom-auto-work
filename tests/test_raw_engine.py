from pathlib import Path
import numpy as np
import pytest
from src import photos, raw_engine, xmp, jobs
from src.store import Store

def test_native_protocol():
    pixels = bytes(range(12))
    rgb, wb = raw_engine.parse_output(b"LRAW1 2 2 1.5 1 2.5\n" + pixels)
    assert rgb.shape == (2, 2, 3)
    assert rgb.tobytes() == pixels and wb == [1.5, 1, 2.5]
    for bad in (b"", b"LRAW1 2 2 1 1 1\nshort", b"LRAW1 999999 1 1 1 1\na"):
        with pytest.raises(raw_engine.RawDecodeError):
            raw_engine.parse_output(bad)

def test_m5_prefers_new_decoder(monkeypatch, tmp_path):
    p = tmp_path / "한글.ARW"
    p.write_bytes(b"raw")
    monkeypatch.setattr(raw_engine, "available", lambda: True)
    monkeypatch.setattr(photos, "metadata", lambda p: {"camera": "ILCE-7M5"})
    monkeypatch.setattr(photos, "decode_rawpy", lambda p: pytest.fail("old decoder used"))
    rgb = np.zeros((64, 64, 3), dtype=np.uint8)
    monkeypatch.setattr(raw_engine, "read", lambda p: (rgb, [2,1,2]))
    img, meta, label = photos.decode(p)
    assert img is rgb and label == "RAW" and meta["wb"] == [2,1,2]

def test_keeps_existing_decoder(monkeypatch, tmp_path):
    p = tmp_path / "old.NEF"
    rgb = np.zeros((16, 16, 3), dtype=np.uint8)
    monkeypatch.setattr(photos, "decode_rawpy", lambda p: (rgb,[1,1,1]))
    monkeypatch.setattr(raw_engine, "read", lambda p: pytest.fail("new decoder used"))
    assert photos.decode(p)[0] is rgb

def test_raw_failure_not_training_on_jpeg(monkeypatch, tmp_path):
    p = tmp_path / "bad.ARW"
    p.write_bytes(b"raw")
    p.with_suffix(".xmp").write_bytes(xmp.render(None, {"Highlights2012": -8}))
    monkeypatch.setattr(photos, "metadata", lambda p: {"camera": "ILCE-7M5"})
    monkeypatch.setattr(raw_engine, "available", lambda: True)
    def fail(p):
        raise raw_engine.RawDecodeError("RAW 해석 실패: test")
    monkeypatch.setattr(raw_engine, "read", fail)
    monkeypatch.setattr(photos, "embedded", lambda *a: pytest.fail("JPEG used for training"))
    (tmp_path / "db").mkdir()
    db = Store(tmp_path / "db")
    job = jobs.Job(None)
    hw = type("HW", (), {"plan":{"workers":1}})()
    assert jobs.collect(job, [p], db, hw, 1, "learn") == []
    assert "RAW 해석 실패" in job.failed[p]
    assert p.read_bytes() == b"raw"
    db.db.close()

def test_fuji_sidecar(tmp_path):
    p = tmp_path / "Fujifilm.RAF"
    p.write_bytes(b"raw")
    assert list(xmp.scan(tmp_path, False)) == [p]
    assert xmp.sidecar(p) == p.with_suffix(".xmp")
