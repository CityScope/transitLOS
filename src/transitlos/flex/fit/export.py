"""A fitted score as the map's scoring: curves as tables, the mode factors, and the output transform, so a flex map shows the fitted score.

`score_params(model, p95)` returns `transitlos.flex.scoring.ScoreParams` (JSON for the map's presets). The map takes the best of a cell's items, so
only models with `cell_agg="max"` can be shown; the unit's mean of cell scores is the map's own way of summarising cells. `reference_p95` is the
population-weighted 95th percentile of the cells' scores over all the data the score is meant to compare (the score is 100 * s / P95, capped).
"""
from __future__ import annotations

import math

import numpy as np
import torch

from .data import FitData
from .model import ScoreModel

WALK_SPEED = 1.3   # m/s, the map's


def reference_p95(model: ScoreModel, datas: list[FitData], q: float = 0.95) -> float:
    """The population-weighted q-quantile of the cell scores of all `datas` (their cells pooled)."""
    s, p = [], []
    for d in datas:
        t = d.tensors("cpu")
        with torch.no_grad():
            s.append(model.cell_score(t).numpy())
        p.append(t.cell_pop.numpy())
    s, p = np.concatenate(s), np.concatenate(p)
    o = np.argsort(s)
    return float(s[o][np.searchsorted(np.cumsum(p[o]) / p.sum(), q)])


def score_params(model: ScoreModel, p95: float):
    from transitlos.flex.scoring import ScoreParams

    sp = model.spec
    if sp.cell_agg != "max":
        raise ValueError("the map shows the best of a cell's items: only models with cell_agg='max' can be exported")
    hg = np.exp(np.linspace(0.0, math.log(1440.0), 256))
    vg = np.linspace(0.0, 120.0, 241)
    t0 = 10.0
    ug = np.linspace(0.0, 6.0, 241)
    with torch.no_grad():
        head = torch.exp(model.logH(torch.as_tensor(hg, dtype=torch.float32))).numpy()
        speed = torch.exp(model.logS(torch.as_tensor(np.clip(vg, 0.5, sp.v_top), dtype=torch.float32))).numpy()
        walk = torch.exp(model.logW(torch.as_tensor(sp.walk_floor_m + ug * t0 * WALK_SPEED * 60.0, dtype=torch.float32))).numpy()
        mode = torch.exp(model.lm()).numpy()
    r = lambda a: [round(float(x), 5) for x in a]  # noqa: E731
    out = {"kind": "log1p", "eps": float(math.exp(model.leps.item())), "ref": float(p95)} if sp.transform == "log1p" else None
    from transitlos.flex.scoring import Curve

    return ScoreParams(mrc=(float(mode[0]), float(mode[1]), 1.0), walk_speed=WALK_SPEED, plateau_m=sp.walk_floor_m, t0_base=(t0, t0, t0), k=0.0, agg="product",
                       headway_curve=Curve(kind="table", lo=1.0, hi=1440.0, scale="log", y=tuple(r(head))),
                       speed_curve=Curve(kind="table", lo=0.0, hi=120.0, scale="lin", y=tuple(r(speed))),
                       walk_curve=Curve(kind="table", lo=0.0, hi=6.0, scale="lin", y=tuple(r(walk))), out_transform=out)


def preset(model: ScoreModel, name: str, p95: float) -> dict:
    """An entry of the map's `flex_presets.json`: `{"name", "params", "gamma"}`."""
    import json

    return {"name": name, "params": json.loads(score_params(model, p95).to_json()), "gamma": 1.0}
