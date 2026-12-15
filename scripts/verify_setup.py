"""Compare an extracted NSIS installer to its exact staging directory."""

import argparse
import hashlib
from pathlib import Path


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("extracted", type=Path)
    args = parser.parse_args()
    staged = Path(__file__).resolve().parents[1] / "build" / "runtime"
    runtime = next(
        f.parent
        for f in args.extracted.rglob("editor.py")
        if (f.parent / "pythonw.exe").is_file()
    )
    count = 0
    errors = []
    for f in staged.rglob("*"):
        if f.is_file():
            target = runtime / f.relative_to(staged)
            if not target.is_file() or sha(f) != sha(target):
                errors.append(f)
            count += 1
    if errors or count == 0:
        raise SystemExit(f"{len(errors)} mismatches in {count} files: {errors[:5]}")
    print(f"Verified all {count} packaged files by SHA-256.")


if __name__ == "__main__":
    main()
