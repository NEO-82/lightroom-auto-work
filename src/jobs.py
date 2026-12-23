import threading
import sqlite3
import time
import uuid
from concurrent.futures import CancelledError, ThreadPoolExecutor

from PySide6.QtCore import QThread, Signal

from . import learning, photos, xmp
from .store import signature


def error_message(exc):
    if isinstance(exc, sqlite3.Error):
        label = getattr(exc, "sqlite_errorname", type(exc).__name__)
        return f"내부 데이터베이스 처리 오류 ({label}) · {exc}. 원본 사진 삭제 금지; 실패 사진을 다시 처리하세요."
    return str(exc) or type(exc).__name__


def cache_retry(job, fn, *args):
    # Only retry idempotent cache operations; never replay XMP writes.
    for attempt in range(2):
        job.check()
        try:
            return fn(*args)
        except sqlite3.OperationalError as exc:
            code = getattr(exc, "sqlite_errorcode", 0) & 255
            if attempt or code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
            time.sleep(0.1)


class Job(QThread):
    progress = Signal(str, int, int)
    result = Signal(object)
    thumb = Signal(object, object, str)

    def __init__(self, task):
        super().__init__()
        self.task = task
        self.gate = threading.Event()
        self.gate.set()
        self.failed = {}
        self.cancelled = False
        self.error = ""
        self.value = None

    def cancel(self):
        self.cancelled = True
        self.gate.set()

    def check(self):
        self.gate.wait()
        if self.cancelled:
            raise CancelledError

    def tick(self, name, n, total):
        self.check()
        self.progress.emit(name, n, total)

    def run(self):
        try:
            self.value = self.task(self)
        except CancelledError:
            self.cancelled = True
        except Exception as e:
            self.error = error_message(e)


def thumbnail(path, size=112):
    if path.suffix.lower() in xmp.RAW | {".dng"}:
        try:
            return photos.embedded(path, size), "내장 JPEG 썸네일 · RAW 해석 전"
        except Exception:
            pass
    img, _, label = photos.decode(path, size, True)
    return img, label


def pooled(job, paths, workers, fn, name):
    with ThreadPoolExecutor(workers) as pool:
        for start in range(0, len(paths), workers * 2):
            job.check()
            futures = [
                (p, pool.submit(fn, p)) for p in paths[start : start + workers * 2]
            ]
            for n, (path, f) in enumerate(futures, start + 1):
                job.check()
                try:
                    value = f.result()
                except Exception as e:
                    job.failed[path] = error_message(e)
                else:
                    yield path, value
                job.tick(name, n, len(paths))


def thumbnails(job, paths, workers, budget=96):
    size = max(80, min(224, int((budget * 1024**2 / (4 * max(len(paths), 1))) ** 0.5)))
    for path, (img, label) in pooled(
        job, paths, workers, lambda p: thumbnail(p, size), "썸네일"
    ):
        job.thumb.emit(path, img, label)


def collect(job, paths, db, hw, s, kind):
    rows = []
    indexes = {}

    def feature(path):
        key = signature(path)
        data = cache_retry(job, db.get, "cache", key)
        cached = data is not None
        if not cached:
            data = photos.analyze(path)
        if signature(path) != key:
            raise ValueError("분석 중 원본 변경")
        return key, data, cached

    files = [p for p in paths if p.suffix.lower() in xmp.RAW]
    for path, (key, data, cached) in pooled(
        job, files, hw.plan["workers"], feature, "RAW 분석"
    ):
        try:
            if not cached:
                cache_retry(job, db.put, "cache", key, data)
            side = xmp.sidecar(path, indexes)
            raw = xmp.read(side)
            before = xmp.values(raw)
            if kind == "predict":
                rows.append(
                    dict(
                        data,
                        path=path,
                        hash=xmp.digest(raw),
                        signature=key,
                        before=before,
                    )
                )
                continue
            if not before.keys() & set(xmp.FIELDS):
                continue
            rec = db.record(s, data["id"])
            if kind == "feedback":
                if not rec:
                    continue
            elif db.has_record(data["id"]):
                continue
            rows.append(
                dict(data, path=path, y=before, ai=rec["generated"] if rec else None)
            )
        except Exception as e:
            job.failed[path] = error_message(e)
    if kind == "predict":
        model = db.versions(s).get(db.current(s))
        if not model:
            raise ValueError("먼저 스타일을 학습하세요")
        for i, r in enumerate(learning.propose(rows, model, db.config(s), hw), 1):
            job.tick("AI 자동 보정", i, len(rows))
            job.result.emit(r)
    else:
        return rows


def save(job, db, s, rows):
    batch = uuid.uuid4().hex
    indexes = {}
    for n, row in enumerate(rows, 1):
        job.check()
        try:
            if signature(row["path"]) != row["signature"]:
                raise ValueError("원본 변경 감지")
            db.apply(s, row, batch, indexes)
        except Exception as e:
            job.failed[row["path"]] = error_message(e)
        else:
            job.result.emit(row["path"])
        job.tick("XMP 저장", n, len(rows))


def retrain(job, db, s, hw):
    old = db.versions(s).get(db.current(s))
    model = learning.train(
        db.rows(s), old, hw, lambda i, n: job.tick("모델 학습", i, n)
    )
    job.check()
    db.save_model(s, model)
    return model

