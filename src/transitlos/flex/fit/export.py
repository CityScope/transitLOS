"""A fitted score as the map's scoring: curves as tables, the mode factors, and the output transform, so a flex map shows the fitted score.

`score_params(model)` returns `transitlos.flex.scoring.ScoreParams` (JSON for the map's presets). The map takes the best of a cell's items, so
only models with `cell_agg="max"` can be shown. The score is the model's own: the reference service scores 1 (the map shows 100 for it), capped at 100.
"""
from __future__ import annotations

import math

import numpy as np
import torch

from .model import ScoreModel

WALK_SPEED = 1.3   # m/s, the map's


def score_params(model: ScoreModel):
    """Convert a fitted ``model`` to the ``ScoreParams`` of the map (only best-of-cell models)"""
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
    out = {"kind": "log1p", "eps": float(math.exp(model.leps.item())), "ref": float(model.score_ref())} if sp.transform == "log1p" else None
    from transitlos.flex.scoring import Curve

    return ScoreParams(mrc=(float(mode[0]), float(mode[1]), 1.0), walk_speed=WALK_SPEED, plateau_m=sp.walk_floor_m, t0_base=(t0, t0, t0), k=0.0, agg="product",
                       headway_curve=Curve(kind="table", lo=1.0, hi=1440.0, scale="log", y=tuple(r(head))),
                       speed_curve=Curve(kind="table", lo=0.0, hi=120.0, scale="lin", y=tuple(r(speed))),
                       walk_curve=Curve(kind="table", lo=0.0, hi=6.0, scale="lin", y=tuple(r(walk))), out_transform=out)


def preset(model: ScoreModel, name: str) -> dict:
    """An entry of the map's `flex_presets.json`: `{"name", "params", "gamma"}`."""
    import json

    return {"name": name, "params": json.loads(score_params(model).to_json()), "gamma": 1.0}
