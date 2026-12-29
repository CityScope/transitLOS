"""The saved literature scores again after a change of :data:`transitlos.scoring.params.DEFAULT`, from the saved stations of every cell: no network search.

    from transitlos.access import rescore
    rescore.cells(folder / "scoring", profiles)               # scores_default.parquet (and params.json)
    rescore.stops(folder / "results" / "stops_by_id.parquet")   # the score columns of a stop table

The search keeps for a cell every station that any reasonable score could prefer, so the stations stay valid.
"""
from __future__ import annotations

from typing import Union

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from ..scoring import params as sp
from . import core

SCORES = ("mrc_score", "speed_score", "frequency_score", "stop_score")
MODES = {"bus": 0, "tram": 1, "rail": 2}


def city_profiles(scoring: Union[str, Path]) -> core.Profiles:
    """The service options of a city's stations, from its ``stop_profiles.parquet``."""
    t = pd.read_parquet(Path(scoring) / "stop_profiles.parquet")
    n = sum(bool(re.fullmatch(r"mode_\d+", c)) for c in t.columns)
    of = lambda name, kind: t[[f"{name}_{j}" for j in range(n)]].to_numpy(kind)   # noqa: E731
    return core.Profiles(of("mode", np.int8), of("h", np.float32), of("v", np.float32))


def cell_scores(scoring: Union[str, Path], profiles: core.Profiles, params: sp.ScoreParams = sp.DEFAULT) -> pd.DataFrame:
    """``h3, los, slot, profile`` of every cell of ``cell_stops.parquet``."""
    t = pd.read_parquet(Path(scoring) / "cell_stops.parquet")
    k = sum(bool(re.fullmatch(r"stop_\d+", c)) for c in t.columns)
    station, dist = (np.ascontiguousarray(t[[f"{n}_{j}" for j in range(k)]].to_numpy()) for n in ("stop", "dist"))
    los, slot, option = core.recompute_cells(station, dist, profiles, params)
    return pd.DataFrame({"h3": t["h3"], "los": los, "slot": slot, "profile": option})


def cells(scoring: Union[str, Path], profiles: core.Profiles, params: sp.ScoreParams = sp.DEFAULT) -> float:
    """Writes ``scores_default.parquet`` again (and the parameters in ``params.json``); returns the mean change in points."""
    f, p = Path(scoring) / "scores_default.parquet", Path(scoring) / "params.json"
    before, now = pd.read_parquet(f), cell_scores(scoring, profiles, params)
    if len(before) != len(now) or not (before["h3"].to_numpy() == now["h3"].to_numpy()).all():
        raise ValueError(f"{f}: not the cells of cell_stops.parquet")
    now.to_parquet(f)
    if p.is_file():
        p.write_text(json.dumps({**json.loads(p.read_text()), "score": json.loads(params.to_json())}, indent=1))
    return float((now["los"] - before["los"]).mean())


def stops(path: Union[str, Path], params: sp.ScoreParams = sp.DEFAULT) -> int:
    """Writes the score columns of a stop table again from its mode, headway and speed; returns how many stops have them."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    t = pq.read_table(path)
    if not {"scoring_mode", "headway_minutes", "avg_speed_kmh", *SCORES} <= set(t.column_names):
        return 0
    d = t.select(["scoring_mode", "headway_minutes", "avg_speed_kmh"]).to_pandas()
    mode, h, v = d["scoring_mode"].map(MODES).to_numpy(float), d["headway_minutes"].to_numpy(float), d["avg_speed_kmh"].to_numpy(float)
    ok = np.isfinite(mode) & np.isfinite(h) & np.isfinite(v)
    m = np.where(ok, mode, 0).astype(int)
    new = (sp.mrc(m, params), sp.speed_score(v, params), sp.headway_score(h, params), sp.stop_score(m, h, v, params))
    for name, x in zip(SCORES, new):
        i = t.column_names.index(name)
        t = t.set_column(i, t.schema.field(i), pa.array(np.where(ok, x, np.nan), from_pandas=True).cast(t.schema.field(i).type))
    pq.write_table(t, path)
    return int(ok.sum())
