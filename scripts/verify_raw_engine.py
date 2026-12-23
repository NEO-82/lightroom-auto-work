"""Build-time tests: native code, unicode source paths, optional CC0 real ARWs.
Never ships sample RAWs or connects to any network during application use.
"""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build" / "runtime"))
from src import photos, raw_engine, xmp, jobs, hardware
from src.store import Store

def selftest():
    p = subprocess.run([str(raw_engine.ENGINE), "--selftest"], capture_output=True, timeout=60)
    if p.returncode:
        raise RuntimeError(f"LibRaw selftest: {p.returncode} {p.stderr!r}")
    rgb, _ = raw_engine.parse_output(p.stdout)
    assert min(rgb.shape[:2]) >= 16 and rgb.shape[2] == 3 and int(rgb.max()) > int(rgb.min())
    print("Native decoder: camera table and synthetic Bayer unpack + RGB render passed", flush=True)

def samples():
    urls = {
        "lossless": "https://raw.pixls.us/getfile.php/8845/nice/Sony%20-%20ILCE-7M5%20-%2014bit%20%284%3A3%29.ARW",
        "compressed": "https://raw.pixls.us/getfile.php/8847/nice/Sony%20-%20ILCE-7M5%20-%2014bit%20%283%3A2%29.ARW",
        "HQ": "https://raw.pixls.us/getfile.php/8846/nice/Sony%20-%20ILCE-7M5%20-%2014bit%20%283%3A2%29.ARW",
    }
    verified = 0
    with tempfile.TemporaryDirectory(prefix="raw_") as temp:
        root = Path(temp)
        # Exercise unicode, directory navigation, XMP pairing and read-only analysis.
        folder = root / "한글 예식"
        folder.mkdir()
        (root / "db").mkdir()
        db = Store(root / "db")
        hw = hardware.Hardware()
        for kind, url in urls.items():
            path = folder / (kind + ".ARW")
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "GangnamSnap-RAW-validation/0.3.1"})
                with urllib.request.urlopen(request, timeout=45) as response, path.open("wb") as f:
                    shutil.copyfileobj(response, f)
            except (OSError, ValueError) as exc:
                print(f"REAL SAMPLE SKIP {kind}: {exc}", flush=True)
                continue
            if path.stat().st_size < 1_000_000 or photos.metadata(path)["camera"].upper() != "ILCE-7M5":
                print(f"REAL SAMPLE SKIP {kind}: remote download is not the expected ARW", flush=True)
                continue
            before = hashlib.sha256(path.read_bytes()).hexdigest()
            xmp.sidecar(path).write_bytes(xmp.render(None, {"Highlights2012": -10}))
            side_before = xmp.sidecar(path).read_bytes()
            rgb, _, label = photos.decode(path, 384)
            assert label == "RAW" and rgb.shape[2] == 3 and rgb.std() > 1
            job = jobs.Job(None)
            result = jobs.collect(job, [path], db, hw, 1, "learn")
            assert len(result) == 1 and len(result[0]["x"]) == 23, job.failed
            assert hashlib.sha256(path.read_bytes()).hexdigest() == before
            assert xmp.sidecar(path).read_bytes() == side_before
            print(f"REAL SAMPLE PASS {kind}: A7M5 RAW + XMP learning feature extraction", flush=True)
            verified += 1
        db.db.close()
        print(f"REAL SAMPLE PASS COUNT {verified}/3", flush=True)

if __name__ == "__main__":
    selftest()
    samples()
