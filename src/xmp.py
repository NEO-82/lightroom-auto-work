"""Modify only simple Camera Raw properties on the primary resource."""

import hashlib
import math
import os
import tempfile
from pathlib import Path

from lxml import etree as xml

RAW = {".arw", ".cr2", ".cr3", ".nef", ".nrw", ".raf"}
VIEW = {".dng", ".jpg", ".jpeg", ".tiff", ".tif"}
CRS = "http://ns.adobe.com/camera-raw-settings/1.0/"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
X = "adobe:ns:meta/"
C = "{" + CRS + "}"
R = "{" + RDF + "}"
FIELDS = (
    "Temperature",
    "Tint",
    "Highlights2012",
    "Shadows2012",
    "Exposure2012",
    "Contrast2012",
    "Whites2012",
    "Blacks2012",
    "Vibrance",
    "Saturation",
)
LIMITS = dict.fromkeys(FIELDS, (-100, 100))
LIMITS.update(Temperature=(2000, 50000), Tint=(-150, 150), Exposure2012=(-5, 5))
EXTRA = ("WhiteBalance", "CameraProfile", "ProcessVersion")
xml.register_namespace("crs", CRS)


def defaults():
    return {
        k: [i < 4, 1.0, *((-0.3, 0.3) if i == 4 else LIMITS[k])]
        for i, k in enumerate(FIELDS)
    }


def scan(folder, recursive=True, check=None, extensions=None):
    def fail(error):
        raise error

    for base, dirs, files in os.walk(folder, onerror=fail):
        if check:
            check()
        dirs.sort()
        if not recursive:
            dirs.clear()
        for f in sorted(files):
            if check:
                check()
            p = Path(base) / f
            if p.suffix.lower() in (RAW | VIEW if extensions is None else extensions) and not p.is_symlink():
                yield p


def directory_index(folder):
    result = {}
    for p in folder.iterdir():
        if p.suffix.lower() in RAW | {".xmp", ".dng"}:
            result.setdefault(p.stem.casefold(), []).append(p)
    return result


def sidecar(raw, indexes=None):
    if raw.suffix.lower() not in RAW or not raw.is_file() or raw.is_symlink():
        raise ValueError("지원 RAW만 저장 가능")
    if indexes is None:
        indexes = {}
    if raw.parent not in indexes:
        indexes[raw.parent] = directory_index(raw.parent)
    matches = indexes[raw.parent].get(raw.stem.casefold(), [])
    xs = [p for p in matches if p.suffix.lower() == ".xmp"]
    if (
        len(matches) - len(xs) != 1
        or len(xs) > 1
        or (xs and (xs[0].is_symlink() or not xs[0].is_file()))
    ):
        raise ValueError("같은 이름의 원본/XMP 충돌 또는 링크")
    return xs[0] if xs else raw.with_suffix(".xmp")


def read(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def parse(data):
    if data is None:
        root = xml.Element("{" + X + "}xmpmeta", nsmap={"x": X, "rdf": RDF, "crs": CRS})
        desc = xml.SubElement(xml.SubElement(root, R + "RDF"), R + "Description")
        desc.set(R + "about", "")
        desc.set(C + "ProcessVersion", "11.0")
        desc.set(C + "HasSettings", "True")
        return root, [desc]
    root = xml.fromstring(
        data, parser=xml.XMLParser(resolve_entities=False, no_network=True)
    )
    if root.getroottree().docinfo.doctype:
        raise ValueError("DTD 차단")
    rdf = root if root.tag == R + "RDF" else root.find(R + "RDF")
    ds = (
        []
        if rdf is None
        else [d for d in rdf.findall(R + "Description") if d.get(R + "about", "") == ""]
    )
    if not ds:
        raise ValueError("지원하지 않는 XMP")
    return root, ds


def locate(ds, k):
    key = C + k
    sites = [(d, key) for d in ds if key in d.attrib] + [
        (e, None) for d in ds for e in d.findall(key)
    ]
    if len(sites) > 1 or any(not a and (len(d) or d.attrib) for d, a in sites):
        raise ValueError("복합 또는 중복 속성 " + k)
    return sites[0] if sites else (ds[0], key)


def values(data):
    if data is None:
        return {}
    _, ds = parse(data)
    result = {}
    for k in FIELDS + EXTRA:
        d, a = locate(ds, k)
        v = d.get(a) if a else d.text
        if v is None:
            continue
        if k in FIELDS:
            v = float(v)
            lo, hi = LIMITS[k]
            if not lo <= v <= hi:
                raise ValueError("범위 오류 " + k)
        result[k] = v
    return result


def render(data, changes):
    root, ds = parse(data)
    edits = dict(changes)
    if not edits or not edits.keys() <= LIMITS.keys():
        raise ValueError("잘못된 보정 항목")
    if edits.keys() & {"Temperature", "Tint"}:
        edits["WhiteBalance"] = "Custom"
    for k, v in edits.items():
        if k in LIMITS:
            if not math.isfinite(v) or not LIMITS[k][0] <= v <= LIMITS[k][1]:
                raise ValueError(k)
            v = f"{v:+.2f}" if k == "Exposure2012" else str(round(v))
        d, a = locate(ds, k)
        if a:
            d.set(a, v)
        else:
            d.text = v
    out = xml.tostring(root.getroottree(), encoding="utf-8")
    values(out)
    return out


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else "-"


def replace(path, old, new):
    """Same-directory staging. Never overwrite a detected external change."""
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=".lrai-", delete=False
    ) as f:
        tmp = Path(f.name)
        try:
            if new is not None:
                f.write(new)
                f.flush()
                os.fsync(f.fileno())
            f.close()
            if path.is_symlink() or read(path) != old:
                raise ValueError("외부 변경 감지 · 다시 분석하세요")
            if new is None:
                path.unlink()
            elif old is None and os.name != "nt":
                os.link(tmp, path)
            elif old is None:
                tmp.rename(path)
            else:
                os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)

