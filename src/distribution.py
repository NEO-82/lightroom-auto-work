"""Model-only release packages. Never include source photos or sample rows."""
import hashlib
import json
import math
from pathlib import Path

from . import xmp
from .photos import VERSION

EXT = ".lraimodel"
MAX_BYTES = 1024 * 1024
FIELDS = ("w", "b", "mean", "sd", "count", "features", "size", "validation", "mae")

def canonical(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf8")

def digest(data):
    return hashlib.sha256(canonical(data)).hexdigest()

def validate(data):
    if set(data) != {"schema", "features", "name", "config", "model", "source_version"} or data["schema"] != 1 or data["features"] != VERSION:
        raise ValueError("지원하지 않는 AI 모델 형식")
    if not isinstance(data["name"], str) or not data["name"].strip() or len(data["name"]) > 150:
        raise ValueError("스타일 이름 오류")
    from .store import validate_config
    validate_config(data["config"])
    m = data["model"]
    if set(m) != set(FIELDS) or m["features"] != VERSION:
        raise ValueError("모델 특징 버전 불일치")
    n = len(xmp.FIELDS)
    def vector(a, size, positive=False):
        if not isinstance(a, list) or len(a) != size or not all(type(v) in (int,float) and math.isfinite(v) and (not positive or v > 0) for v in a):
            raise ValueError("모델 벡터 오류")
    if not isinstance(m["w"],list) or len(m["w"]) != 23:
        raise ValueError("모델 가중치 오류")
    for a in m["w"]:
        vector(a,n)
    for k, size in (("b",n),("mean",23),("sd",23),("count",n)):
        vector(m[k],size,k=="sd")
    for k in ("size","validation"):
        if type(m[k]) is not int or m[k] < 1:
            raise ValueError("검증 정보 오류")
    if not isinstance(m["mae"],dict) or not m["mae"] or not set(m["mae"]) <= set(xmp.FIELDS):
        raise ValueError("보정 항목 오류")
    if not all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in m["mae"].values()):
        raise ValueError("모델 오차 정보 오류")
    if type(data["source_version"]) is not int or data["source_version"]<1:
        raise ValueError("모델 버전 오류")
    return data

def read(path):
    path=Path(path)
    if path.suffix.lower()!=EXT or path.stat().st_size>MAX_BYTES:
        raise ValueError("잘못된 AI 모델 파일")
    envelope=json.loads(path.read_text("utf8"))
    data=validate(envelope["data"])
    if digest(data)!=envelope["sha256"]:
        raise ValueError("모델 무결성 오류")
    return data, envelope["sha256"]

def export(store, style, path):
    version=store.current(style)
    if not version:
        raise ValueError("먼저 검증된 AI를 학습하세요.")
    model=store.versions(style)[version]
    data=validate(dict(schema=1,features=VERSION,name=store.styles()[style],config=store.config(style),
                       source_version=version,model={k:model[k] for k in FIELDS}))
    path=Path(path)
    if path.suffix.lower()!=EXT:
        raise ValueError("파일 확장자 오류")
    with path.open("xb") as f:
        f.write(canonical(dict(data=data,sha256=digest(data))))

def install(store, path):
    data, token=read(path)
    old=store.get("pref","deployment:"+token)
    if old in store.styles():
        return old
    name=data["name"]+" (배포 AI)"
    while name in store.styles().values():
        name+=" · 새 버전"
    model=dict(data["model"],accepted=True,deployment_only=True)
    with store.lock, store.db:
        s=store.import_style(dict(config=data["config"],active=1,rows=[],models=[model],records={}),name)
        store.put("pref","deployment:"+token,s)
        store.put("pref","deployment-only:"+str(s),True)
    return s

def is_deployment(store, style):
    active = store.current(style)
    return bool(active and store.versions(style)[active].get("deployment_only"))
