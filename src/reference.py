"""Offline, closed-loop matching of Lightroom-rendered sRGB proofs."""
import math
import os
import re
import shutil
import time
import uuid
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

FIELDS = ("Temperature", "Tint", "Highlights2012", "Shadows2012", "Exposure2012")
LIMITS = (500, 9, 20, 20, 0.30)
READY = re.compile(r"ready_(\d+)_(\d+)_(\d+)_(-?\d+)_(-?\d+)_(-?\d+)_(-?\d+)_(-?\d+)")


def analyze(im):
    sample = im.copy()
    sample.thumbnail((320, 320))
    a = np.asarray(sample.convert("RGB"), dtype=float) / 255
    if min(a.shape[:2]) < 16:
        raise ValueError("미리보기 해상도가 너무 작습니다.")
    r, g, b = a.transpose(2, 0, 1)
    y = .213*r + .715*g + .072*b
    lo, mid, hi = np.quantile(y, [.15, .52, .94])
    lit = (y > .16) & (y < .91) & (a.max(2) < .98)
    # Color ranges are weak cues. They do not identify faces or garments.
    neutral = lit & (np.ptp(a, axis=2) < .15)
    skin = lit & (r > g+.024) & (g > b+.013) & (r-b < .34) & (g-b < .17)
    def region(mask):
        if mask.mean() < .025:
            return None
        return np.median(np.stack([y, r-b, (r+b)*.5-g], axis=-1)[mask], axis=0)
    return dict(lo=lo, mid=mid, hi=hi, skin=region(skin), gray=region(neutral),
                clip=float((a.max(2) >= .992).mean()))


def difference(ref, cur):
    pairs = [(ref[k], cur[k], w) for k,w in (("skin", .65), ("gray", .35))
             if ref[k] is not None and cur[k] is not None]
    chroma = np.zeros(2)
    if pairs:
        chroma = sum((a[1:]-b[1:])*w for a,b,w in pairs) / sum(w for _,_,w in pairs)
    light = ref["mid"]-cur["mid"]
    if ref["skin"] is not None and cur["skin"] is not None:
        light = light*.35 + .65*(ref["skin"][0]-cur["skin"][0])
    return np.array([*chroma, ref["hi"]-cur["hi"], ref["lo"]-cur["lo"], light])


def score(ref, cur, wb=True):
    d = difference(ref, cur)
    if not wb:
        d[:2] = 0
    return float(np.abs(d) @ [1.8, 2.3, .42, .28, 1.1] +
                 2.5*max(0., cur["clip"]-ref["clip"]-.003))


def proposal(ref, cur, base, current, strength, exposure, prior=None):
    """Return absolute values, bounded relative to the initial selected photo."""
    d = difference(ref, cur)
    delta = d * [3400, 100, 95, 100, 2.6]
    if prior:
        for i,k in enumerate(FIELDS):
            if k in prior and math.isfinite(prior[k]):
                delta[i] = .8*delta[i] + .2*np.clip(prior[k]-current[i], -LIMITS[i], LIMITS[i])
    if cur["clip"] > ref["clip"]+.005 or cur["hi"] > .97:
        delta[2] = min(delta[2], 0)
        delta[4] = min(delta[4], 0)
    if not exposure:
        delta[4] = 0
    if not (2000 <= current[0] <= 50000) or not d[:2].any():
        delta[:2] = 0
    limit = np.asarray(LIMITS)*strength
    values = np.clip(np.asarray(current)+delta*strength, base-limit, base+limit)
    values = np.clip(values, [0,-150,-100,-100,-5], [50000,150,100,100,5])
    if not exposure:
        values[4] = base[4]
    if base[0]:
        values[0] = max(2000, values[0])
    return tuple(round(float(v), 2 if i == 4 else 0) for i,v in enumerate(values))


def write(path, data):
    tmp = path.with_suffix(".part")
    tmp.write_text(data, encoding="ascii")
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt==4:
                raise
            time.sleep(.01)


def proof(folder):
    files = [p for p in folder.iterdir() if p.suffix.lower() in (".jpg", ".jpeg")]
    if len(files) != 1 or files[0].is_symlink() or folder.is_symlink():
        raise ValueError("Lightroom 미리보기 파일을 확인하세요.")
    with Image.open(files[0]) as im:
        if im.width*im.height > 12000000 or im.format != "JPEG":
            raise ValueError("미리보기 규격 오류")
        return ImageOps.exif_transpose(im).convert("RGB"), files[0].name


class Session:
    def __init__(self, root, strength=.75, exposure=False, prior=None, optics=True, noise=True):
        self.root = Path(root)
        self.path = self.root / uuid.uuid4().hex
        self.path.mkdir(parents=True)
        self.pointer = self.root / "active.txt"
        self.strength, self.exposure, self.prior = strength, exposure, prior
        self.ref = self.base = self.best = None
        self.expected = (1, 0)
        self.total = None
        self.finished = 0
        self.approved = False
        self.paused = self.stopped = False
        if optics:
            (self.path/"copy_optics").touch()
        if noise:
            (self.path/"copy_noise").touch()
        self.heartbeat()
        write(self.pointer, self.path.name)

    def heartbeat(self):
        write(self.path/"alive.txt", str(int(time.monotonic()*1000)))

    def close(self):
        if self.pointer.exists() and self.pointer.read_text("ascii") == self.path.name:
            self.pointer.unlink()
        if (self.path/"end").exists() or not (self.path/"busy").exists():
            shutil.rmtree(self.path, ignore_errors=True)

    def stop(self):
        self.stopped = True
        (self.path/"stop").touch()

    def pause(self, state):
        flag = self.path/"pause"
        if state:
            flag.touch()
        else:
            flag.unlink(missing_ok=True)
        self.paused = state

    def approve(self):
        if self.ref is None or self.stopped or self.approved:
            return
        write(self.path/"accept.txt", "yes")
        self.approved = True

    def poll(self):
        if self.stopped or self.paused:
            return
        if (self.path/"end").exists():
            return ("end", (self.path/"success").exists())
        if self.ref is None:
            if not (self.path/"reference_ready").exists():
                return
            image, name = proof(self.path/"ref")
            self.ref = analyze(image)
            return ("reference", image, name)
        if not self.approved:
            return
        index, step = self.expected
        matches = [p for p in self.path.glob(f"ready_{index}_*")
                   if p.name.split("_")[3:4] == [str(step)]]
        if not matches:
            return
        match = READY.fullmatch(matches[0].name)
        if len(matches) != 1 or not match:
            raise ValueError("중복되거나 손상된 작업 요청")
        i,n,k,t,tint,h,s,ev = map(int, match.groups())
        if not (1 <= i <= n <= 30 and k <= 2 and self.total in (None,n)):
            raise ValueError("사진 수 또는 순서가 바뀌었습니다.")
        self.total = n
        image, name = proof(self.path/f"p{i}_{k}")
        cur = analyze(image)
        current = (t,tint,h,s,ev/100)
        if k == 0:
            self.base, self.best = current, None
            self.use_wb = any(self.ref[key] is not None and cur[key] is not None
                              for key in ("skin", "gray")) and t >= 2000
        quality = score(self.ref, cur, self.use_wb)
        if not self.best or quality < self.best[0] - .0005:
            self.best = (quality, current, image, k)
        finish = k == 2 or self.best[3] != k or quality < .012
        prior = None
        if not finish and k == 0 and self.prior:
            prior = self.prior(self.path/f"source{i}.txt", current)
        target = proposal(self.ref,cur,self.base,current,self.strength,self.exposure,prior)
        finish = finish or target == current
        if finish:
            _, target, image, _ = self.best
            self.expected = (i+1,0)
        else:
            self.expected = (i,k+1)
        cmd = "finish" if finish else "apply"
        if not self.stopped:
            write(self.path/f"reply{i}_{k}.txt", cmd+" "+" ".join(
                str(round(v*(100 if j==4 else 1))) for j,v in enumerate(target)))
        return ("frame", image, name, i, n, k, finish, self.best[3], self.use_wb, bool(prior))
