"""Read-only bridge to a pinned, newer LibRaw build on Windows."""
from pathlib import Path
import subprocess
import numpy as np

REVISION = "2dba47617082c23ac149d4840457c468f0f5e632"
ENGINE = Path(__file__).resolve().parents[1] / "raw-engine" / "raw_decode.exe"


class RawDecodeError(ValueError):
    pass


def available():
    return ENGINE.is_file()


def parse_output(data):
    header, sep, pixels = data.partition(b"\n")
    try:
        magic, w, h, r, g, b = header.split()
        width, height = int(w), int(h)
        wb = [float(r), float(g), float(b)]
        if not sep or magic != b"LRAW1" or not (1 <= width <= 16000 and 1 <= height <= 16000):
            raise ValueError()
        if len(pixels) != width * height * 3 or len(pixels) > 192 * 1024**2:
            raise ValueError()
        if not np.isfinite(wb).all():
            wb = []
    except (ValueError, OverflowError) as exc:
        raise RawDecodeError("새 RAW 엔진의 이미지 응답이 올바르지 않습니다.") from exc
    return np.frombuffer(pixels, dtype=np.uint8).reshape(height, width, 3), wb


def read(path):
    if not available():
        raise RawDecodeError("확장 RAW 엔진이 설치되어 있지 않습니다.")
    try:
        result = subprocess.run(
            [str(ENGINE), str(path)], capture_output=True, timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RawDecodeError("새 RAW 엔진 실행 실패 또는 시간 초과: " + str(exc)) from exc
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()[:400]
        raise RawDecodeError(f"RAW 해석 실패 (확장 엔진 {result.returncode}): {detail}")
    return parse_output(result.stdout)
