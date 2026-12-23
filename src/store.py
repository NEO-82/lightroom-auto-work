import hashlib
import json
import os
import sqlite3
import tempfile
import threading
from functools import wraps
import zipfile
from pathlib import Path

from . import xmp
from .hardware import graph
from .photos import VERSION, CACHE_REVISION


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def home():
    root = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LightroomAIEditor"
    root.mkdir(exist_ok=True, parents=True)
    selector = root / "location.txt"
    folder = Path(selector.read_text("utf8")) if selector.exists() else root
    if not folder.is_dir() or (
        selector.exists() and not (folder / "editor.sqlite").is_file()
    ):
        raise OSError("데이터 드라이브 연결 필요 " + str(folder))
    return folder


def serialized(fn):
    @wraps(fn)
    def call(self, *args, **kwargs):
        with self.lock:
            return fn(self, *args, **kwargs)
    return call


class Store:
    def __init__(self, folder):
        self.folder = folder
        # All operations sharing this connection hold the same reentrant lock
        # through execute, cursor consumption, and commit/rollback. RAW analysis
        # itself stays parallel and never holds this lock.
        self.lock = threading.RLock()
        self.db = sqlite3.connect(
            folder / "editor.sqlite", timeout=15, check_same_thread=False,
            cached_statements=0,
        )
        if self.db.execute("pragma user_version").fetchone()[0] not in (0, 1):
            raise ValueError("DB 버전 불일치")
        self.db.executescript("""
          pragma foreign_keys=on;
          create table if not exists style(id integer primary key autoincrement,name text unique,config text,active integer);
          create table if not exists sample(s integer references style on delete cascade,key text,data text,primary key(s,key));
          create table if not exists model(s integer references style on delete cascade,v integer,data text,primary key(s,v));
          create table if not exists record(s integer references style on delete cascade,key text,data text,primary key(s,key));
          create table if not exists history(id integer primary key,s integer,key text,path text,old blob,new text,batch text,prior text,done integer);
          create table if not exists cache(key text primary key,data text);
          create table if not exists pref(key text primary key,data text);
          pragma user_version=1;
        """)
        if not self.styles():
            self.create("개인 스타일")

    @serialized
    def styles(self):
        return dict(self.db.execute("select id,name from style order by id"))

    @serialized
    def create(self, name):
        if not name.strip():
            raise ValueError("이름이 필요합니다")
        with self.db:
            return self.db.execute(
                "insert into style(name,config) values(?,?)",
                (name.strip(), encode(xmp.defaults())),
            ).lastrowid

    @serialized
    def rename(self, s, name):
        if not name.strip():
            raise ValueError("빈 이름")
        with self.db:
            self.db.execute("update style set name=? where id=?", (name.strip(), s))

    @serialized
    def delete(self, s):
        if len(self.styles()) <= 1:
            raise ValueError("스타일 하나는 남겨주세요")
        with self.db:
            self.db.execute("delete from style where id=?", (s,))

    @serialized
    def config(self, s):
        return json.loads(
            self.db.execute("select config from style where id=?", (s,)).fetchone()[0]
        )

    @serialized
    def configure(self, s, config):
        validate_config(config)
        with self.db:
            self.db.execute("update style set config=? where id=?", (encode(config), s))

    @serialized
    def get(self, table, key, default=None):
        row = self.db.execute(
            f"select data from {table} where key=?", (key,)
        ).fetchone()
        return json.loads(row[0]) if row else default

    @serialized
    def put(self, table, key, data):
        with self.db:
            self.db.execute(
                f"insert or replace into {table} values(?,?)", (key, encode(data))
            )

    @serialized
    def rows(self, s):
        return [
            json.loads(r[0])
            for r in self.db.execute(
                "select data from sample where s=? order by key", (s,)
            )
        ]

    @serialized
    def add(self, s, rows):
        with self.db:
            for r in rows:
                prev = self.db.execute(
                    "select data from sample where s=? and key=?", (s, r["id"])
                ).fetchone()
                if prev:
                    r["session"] = json.loads(prev[0])["session"]
                self.db.execute(
                    "insert or replace into sample values(?,?,?)",
                    (s, r["id"], encode(r)),
                )

    @serialized
    def versions(self, s):
        return {
            v: json.loads(data)
            for v, data in self.db.execute(
                "select v,data from model where s=? order by v", (s,)
            )
        }

    @serialized
    def current(self, s):
        return self.db.execute("select active from style where id=?", (s,)).fetchone()[
            0
        ]

    @serialized
    def activate(self, s, v):
        if v not in self.versions(s):
            raise ValueError("모델 없음")
        with self.db:
            self.db.execute("update style set active=? where id=?", (v, s))

    @serialized
    def save_model(self, s, m):
        v = len(self.versions(s)) + 1
        with self.db:
            self.db.execute("insert into model values(?,?,?)", (s, v, encode(m)))
            if m["accepted"]:
                self.db.execute("update style set active=? where id=?", (v, s))
        return v

    @serialized
    def record(self, s, key):
        r = self.db.execute(
            "select data from record where s=? and key=?", (s, key)
        ).fetchone()
        return json.loads(r[0]) if r else None

    @serialized
    def has_record(self, key):
        return self.db.execute(
            "select 1 from record where key=?", (key,)
        ).fetchone() is not None

    @serialized
    def apply(self, s, row, batch, indexes=None):
        path = xmp.sidecar(row["path"], indexes)
        old = xmp.read(path)
        if xmp.digest(old) != row["hash"]:
            raise ValueError("분석 이후 XMP가 변경됨")
        new = xmp.render(old, row["edits"])
        key = row["id"]
        rec = dict(generated=xmp.values(new), model=self.current(s))
        prior = self.record(s, key)
        with self.db:
            i = self.db.execute(
                "insert into history(s,key,path,old,new,batch,prior,done) values(?,?,?,?,?,?,?,0)",
                (s, key, str(path), old, xmp.digest(new), batch, encode(prior)),
            ).lastrowid
        xmp.replace(path, old, new)
        with self.db:
            self.db.execute(
                "insert or replace into record values(?,?,?)", (s, key, encode(rec))
            )
            self.db.execute("update history set done=1 where id=?", (i,))

    @serialized
    def undo(self):
        latest = self.db.execute(
            "select batch from history where done>=0 order by id desc limit 1"
        ).fetchone()
        if not latest:
            raise ValueError("복원할 작업 없음")
        errors = []
        count = 0
        for i, s, key, path, old, new, prior, done in self.db.execute(
            "select id,s,key,path,old,new,prior,done from history where batch=? and done>=0 order by id desc",
            latest,
        ):
            p = Path(path)
            try:
                if p.suffix.lower() != ".xmp" or not p.parent.is_dir():
                    raise ValueError("경로 확인 필요")
                current = xmp.read(p)
                if xmp.digest(current) == new:
                    xmp.replace(p, current, old)
                    count += 1
                elif current != old:
                    raise ValueError("외부 변경 · 덮어쓰지 않음")
                with self.db:
                    if done:
                        self.db.execute(
                            "delete from record where s=? and key=?", (s, key)
                        )
                        if json.loads(prior) and s in self.styles():
                            self.db.execute(
                                "insert into record values(?,?,?)", (s, key, prior)
                            )
                    self.db.execute("update history set done=-1 where id=?", (i,))
            except (OSError, ValueError) as e:
                errors.append(f"{p}: {e}")
        return count, errors

    @serialized
    def export(self, s):
        return dict(
            name=self.styles()[s],
            config=self.config(s),
            active=self.current(s),
            rows=self.rows(s),
            models=list(self.versions(s).values()),
            records=dict(
                self.db.execute("select key,data from record where s=?", (s,))
            ),
        )

    @serialized
    def import_style(self, d, name):
        validate_config(d["config"])
        if d["active"] is not None and not 1 <= d["active"] <= len(d["models"]):
            raise ValueError("버전 오류")
        s = self.db.execute(
            "insert into style(name,config,active) values(?,?,?)",
            (name, encode(d["config"]), d["active"]),
        ).lastrowid
        for table, pairs in [
            ("sample", ((r["id"], encode(r)) for r in d["rows"])),
            ("model", enumerate(map(encode, d["models"]), 1)),
            ("record", d["records"].items()),
        ]:
            self.db.executemany(
                f"insert into {table} values(?,?,?)", ((s, k, v) for k, v in pairs)
            )
        return s

    @serialized
    def backup(self, path, ids=None, raws=()):
        if path.suffix.lower() != ".lraibackup" or path.exists():
            raise ValueError("새 .lraibackup 이름을 선택하세요")
        data = dict(
            schema=1,
            features=VERSION,
            styles=[self.export(s) for s in ids or self.styles()],
        )
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                checks = {}

                def write(name, b):
                    z.writestr(name, b)
                    checks[name] = xmp.digest(b)

                write("database.json", encode(data).encode())
                for i, d in enumerate(data["styles"]):
                    for j, m in enumerate(d["models"]):
                        write(f"{i}/{j}.onnx", graph(m["w"], m["b"]))
                for i, p in enumerate(raws):
                    if p.suffix.lower() in xmp.RAW:
                        z.write(p, f"raw/{i}/{p.name}")
                z.writestr("sha256.json", encode(checks))
            if os.name == "nt":
                tmp.rename(path)
            else:
                os.link(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)

    @serialized
    def restore(self, path):
        with zipfile.ZipFile(path) as z:
            if z.testzip() is not None:
                raise ValueError("손상된 백업")
            checks = json.loads(z.read("sha256.json"))
            data = json.loads(z.read("database.json"))
            if data["schema"] != 1 or data["features"] != VERSION:
                raise ValueError("다른 버전 · 새 특징에는 원본 필요")
            expected = {"database.json"} | {
                f"{i}/{j}.onnx"
                for i, d in enumerate(data["styles"])
                for j in range(len(d["models"]))
            }
            if set(checks) != expected or any(
                xmp.digest(z.read(k)) != v for k, v in checks.items()
            ):
                raise ValueError("무결성 오류")
        with self.db:
            for d in data["styles"]:
                name = d["name"]
                while name in self.styles().values():
                    name += " (복원)"
                self.import_style(d, name)


def validate_config(settings):
    if set(settings) != set(xmp.FIELDS):
        raise ValueError("항목 불일치")
    for k, (_, power, a, b) in settings.items():
        lo, hi = xmp.LIMITS[k]
        if not (0 <= power <= 1 and lo <= a <= b <= hi):
            raise ValueError("범위 오류 " + k)


def signature(path):
    st = path.stat()
    return hashlib.sha256(
        encode(
            [str(path), st.st_size, st.st_mtime_ns, st.st_ctime_ns, VERSION, CACHE_REVISION]
        ).encode()
    ).hexdigest()

