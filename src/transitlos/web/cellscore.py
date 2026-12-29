"""The score of every cell of a pack under one scoring, in Python: the same numbers as the page's own code (``frontend/score.js``, ``bake_los.js``).

A cell's value is the best, over its stations and their profiles, of the stop score times the share kept after walking to the station; the optional output
transform (the city science score) is applied last, and the result is on the 0 to 100 scale.
"""
from __future__ import annotations

from typing import Union

import gzip
import json
from pathlib import Path

import numpy as np


def read_array(web: Path, name: str, dtype: type) -> np.ndarray:
    """A binary file of a page data folder, plain or gzipped."""
    f = Path(web) / name
    raw = f.read_bytes() if f.is_file() else gzip.decompress((Path(web) / (name + ".gz")).read_bytes())
    return np.frombuffer(raw, dtype=dtype)


def _best_by_mode(ss: np.ndarray, mode: np.ndarray) -> tuple:
    """``(scores, modes)`` of every station's best profile of each mode (the walk only depends on the mode and grows with the score, so no other profile can be a cell's best)."""
    m = np.clip(mode, 0, 2)
    out = np.stack([np.where(m == j, ss, 0.0).max(1) for j in range(3)], 1)
    return out, np.broadcast_to(np.arange(3), out.shape)


def cell_scores(web_dir: Union[str, Path], params: dict, chunk: int = 200_000, profiles: dict | None = None, rows: np.ndarray | None = None) -> np.ndarray:
    """Score (float32, 0 to 100) of every cell of the pack in ``web_dir`` under ``params`` (a ScoreParams JSON dict).

    Args:
        web_dir: Folder of the area's pack (``<city>/web/<city>``).
        params: Scoring parameters (the dict of ``ScoreParams.to_json``, curve specs allowed).
        chunk: Cells scored at a time (memory).
        profiles: optional stop profiles ``{md, hh, vv, np}`` of a scenario (``scenario_profiles``) instead of the pack's own.
        rows: optional indices of the cells to score (a sample); the result has one value per index.

    Returns:
        float32 array, one value per cell, in the pack's order.
    """
    from transitlos.scoring import curve_specs as C
    from transitlos.scoring import params as S

    web = Path(web_dir)
    meta = json.loads((web / "meta.json").read_text())
    n_s, n_p, n_c, k_slots = int(meta["S"]), int(meta["P"]), int(meta["nc"]), int(meta["K"])
    p = S.ScoreParams.from_json(json.dumps(params))
    if p.curve_specs:
        p = C.with_specs(p, p.curve_specs)
    pr = profiles or {}
    mode = (pr["md"] if "md" in pr else read_array(web, "stop_mode.bin", np.int8)).astype(np.int64)
    h = (pr["hh"] if "hh" in pr else read_array(web, "stop_h.bin", np.float32)).astype(np.float64)
    v = (pr["vv"] if "vv" in pr else read_array(web, "stop_v.bin", np.float32)).astype(np.float64)
    nprof = pr["np"] if "np" in pr else read_array(web, "stop_np.bin", np.int32)
    station = read_array(web, "cell_station.bin", np.int32).reshape(n_c, k_slots)
    dist = read_array(web, "cell_dist.bin", np.uint16).reshape(n_c, k_slots).astype(np.float64)
    if rows is not None:
        station, dist, n_c = station[rows], dist[rows], len(rows)
    ss = S.stop_score(np.where(mode < 0, 0, mode), h, v, p).reshape(n_s, n_p)
    mode2 = mode.reshape(n_s, n_p)
    valid_profile = np.arange(n_p)[None, :] < nprof[:, None]
    ss = np.where(valid_profile, ss, 0.0)
    ss, mode3 = _best_by_mode(ss, mode2)
    out = np.zeros(n_c, dtype=np.float64)
    for a in range(0, n_c, chunk):
        st = station[a:a + chunk]
        ok = st >= 0
        q = np.where(ok[:, :, None], ss[np.where(ok, st, 0)], 0.0)     # [c, K, 3] best score of each slot's station per mode
        i = np.nonzero(q > 0)
        val = np.zeros(q.shape)
        qi = q[i]
        val[i] = qi * S.walk_decay(dist[a:a + chunk][i[0], i[1]], qi, i[2], p)
        out[a:a + chunk] = val.reshape(len(st), -1).max(axis=1)
    ot = p.out_transform
    if ot and ot.get("kind") == "log1p":
        out = np.log1p(out / ot["eps"]) / ot["ref"]
        out = np.minimum(out, 1.0)     # the level of service ends at 100 where the stop scores go on (a speed score above 1)
    return (out * 100.0).astype(np.float32)


def stop_values(web_dir: Union[str, Path], params: dict, station: np.ndarray, dist: np.ndarray, profiles: dict, chunk: int = 200_000) -> np.ndarray:
    """The value of every station slot of every cell (float32, the shape of ``station``): the best of the station's profiles after the walk to it, before the output transform."""
    from transitlos.scoring import curve_specs as C
    from transitlos.scoring import params as S

    p = S.ScoreParams.from_json(json.dumps(params))
    if p.curve_specs:
        p = C.with_specs(p, p.curve_specs)
    n_s = len(profiles["np"])
    mode = profiles["md"].astype(np.int64)
    n_p = len(mode) // n_s
    ss = S.stop_score(np.where(mode < 0, 0, mode), profiles["hh"].astype(np.float64), profiles["vv"].astype(np.float64), p).reshape(n_s, n_p)
    ok_p = np.arange(n_p)[None, :] < profiles["np"][:, None]
    ss, m = _best_by_mode(np.where(ok_p, ss, 0.0), mode.reshape(n_s, n_p))
    out = np.zeros(station.shape, np.float32)
    for a in range(0, len(station), chunk):
        st = station[a:a + chunk]
        ok = st >= 0
        ix = np.where(ok, st, 0)
        q = ss[ix]
        d = np.broadcast_to(dist[a:a + chunk][:, :, None].astype(np.float64), q.shape)
        out[a:a + chunk] = np.where(ok, (q * S.walk_decay(d, q, m[ix], p)).max(2), 0.0)
    return out


def scenario_profiles(web_dir: Union[str, Path], name: str) -> dict:
    """The stop profiles ``{md, hh, vv, np}`` of the scenario ``name`` of the pack's ``scen_pack.bin``."""
    import json as _json

    raw = read_array(Path(web_dir), "scen_pack.bin", np.uint8).tobytes()
    hl = int(np.frombuffer(raw[:4], np.uint32)[0])
    h = _json.loads(raw[4:4 + hl])
    o, n = 4 + hl, h["S"] * h["P"]
    out = {}
    for nm in h["names"]:
        md = np.frombuffer(raw, np.int8, n, o); o += n
        hh = np.frombuffer(raw, np.float32, n, o); o += 4 * n
        vv = np.frombuffer(raw, np.float32, n, o); o += 4 * n
        npr = np.frombuffer(raw, np.int32, h["S"], o); o += 4 * h["S"]
        out[nm] = {"md": md, "hh": hh, "vv": vv, "np": npr}
    return out[name]


def scenario_names(web_dir: Union[str, Path]) -> list:
    """The scenario names of the pack's ``scen_pack.bin``."""
    import json as _json

    raw = read_array(Path(web_dir), "scen_pack.bin", np.uint8).tobytes()
    hl = int(np.frombuffer(raw[:4], np.uint32)[0])
    return _json.loads(raw[4:4 + hl])["names"]
