"""Local diagnostic. No original file writes or external connections."""

import argparse
import time
from pathlib import Path

import psutil

from src.photos import analyze
from src.xmp import RAW, scan


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    files = [p for p in scan(args.folder) if p.suffix.lower() in RAW]
    process = psutil.Process()
    start = time.monotonic()
    errors = 0
    for path in files:
        try:
            analyze(path)
        except Exception as exc:
            print(type(exc).__name__)
            errors += 1
    elapsed = time.monotonic() - start
    if hasattr(process.memory_info(), "peak_wset"):
        peak = process.memory_info().peak_wset / 2**20
    else:
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(
        f"RAW {len(files)} · errors {errors} · {elapsed:.2f}s · peak RSS {peak:.1f} MiB"
    )
    if not files or errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
