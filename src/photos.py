import hashlib
import mmap
from datetime import datetime
from fractions import Fraction
from io import BytesIO

import cv2
import exifread
import numpy as np
import rawpy
from PIL import Image, ImageOps

from .xmp import RAW
from . import raw_engine

cv2.setNumThreads(1)
VERSION = 1
# Different cache key, same 23-dimensional feature/model schema.
CACHE_REVISION = 2


def metadata(path):
    try:
        with path.open("rb") as f:
            tags = exifread.process_file(f, details=False)
    except Exception:
        tags = {}

    def number(k):
        try:
            return float(Fraction(str(tags["EXIF " + k])))
        except (KeyError, ValueError, ZeroDivisionError):
            return None

    try:
        time = datetime.strptime(
            str(tags["EXIF DateTimeOriginal"]), "%Y:%m:%d %H:%M:%S"
        ).timestamp()
    except (KeyError, ValueError, OverflowError, OSError):
        time = None
    flash = tags.get("EXIF Flash")
    return dict(
        camera=str(tags.get("Image Model", "")),
        iso=number("ISOSpeedRatings"),
        speed=number("ExposureTime"),
        aperture=number("FNumber"),
        flash=(int(flash.values[0]) & 1) if flash else None,
        time=time,
    )


def scaled(img, size):
    ratio = min(1, size / max(img.shape[:2]))
    return (
        cv2.resize(img, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
        if ratio < 1
        else img
    )


def raster(path, size):
    with Image.open(path) as im:
        im.thumbnail((size, size))
        return np.asarray(ImageOps.exif_transpose(im).convert("RGB"))


def embedded(path, size):
    # Some newer cameras cannot even be opened by LibRaw.
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as buf:
        at = 0
        best = None
        for _ in range(128):
            i = buf.find(b"\xff\xd8\xff", at)
            if i < 0:
                break
            at = i + 3
            j = buf.find(b"\xff\xd9", at, at + 32 * 1024**2)
            if j < 0:
                continue
            try:
                img = raster(BytesIO(buf[i : j + 2]), size)
            except (OSError, ValueError):
                continue
            if best is None or img.size > best.size:
                best = img
        if best is None:
            raise ValueError("내장 JPEG 없음")
        return best


def decode_rawpy(path):
    with path.open("rb") as f, rawpy.imread(f) as raw:
        rgb = raw.postprocess(
            half_size=True, use_camera_wb=True, no_auto_bright=True, output_bps=8
        )
        wb = list(raw.camera_whitebalance or [])[:3]
    return rgb, wb


def read_raw(path, camera=None):
    # Some A7 V lossless files can be opened by the old engine with incorrect
    # sensor crop. Prefer the newer decoder for this camera even if rawpy succeeds.
    if camera is None and path.suffix.lower() == ".arw":
        camera = metadata(path)["camera"]
    newer_first = raw_engine.available() and "ILCE-7M5" in (camera or "").upper()
    if newer_first:
        return raw_engine.read(path)
    try:
        return decode_rawpy(path)
    except rawpy.LibRawError as first:
        if not raw_engine.available():
            raise raw_engine.RawDecodeError(
                "RAW 해석 실패: 지원되지 않는 기종·압축 형식 또는 손상된 파일 (" + str(first) + ")"
            ) from first
        try:
            return raw_engine.read(path)
        except raw_engine.RawDecodeError as second:
            raise raw_engine.RawDecodeError(
                "RAW 해석 실패: 지원되지 않는 기종·압축 형식 또는 손상된 파일. " + str(second)
            ) from second


def decode(path, size=1600, preview=False, camera=None):
    if path.suffix.lower() not in RAW | {".dng"}:
        return raster(path, size), {}, "미리보기 전용"
    try:
        rgb, wb = read_raw(path, camera)
        return (
            scaled(rgb, size),
            {"wb": wb},
            "RAW" if path.suffix.lower() in RAW else "DNG 미리보기 전용",
        )
    except Exception as exc:
        if not preview:
            raise
        return (
            embedded(path, size),
            {},
            "RAW 해석 실패 · 내장 JPEG만 표시 · " + type(exc).__name__,
        )


def analyze(path):
    if path.suffix.lower() not in RAW:
        raise ValueError("미리보기 전용")
    with path.open("rb") as f:
        key = hashlib.file_digest(f, "sha256").hexdigest()
    exif = metadata(path)
    rgb, m, _ = decode(path, 384, camera=exif["camera"])
    m.update(exif)
    a = rgb.astype(np.float32) / 255
    y = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    vec = [
        *a.mean((0, 1)),
        *a.std((0, 1)),
        *np.percentile(y, [5, 25, 50, 75, 95]),
        (a.max(2) > 0.98).mean(),
        (y < 0.06).mean(),
    ]
    wb = m["wb"]
    vec.extend([wb[0] / wb[1], wb[2] / wb[1]] if len(wb) == 3 and wb[1] else [0, 0])
    vec.extend(np.log1p([m["iso"] or 0, (m["speed"] or 0) * 1000, m["aperture"] or 0]))
    vec.append(m["flash"] if m["flash"] is not None else -1)
    code = hashlib.sha256(m["camera"].encode()).digest()
    vec.extend(v / 255 for v in code[:4])
    if not np.isfinite(vec).all():
        raise ValueError("잘못된 RAW 특징")
    return dict(id=key, x=list(map(float, vec)), meta=m)


def simulate(rgb, edits):
    a = rgb.astype(np.float32) / 255
    t = (edits.get("Temperature", 5500) - 5500) / 18000
    tint = edits.get("Tint", 0) / 600
    a *= np.array([1 + t, 1 - tint, 1 - t], np.float32) * 2 ** edits.get(
        "Exposure2012", 0
    )
    y = a.mean(2, keepdims=True).clip(0, 1)
    a += (
        edits.get("Highlights2012", 0) * y**2
        + edits.get("Shadows2012", 0) * (1 - y) ** 2
        + edits.get("Whites2012", 0) * y**4
        + edits.get("Blacks2012", 0) * (1 - y) ** 4
    ) / 650
    a += (a - 0.5) * edits.get("Contrast2012", 0) / 200
    a += (
        (a - a.mean(2, keepdims=True))
        * (edits.get("Vibrance", 0) * 0.5 + edits.get("Saturation", 0))
        / 100
    )
    return (a.clip(0, 1) * 255).astype("uint8")

