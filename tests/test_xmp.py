import pytest
from PIL import Image

from src import xmp
from src.photos import analyze, decode


def test_preserve(tmp_path):
    p = tmp_path / "한글.ARW"
    p.write_bytes(b"original")
    acr = p.with_suffix(".acr")
    acr.write_bytes(b"private")
    side = xmp.sidecar(p)
    old = f'''<?xpacket begin=""?><x:xmpmeta xmlns:x="{xmp.X}" xmlns:rdf="{xmp.RDF}" xmlns:crs="{xmp.CRS}" xmlns:xmp="http://ns.adobe.com/xap/1.0/"><rdf:RDF>
    <rdf:Description xmp:Rating="5" crs:Exposure2012="+0.17" crs:CameraProfile="Neutral">
    <crs:Tint>0</crs:Tint><crs:MaskGroupBasedCorrections><rdf:Seq><rdf:li crs:Tint="14"/></rdf:Seq></crs:MaskGroupBasedCorrections></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>'''.encode()
    new = xmp.render(old, {"Tint": 20})
    assert xmp.values(new) == dict(
        Tint=20, Exposure2012=0.17, CameraProfile="Neutral", WhiteBalance="Custom"
    )
    assert all(
        x in new
        for x in [
            b'Rating="5"',
            b'crs:Tint="14"',
            b"xpacket end",
            b"MaskGroupBasedCorrections",
        ]
    )
    xmp.replace(side, None, new)
    with pytest.raises(ValueError):
        xmp.replace(side, old, new)
    assert p.read_bytes() == b"original" and acr.read_bytes() == b"private"
    assert "Exposure2012" not in xmp.values(xmp.render(None, {"Highlights2012": 0}))


def test_pairs(tmp_path):
    for name in ("본식", "홀"):
        d = tmp_path / name
        d.mkdir()
        p = d / "a.nef"
        p.touch()
        (d / "A.XMP").write_text(name)
        assert xmp.sidecar(p).read_text() == name
    (d / "a.arw").touch()
    with pytest.raises(ValueError):
        xmp.sidecar(p)
    assert len(list(xmp.scan(tmp_path))) == 3


def test_embedded(tmp_path):
    p = tmp_path / "A.ARW"
    Image.new("RGB", (200, 100)).save(p, "JPEG")
    assert "실패" in decode(p, preview=True)[2]
    with pytest.raises(Exception):
        analyze(p)


def test_malformed_and_preview_only(tmp_path):
    for ext in xmp.VIEW:
        p = tmp_path / ("image" + ext)
        p.touch()
        with pytest.raises(ValueError):
            xmp.sidecar(p)
    with pytest.raises(ValueError):
        xmp.render(None, {"Temperature": float("nan")})
    with pytest.raises(ValueError):
        xmp.values(b"<!DOCTYPE x><x/>")


def test_defaults():
    d = xmp.defaults()
    assert {k for k, v in d.items() if v[0]} == {
        "Temperature",
        "Tint",
        "Highlights2012",
        "Shadows2012",
    }
    assert d["Exposure2012"][2:] == [-0.3, 0.3]



def test_selected_folder_only(tmp_path):
    child = tmp_path / "child"
    child.mkdir()
    (tmp_path / "top.jpg").touch()
    (child / "nested.arw").touch()
    (child / "nested.jpg").touch()
    assert [p.name for p in xmp.scan(tmp_path, recursive=False)] == ["top.jpg"]
    assert len(list(xmp.scan(tmp_path, recursive=True))) == 3
    assert [p.name for p in xmp.scan(child, recursive=False, extensions=xmp.RAW)] == ["nested.arw"]
