"""The Ranking tab of the city maps: one row per place and area, in the same table the country maps use (`ranking_tab`).

`build_place_ranking(out_dir, places, root)` reads, for every place, `<place>/results/stats_data.json` (the cells of its analysis areas), `modal_split.json` (the published transit
share), `network_costs.json` (offer and costs of the network, and of the user's own scenario when one was saved with edits) and `<place>/scoring/share_link.json` (the four factors
that turn the level of service into a transit share), and writes `ranking.json` and `ranking_cols/` in `out_dir`:

- the levels are the areas of a place (``metro`` UN metro area, ``core`` UN core, ``official`` region, ``municipality``): each place appears once in each;
- a row has the score (mean and median over the area's cells for every weight), the published ``transit_share``, the share the level of service predicts (``pred_share``), the
  offer (``vkm``), the cost of the network (``cap``, ``veh``, in million USD at PPP, with ``mf``: its factors to the three moneys of the page), the residents by class of the degree
  of urbanization and score band (``W``, ``S``: what the investment for any goal is computed from), ``sts`` (the level of service each percent of share needs) and ``custom``
  (the cost of the user's scenario, only when the place has one);
- `ranking_cols/`: the census columns the places share (counts summed over the area, shares and densities as population-weighted means), to rank by.
"""
from __future__ import annotations

from typing import Any

import gzip
import json
import os
import re
from typing import Dict, List, Optional, Sequence

import numpy as np

from .build.fields import _disambiguated_field_labels
from .ranking_tab import RANK_COLS, _attach_class_histograms, _sig, _wstats

AREAS = ("metro", "core", "official", "municipality")
LABELS = {"metro": "UN metro area", "core": "UN urban core", "official": "Region", "municipality": "Municipality"}


def _read(path: str) -> Any:
    return json.load(open(path, encoding="utf-8")) if os.path.isfile(path) else None


def _predicted(link: Optional[dict], los: np.ndarray, pop: np.ndarray) -> Optional[float]:
    """The people-weighted mean of the share the place's link gives each cell (`score_to_share`: the share at a level of service of 0, 1, ... 100)."""
    tab = link.get("score_to_share") if link else None
    if not tab:
        return None
    ok = np.isfinite(los) & np.isfinite(pop) & (pop > 0)
    if not ok.any():
        return None
    share = np.interp(np.clip(los[ok], 0, 100), np.arange(len(tab)), np.asarray(tab, dtype=float))
    return float(np.average(share, weights=pop[ok]))


def _row(place: dict, area: str, d: dict, ms: Optional[dict], nc: Optional[dict], link: Optional[dict], weights: Sequence[str]) -> Optional[dict]:
    v = np.asarray(d["level_of_service"], dtype=float)
    row = {"name": place["label"], "id": place["key"], "i": 0}
    zero = np.zeros(len(v), dtype=int)
    for c in weights:
        w = np.ones(len(v)) if c == "unweighted" else np.asarray(d[c], dtype=float)
        mean, med, tot = _wstats(v, w, zero, 1)
        if np.isfinite(mean[0]):
            row["w_" + c], row["mean_" + c], row["median_" + c] = round(float(tot[0]), 1), round(float(mean[0]), 2), round(float(med[0]), 2)
    if "mean_population" not in row:
        return None
    if ms and ms.get(area) and ms[area].get("transit_share") is not None:
        row["transit_share"] = round(float(ms[area]["transit_share"]), 4)
    pred = _predicted(link, v, np.asarray(d["population"], dtype=float))
    if pred is not None:
        row["pred_share"] = round(pred, 4)
    if link and link.get("share_to_score"):
        row["sts"] = link["share_to_score"]
    a = ((nc or {}).get("areas") or {}).get(area, {}).get("all")
    if a:
        row["vkm"] = float(a["offer"]) / float((nc or {}).get("year_factor") or 321.0)   # vehicle-km of a day
        cons, veh = a.get("construction"), a.get("vehicle_capital")
        if cons and cons.get("price"):
            row["cap"], row["veh"] = float(cons["price"]), float((veh or {}).get("price") or 0.0)
            row["mf"] = {"real": 1e6 * cons["real"] / cons["price"], "price": 1e6, "income": cons["income"] / cons["price"]}
        cu = (((nc or {}).get("scenarios") or {}).get("custom") or {}).get(area)
        if cu:
            row["custom"] = {k: cu[k] for k in ("real", "price", "income") if cu.get(k) is not None}
    _attach_class_histograms([row], d, zero, 1, v)
    return row


def _finite(x: Any) -> Any:
    """The value with every NaN / infinity replaced by None (a bare NaN in the file is not JSON: the browser's parser fails and the tab stays empty)."""
    if isinstance(x, float):
        return x if np.isfinite(x) else None
    if isinstance(x, dict):
        return {k: _finite(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_finite(v) for v in x]
    return x


def build_place_ranking(out_dir: str, places: Sequence[dict], root: str, weight_cols: Sequence[str] = (), columns: Sequence[str] = ()) -> str:
    """Writes `ranking.json` and `ranking_cols/` for the places (``[{"key", "label"}]``, folders under ``root``).

    Args:
        out_dir: Folder of the files (the page fetches `ranking.json` from it).
        places: The places, each once.
        root: Folder holding one folder per place key.
        weight_cols: Count columns offered as weights next to the population and "unweighted" (those every place has).
        columns: Census columns to rank by (counts and relative columns).

    Returns:
        Path of `ranking.json`.
    """
    from .build import is_relative_field

    levels: Dict[str, List[dict]] = {a: [] for a in AREAS}
    cols_acc: Dict[str, Dict[str, list]] = {a: {} for a in AREAS}
    have_w: Optional[set] = None
    for p in places:
        base = os.path.join(root, p["key"])
        stats = _read(os.path.join(base, "results", "stats_data.json"))
        if not stats:
            continue
        ms, nc, link = _read(os.path.join(base, "results", "modal_split.json")), _read(os.path.join(base, "results", "network_costs.json")), _read(os.path.join(base, "scoring", "share_link.json"))
        for a in AREAS:
            d = stats.get(a)
            if not d or "level_of_service" not in d or "population" not in d:
                continue
            w = ["population", "unweighted"] + [c for c in weight_cols if c in d]
            r = _row(p, a, d, ms, nc, link, w)
            if r is None:
                continue
            levels[a].append(r)
            have_w = set(w) if have_w is None else have_w & set(w)
            pop = np.nan_to_num(np.asarray(d["population"], dtype=float), nan=0.0)
            for c in columns:
                if c == "network_value_musd":   # the value of the network (infrastructure and vehicles, million USD): a count, so "per 1k population" gives the value per 1,000 residents
                    cols_acc[a].setdefault(c, []).append((float(r["cap"]), 1.0) if r.get("cap") else None)
                    continue
                x = d.get(c)
                if x is None:
                    cols_acc[a].setdefault(c, []).append(None)
                    continue
                x = np.asarray(x, dtype=float)
                fin = np.isfinite(x)
                if is_relative_field(c):
                    wt = np.where(fin, pop, 0.0)
                    cols_acc[a].setdefault(c, []).append((float((np.where(fin, x, 0.0) * wt).sum() / wt.sum()), 1.0) if wt.sum() > 0 else None)
                else:
                    cols_acc[a].setdefault(c, []).append((float(x[fin].sum()), 1.0) if fin.any() else None)
    weights = [c for c in ["population", "unweighted", *weight_cols] if have_w and c in have_w]
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "ranking.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(_finite({"levels": {a: r for a, r in levels.items() if r}, "weights": weights, "money": None}), f, separators=(",", ":"), allow_nan=False)
    cdir = os.path.join(out_dir, RANK_COLS)
    cols = [c for c in columns if any(cols_acc[a].get(c) and any(t is not None for t in cols_acc[a][c]) for a in AREAS)]
    rel = [bool(is_relative_field(c)) for c in cols]
    pct_re = re.compile(r"(share|rate|ratio|pct|percent)$", re.I)
    vmax = {c: max((abs(t[0]) for a in AREAS for t in cols_acc[a].get(c, []) if t), default=0.0) for c in cols}
    pct = [0 if not (rel[i] and pct_re.search(c)) else (100 if vmax[c] > 1.5 else 1) for i, c in enumerate(cols)]
    avail: Dict[str, List[int]] = {}
    for a in AREAS:
        if not levels[a]:
            continue
        os.makedirs(os.path.join(cdir, a), exist_ok=True)
        have = []
        for i, c in enumerate(cols):
            vals = [None if t is None else _sig(t[0]) for t in cols_acc[a].get(c, [])]
            if len(vals) != len(levels[a]) or sum(v is not None for v in vals) < 2:   # a column needs at least two places to rank
                continue
            with gzip.open(os.path.join(cdir, a, f"{i}.json.gz"), "wt", encoding="utf-8", compresslevel=6) as fh:
                json.dump(vals, fh, separators=(",", ":"))
            have.append(i)
        avail[a] = have
    with open(os.path.join(cdir, "columns.json"), "w", encoding="utf-8") as fh:
        names = _disambiguated_field_labels(cols)   # the page of all places holds no names of census columns
        json.dump({"columns": cols, "labels": [names[c] for c in cols], "relative": rel, "pct": pct, "levels": avail}, fh, separators=(",", ":"), ensure_ascii=False)
    return path


def place_ranking_script(rel_dir: str) -> str:
    """The Ranking tab of a page that lists places (no scope bar): ``<script>`` block fetching `ranking.json` from `rel_dir`, relative to the page."""
    from .ranking_tab import RANKING_JS

    cfg = {"dir": rel_dir, "labels": LABELS, "unavailable": [], "rows": 14, "country": "world", "level0": "metro", "places": True}
    return "<script>\n" + RANKING_JS.replace("__RCFG__", json.dumps(cfg)) + "\n</script>\n"
