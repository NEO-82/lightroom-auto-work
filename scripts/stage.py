"""Stage a self-contained x64 application on Windows or Linux with uv."""

import hashlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

base = Path(__file__).resolve().parents[1]
out = base / "build" / "runtime"
archive = base / "build" / "python.nupkg"
url = "https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg"
expected = "0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8"
if sys.version_info[:2] != (3, 12):
    raise SystemExit("Python 3.12 required")
(base / "dist").mkdir(exist_ok=True)
out.mkdir(parents=True, exist_ok=False)
if not archive.exists():
    urllib.request.urlretrieve(url, archive)
if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
    raise SystemExit("NuGet SHA256 mismatch")
with zipfile.ZipFile(archive) as z:
    for name in z.namelist():
        if (
            not name.startswith("tools/")
            or name.endswith("/")
            or name.startswith(
                (
                    "tools/include/",
                    "tools/libs/",
                    "tools/Lib/site-packages/",
                    "tools/Lib/test/",
                )
            )
        ):
            continue
        file = out / name[6:]
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_bytes(z.read(name))
site = out / "Lib" / "site-packages"
subprocess.run(
    [
        "uv",
        "pip",
        "install",
        "--only-binary",
        ":all:",
        "--python-platform",
        "x86_64-pc-windows-msvc",
        "--python-version",
        "3.12",
        "--target",
        str(site),
        "-r",
        str(base / "requirements.txt"),
        "-c",
        str(base / "installer" / "windows-constraints.txt"),
    ],
    check=True,
)
for f in site.rglob("*.lib"):
    f.unlink()
for f in (site / "PySide6").glob("*140*.dll"):
    if not (out / f.name).exists():
        shutil.copy2(f, out)
for f in ["editor.py", "README.md", "LICENSES.md"]:
    shutil.copy2(base / f, out)
# Only the offline application's Python modules belong in the installer.
for module in (base / "src").rglob("*.py"):
    if module.is_symlink():
        raise SystemExit(f"Unexpected symlink: {module.name}")
    dest = out / module.relative_to(base)
    dest.parent.mkdir(exist_ok=True, parents=True)
    shutil.copy2(module, dest)
for f in [
    "pythonw.exe",
    "python312.dll",
    "Lib/site-packages/torch/lib/torch_cpu.dll",
    "Lib/site-packages/onnxruntime/capi/DirectML.dll",
    "Lib/site-packages/PySide6/plugins/platforms/qwindows.dll",
]:
    if not (out / f).is_file():
        raise SystemExit("Missing " + f)
