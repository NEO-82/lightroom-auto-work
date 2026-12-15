from collections import Counter

import numpy as np
import torch

from .hardware import CPU, Predictor, step
from .photos import VERSION
from .xmp import FIELDS

SCALE = np.array([800, 15, 25, 25, 0.3, 20, 20, 20, 15, 15])


def labels(row):
    y = row["y"]
    return [
        y.get(k, np.nan) if i >= 2 or y.get("WhiteBalance") == "Custom" else np.nan
        for i, k in enumerate(FIELDS)
    ]


def fit(train, device, batch, progress):
    x = np.array([r["x"] for r in train], np.float32)
    y = np.array([labels(r) for r in train], np.float32)
    mask = np.isfinite(y)
    count = mask.sum(0)
    if max(count) < 4:
        raise ValueError("학습 세션에 같은 항목의 유효한 값이 4개 이상 필요합니다.")
    mean = x.mean(0)
    sd = x.std(0).clip(0.03)
    base = np.nansum(y, 0) / count.clip(1)
    tx, ty, tm = [
        torch.tensor(a, dtype=torch.float32, device=device)
        for a in ((x - mean) / sd, np.nan_to_num((y - base) / SCALE), mask)
    ]
    w = torch.zeros((x.shape[1], len(FIELDS)), requires_grad=True, device=device)
    b = torch.zeros(len(FIELDS), requires_grad=True, device=device)
    for epoch in range(60):
        progress(epoch, 60)
        for start in range(0, len(x), batch):
            sl = slice(start, start + batch)
            loss = step(w, b, tx[sl], ty[sl], tm[sl])
        if not np.isfinite(loss.cpu().item()):
            raise ValueError("학습 발산")
    progress(60, 60)
    weight = w.detach().cpu().numpy() * SCALE / sd[:, None]
    bias = base + b.detach().cpu().numpy() * SCALE - mean @ weight
    return dict(
        w=weight.astype("float32").tolist(),
        b=bias.astype("float32").tolist(),
        mean=mean.tolist(),
        sd=sd.tolist(),
        count=count.tolist(),
        features=VERSION,
    )


def evaluate(model, test, hw):
    predictor = Predictor(model, hw)
    batch = hw.plan["batch"]
    y = np.vstack(
        [
            predictor([r["x"] for r in test[i : i + batch]])
            for i in range(0, len(test), batch)
        ]
    )
    diff = np.abs(y - np.array([labels(r) for r in test]))
    return {
        k: float(np.nanmean(diff[:, i]))
        for i, k in enumerate(FIELDS)
        if model["count"][i] >= 4 and np.isfinite(diff[:, i]).sum() >= 2
    }


def train(rows, old, hw, progress):
    groups = sorted({r["session"] for r in rows})
    if len(groups) < 2:
        raise ValueError(
            "다른 촬영 세션을 추가하세요. 학습과 검증에 최소 두 세션이 필요합니다."
        )
    counts = Counter(r["session"] for r in rows)
    held = (
        old["held"]
        if old
        else min(
            groups,
            key=lambda g: (
                counts[g] < 2 or len(rows) - counts[g] < 4,
                abs(counts[g] - len(rows) * 0.2),
            ),
        )
    )
    a = [r for r in rows if r["session"] != held]
    v = [r for r in rows if r["session"] == held]
    if len(a) < 4 or len(v) < 2:
        raise ValueError("학습 4장, 독립 검증 2장 이상 필요")
    try:
        model = fit(a, hw.training[hw.train], hw.plan["batch"], progress)
    except (RuntimeError, MemoryError) as e:
        if hw.train == CPU:
            raise
        hw.errors.append(str(e))
        hw.train = CPU
        model = fit(a, "cpu", 16, progress)
    mae = evaluate(model, v, hw)
    if not mae:
        raise ValueError("검증 가능한 공통 보정 항목 부족")
    previous = evaluate(old, v, hw) if old else {}
    accepted = (not old or set(old["mae"]) <= set(mae)) and all(
        k in mae and mae[k] <= err + 1e-5 for k, err in previous.items()
    )
    model.update(
        mae=mae,
        held=held,
        validation=len(v),
        size=len(a),
        previous=previous,
        accepted=accepted,
    )
    return model


def propose(rows, model, settings, hw):
    predict = Predictor(model, hw)
    batch = hw.plan["batch"]
    ordered = sorted(rows, key=lambda r: (r["meta"]["camera"], r["meta"]["time"] or 0))
    last = None
    for start in range(0, len(rows), batch):
        block = ordered[start : start + batch]
        for row, y in zip(block, predict([r["x"] for r in block])):
            x = np.asarray(row["x"])
            m = row["meta"]
            review = []
            if model["size"] < 30 or model["validation"] < 10:
                review.append("검증 표본 부족")
            if np.max(np.abs((x - model["mean"]) / model["sd"])) > 4:
                review.append("학습 분포 밖")
            if x[8] < 0.09 or x[11] > 0.08 or np.ptp(x[:3]) > 0.22:
                review.append("특수 조명")
            if last is not None:
                prev, z = last
                pm = prev["meta"]
                if (
                    m["time"]
                    and pm["time"]
                    and m["camera"] == pm["camera"]
                    and m["flash"] == pm["flash"]
                    and m["time"] - pm["time"] <= 12
                    and np.linalg.norm(x[:6] - prev["x"][:6]) < 0.12
                ):
                    y[[0, 1, 8, 9]] = y[[0, 1, 8, 9]] * 0.8 + z[[0, 1, 8, 9]] * 0.2
            last = row, y
            edits = {}
            for i, k in enumerate(FIELDS):
                enable, power, low, high = settings[k]
                if not enable or not power or k not in model["mae"]:
                    continue
                if model["mae"][k] > SCALE[i]:
                    review.append(k + " 오차 큼")
                    continue
                if i < 2 and power < 1 and k not in row["before"]:
                    review.append("WB 기준 없음")
                    continue
                base = row["before"].get(k, 0)
                val = base + (float(y[i]) - base) * power
                if i == 2 and x[11] > 0.02:
                    val = min(base, val)
                edits[k] = round(float(np.clip(val, low, high)), 2 if i == 4 else 0)
            row.update(
                edits=edits, review=review or ([] if edits else ["보정 가능 항목 없음"])
            )
            yield row
