"""A small weighted sample of a map's cells that stands in for all of them.

The browser keeps every cell of an area in memory to rescore it (millions of cells for a large metro area), which a phone cannot hold. The statistics
panel, the rankings and the live edit preview do not need every cell: a sample of a few thousand cells, each carrying the totals of the cells it stands for,
gives the same figures. The full data is then loaded only where exact colours are needed.

The sample is made by splitting the cells again and again (a weighted k-d tree) until there are ``n`` groups of similar mass; the cell nearest to the mean of
each group represents it and carries the group's sums. The splits run over groups of features with fixed shares, so no group of columns drowns the others:

* geography (longitude, latitude): every part of the area has representatives,
* level of service under every scoring given (fit, literature, ...),
* density (people per cell and its neighbours),
* the census columns, reduced to a few principal components (all of them count, none dominates).

The mass of a cell is its population raised to ``mass_power`` (plus a floor), so dense places get more representatives than empty ones without the empty ones
disappearing. The weights stored are the true sums, so every population-weighted figure is right whatever the mass.
"""
from __future__ import annotations

from typing import Union, Tuple
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    import pandas as pd
    from pathlib import Path

from typing import Dict, Optional, Sequence

import re

import numpy as np

#: share of the splitting effort of each group of features (relative; the groups present are normalised)
GROUP_SHARE = {"geo": 2.0, "los": 2.0, "density": 1.0, "census": 2.0}


def _rank_normal(x: np.ndarray) -> np.ndarray:
    """Columns as normal scores of their ranks (outliers cannot stretch a column; ties share a rank), NaN as the median."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = x[:, None]
    out = np.zeros_like(x)
    n = len(x)
    for j in range(x.shape[1]):
        col = x[:, j]
        ok = np.isfinite(col)
        if ok.sum() < 2 or np.ptp(col[ok]) == 0:
            continue
        r = np.empty(n)
        order = np.argsort(col[ok], kind="stable")
        rr = np.empty(ok.sum())
        rr[order] = (np.arange(ok.sum()) + 0.5) / ok.sum()
        r[ok] = rr
        r[~ok] = 0.5
        # inverse normal CDF (Acklam-free: a monotone logit stand-in with unit variance is enough to balance the splits)
        out[:, j] = np.log(r / (1 - r)) / 1.8138
    return out


def _components(x: np.ndarray, k: int) -> np.ndarray:
    """The first ``k`` principal components of rank-normalised columns, each scaled to unit variance."""
    z = _rank_normal(x)
    if z.shape[1] <= k:
        return z
    z = z - z.mean(0)
    sub = z[:: max(1, len(z) // 200_000)]
    _, _, vt = np.linalg.svd(sub, full_matrices=False)
    c = z @ vt[:k].T
    return c / np.maximum(c.std(0), 1e-9)


def feature_matrix(geo: np.ndarray, los: Optional[np.ndarray] = None, density: Optional[np.ndarray] = None, census: Optional[np.ndarray] = None,
                   census_components: int = 6, share: Optional[Dict[str, float]] = None) -> np.ndarray:
    """The matrix the sample is split over: the groups present, each scaled so that its total variance is its share of the whole."""
    share = {**GROUP_SHARE, **(share or {})}
    parts, w = [], []
    g = np.asarray(geo, dtype=np.float64)
    g = (g - g.mean(0)) / np.maximum(g.std(0), 1e-9)
    parts.append(g); w.append(share["geo"])
    for name, arr, k in (("los", los, 8), ("density", density, 4), ("census", census, census_components)):
        if arr is None or (hasattr(arr, "shape") and arr.size == 0):
            continue
        parts.append(_components(arr, k)); w.append(share[name])
    tot = float(sum(w))
    cols = [p * np.sqrt(wi / tot / p.shape[1]) for p, wi in zip(parts, w)]
    return np.hstack(cols)


def representatives(features: np.ndarray, mass: np.ndarray, n: int = 10_000) -> tuple:
    """Split the cells into at most ``n`` groups of similar mass over ``features``; return ``(group, rep)``.

    ``group`` is the group number of every cell, ``rep`` the index of a cell drawn from each group with probability proportional to its mass.
    """
    nc = len(features)
    mass = np.asarray(mass, dtype=np.float64)
    group = np.zeros(nc, dtype=np.int32)
    if nc <= n:
        return np.arange(nc, dtype=np.int32), np.arange(nc, dtype=np.int64)
    # a heap of groups by mass: always split the heaviest group that still has more than one cell, on its widest feature, at the weighted median
    import heapq

    groups = {0: np.arange(nc)}
    heap = [(-float(mass.sum()), 0)]
    nxt = 1
    while len(groups) < n and heap:
        _, gid = heapq.heappop(heap)
        idx = groups[gid]
        if len(idx) < 2:
            continue
        f = features[idx]
        j = int(np.argmax(f.var(0)))
        order = np.argsort(f[:, j], kind="stable")
        cm = np.cumsum(mass[idx][order])
        cut = int(np.searchsorted(cm, cm[-1] / 2.0))
        cut = min(max(cut + 1, 1), len(idx) - 1)
        left, right = idx[order[:cut]], idx[order[cut:]]
        groups[gid] = left
        groups[nxt] = right
        heapq.heappush(heap, (-float(mass[left].sum()), gid))
        heapq.heappush(heap, (-float(mass[right].sum()), nxt))
        nxt += 1
    # the cell standing for a group is drawn at random, with probability proportional to its mass: the sample is then an unbiased stratified sample (every column, also those the groups were
    # not split on, is estimated without bias; the cell nearest to the group mean, used before, has less spread than the group on those columns and the error did not shrink with the size)
    rng = np.random.default_rng(0)
    rep = np.zeros(len(groups), dtype=np.int64)
    for k, (gid, idx) in enumerate(groups.items()):
        group[idx] = k
        if len(idx) == 1:
            rep[k] = idx[0]
            continue
        m = mass[idx]
        rep[k] = idx[int(np.searchsorted(np.cumsum(m), rng.random() * m.sum()))] if m.sum() > 0 else idx[0]
    return group, rep


def sample(geo: np.ndarray, population: np.ndarray, n: int = 10_000, los: Optional[np.ndarray] = None, density: Optional[np.ndarray] = None,
           census: Optional[np.ndarray] = None, mass_power: float = 0.6, seed: int = 0) -> tuple:
    """The sample of the cells of an area: ``(group, rep)`` as in :func:`representatives`.

    Args:
        geo: ``[cells, 2]`` longitude, latitude of the cell centres.
        population: People of every cell (mass of the cell).
        n: Number of sample points.
        los: ``[cells, k]`` level of service of every cell under each scoring (fit, literature, ...).
        density: ``[cells, k]`` density measures (people per km² of the cell and of its surroundings).
        census: ``[cells, k]`` census columns.
        mass_power: Exponent of the population in the mass of a cell (1 = people, 0 = cells).
        seed: Breaks ties among equal cells reproducibly.
    """
    pop = np.maximum(np.nan_to_num(np.asarray(population, dtype=np.float64)), 0.0)
    mass = pop ** mass_power + 1e-3 * (pop.mean() ** mass_power if len(pop) else 1.0)
    f = feature_matrix(geo, los, density, census)
    if seed:
        f = f + np.random.default_rng(seed).normal(0, 1e-6, f.shape)
    return representatives(f, mass, n)


#: sample sizes tried in order by :func:`select_n`
LADDER = (2_000, 3_000, 4_000, 6_000, 8_000, 12_000, 16_000, 24_000, 32_000, 48_000, 64_000, 96_000)
SAFETY = 0.8   # a size is accepted when its measured error is within this share of the tolerance (the error is itself measured on a few scorings: leave room, so the 1 % holds on others)


def _wstats(x: np.ndarray, w: np.ndarray) -> Tuple[float, float]:
    """Weighted mean and standard deviation of the finite values."""
    ok = np.isfinite(x) & (w > 0)
    if not ok.any():
        return np.nan, np.nan
    ww = w[ok]
    m = float((x[ok] * ww).sum() / ww.sum())
    return m, float(np.sqrt(((x[ok] - m) ** 2 * ww).sum() / ww.sum()))


def _wcorr(x: np.ndarray, y: np.ndarray, w: np.ndarray) -> float:
    ok = np.isfinite(x) & np.isfinite(y) & (w > 0)
    if ok.sum() < 3:
        return np.nan
    ww = w[ok]
    xm, ym = (x[ok] * ww).sum() / ww.sum(), (y[ok] * ww).sum() / ww.sum()
    cxy = ((x[ok] - xm) * (y[ok] - ym) * ww).sum()
    cxx, cyy = ((x[ok] - xm) ** 2 * ww).sum(), ((y[ok] - ym) ** 2 * ww).sum()
    return float(cxy / np.sqrt(cxx * cyy)) if cxx > 0 and cyy > 0 else np.nan


def error(values: Dict[str, np.ndarray], los: Dict[str, np.ndarray], pop: np.ndarray, rep: np.ndarray, weight: np.ndarray,
          values_sample: Optional[Dict[str, np.ndarray]] = None) -> Dict[str, float]:
    """How far a sample is from all the cells, on the figures the page shows.

    Args:
        values: Columns of the cells (the transit share, census columns, density): correlation and potential are taken against them.
        los: Level of service of every cell under each scoring and scenario (``fit``, ``literature``, ``fit_headway_half``, ...).
        pop: People of every cell (the weights of the full figures).
        rep: Indices of the sample cells.
        weight: People each sample cell stands for.
        values_sample: The sample's value of each column (what the table stores: the mean of the cells a sample cell stands for); default the
            value at the sample cell itself.

    Returns:
        ``{figure: error}``, all in the same unit: a mean or a difference of means as a share of the column's spread, a correlation or an R² in
        points (0.01 = 1 %).
    """
    out: Dict[str, float] = {}
    names = list(los)
    for k in names:
        mf, sf = _wstats(los[k], pop)
        ms, _ = _wstats(los[k][rep], weight)
        out[f"mean:{k}"] = abs(ms - mf) / max(sf, 1e-12)
    for a in names:   # the scenario comparison: the change of every scoring against the others
        for b in names:
            if a < b:
                df = _wstats(los[a] - los[b], pop)[0]
                ds = _wstats(los[a][rep] - los[b][rep], weight)[0]
                out[f"diff:{a}-{b}"] = abs(ds - df) / max(_wstats(los[a], pop)[1], 1e-12)
    for v, col in values.items():
        sv = values_sample[v] if values_sample else col[rep]   # (the means of the columns are stored exactly: only the pairs of cells can be off)
        for k in names:   # correlation (and so the R² of a line) of the column with each scoring
            cf, cs = _wcorr(los[k], col, pop), _wcorr(los[k][rep], sv, weight)
            if np.isfinite(cf) and np.isfinite(cs):
                out[f"corr:{k}~{v}"] = abs(cs - cf)
                out[f"r2:{k}~{v}"] = abs(cs * cs - cf * cf)
    return out


def select_n(geo: np.ndarray, population: np.ndarray, values: Dict[str, np.ndarray], los: Dict[str, np.ndarray], density: Optional[np.ndarray] = None,
             census: Optional[np.ndarray] = None, tolerance: float = 0.01, ladder: Sequence[int] = LADDER, mass_power: float = 0.6, safety: float = SAFETY) -> tuple:
    """The smallest sample size whose figures are within ``safety`` x ``tolerance`` (80 % of 1 %) of the full data on every figure of :func:`error`.

    Returns:
        ``(n, group, rep, report)``: the size, the sample of that size, and ``report`` = ``{"n", "error", "worst", "tried": {n: error}}``. When no size of the
        ladder is enough the largest is used and ``report["met"]`` is False.
    """
    pop = np.maximum(np.nan_to_num(np.asarray(population, dtype=np.float64)), 0.0)
    lmat = np.column_stack([los[k] for k in los])
    tried: Dict[int, float] = {}
    best = None
    for n in ladder:
        n = min(int(n), len(pop))
        group, rep = sample(geo, pop, n, los=lmat, density=density, census=census, mass_power=mass_power)
        w = np.bincount(group, weights=pop, minlength=len(rep))
        e = error(values, los, pop, rep, w)
        worst = max(e, key=e.get) if e else ""
        tried[n] = float(e[worst]) if e else 0.0
        best = (n, group, rep, {"n": n, "error": tried[n], "worst": worst, "tried": dict(tried), "met": tried[n] <= tolerance * safety})
        if tried[n] <= tolerance * safety or n >= len(pop):
            break
    return best


def pack(group: np.ndarray, rep: np.ndarray, counts: np.ndarray) -> dict:
    """What a sample cell stands for: ``cells`` (cells in its group) and ``counts`` (the group's sums of every count column)."""
    k = len(rep)
    cells = np.bincount(group, minlength=k).astype(np.float32)
    cnt = np.asarray(counts, dtype=np.float64)
    sums = np.zeros((k, cnt.shape[1]), dtype=np.float64)
    for j in range(cnt.shape[1]):
        sums[:, j] = np.bincount(group, weights=np.nan_to_num(cnt[:, j]), minlength=k)
    return {"cells": cells, "counts": sums.astype(np.float32)}


def h3_parent(ids: np.ndarray, res: int) -> np.ndarray:
    """The ancestors at resolution ``res`` of H3 cell ids (uint64, all of resolution >= ``res``), by bit operations."""
    ids = np.asarray(ids, dtype=np.uint64)
    keep = ~np.uint64(0xF << 52) & ~np.uint64((1 << (3 * (15 - res))) - 1)
    return (ids & keep) | np.uint64(res << 52) | np.uint64((1 << (3 * (15 - res))) - 1)


def write_pack(web_dir: Union[str, Path], n: Union[int, str] = "auto", tolerance: float = 0.01, scorings: Optional[Dict[str, np.ndarray]] = None, los: Optional[np.ndarray] = None, census_columns: Optional[Sequence[int]] = None, density_res: int = 8,
               mass_power: float = 0.6, table: Optional[pd.DataFrame] = None, kinds: Optional[Dict[str, str]] = None, scoring_params: Optional[Dict[str, dict]] = None, write_table: bool = False) -> dict:
    """Write ``<web_dir>/sample/``: the sample of the area in the files of the full pack (the stop files stay in ``web_dir``).

    Args:
        web_dir: The folder of an area written by :func:`transitlos.web.export.export_for_browser`.
        n: Number of sample cells (the whole pack when it has fewer), or ``"auto"``: the smallest size whose correlation, potential, R² and scenario
            figures are within ``tolerance`` of all the cells (see :func:`select_n`; needs ``table`` for the transit shares).
        tolerance: Error allowed by ``"auto"`` (0.01 = 1 %).
        scorings: ``{name: level of service of every cell}`` for each scoring and scenario the page compares (fit, literature, ...); the check of
            ``"auto"`` runs on them (``los`` is used when none).
        los: ``[cells, k]`` level of service of every cell under each scoring (the page's fit, the literature, ...). Without it a level of
            service of the cell is taken from its best station (headway of the first profile, distance on foot): enough to spread the sample.
        census_columns: Indices (in ``cell_counts.bin``) of the census columns to balance (default: every column after the population).
        density_res: H3 resolution whose cell holds the density of the neighbourhood (people per cell).
        mass_power: See :func:`sample`.
        table: Optional DataFrame of the cells' census columns, transit shares and other numbers, indexed by H3 cell (hex string or integer id) or with an
            ``h3_cell`` column; it measures the sample's error and, with ``write_table``, is written coarsely (16 bits a column) to ``sample/table.bin``.
        scoring_params: ``{name: ScoreParams JSON dict}`` of the scorings to compare (fit, literature, ...): their level of service at every cell is computed with the
            page's own code (:func:`transitlos.web.bake.node_scores`) and used as ``scorings``.
        kinds: ``{column: 'sum' | 'mean'}``: how a group of cells combines a column (default by name: counts and areas add, the rest is the mean
            weighted by people).

    Returns:
        The meta of the sample pack (``nc`` cells; ``full_nc`` of the whole area).
    """
    import gzip
    import json
    from pathlib import Path

    d = Path(web_dir)
    meta = json.loads((d / "meta.json").read_text())
    nc, K = int(meta["nc"]), int(meta["K"])
    ncol = len(meta.get("count_columns") or [])
    ll = np.fromfile(d / "cell_ll.bin", dtype=np.float32).reshape(nc, 2) if meta.get("has_ll") else None
    if ll is None:
        raise ValueError("write_pack needs the cell centres (cell_ll.bin)")
    ids = np.fromfile(d / "cell_h3.bin", dtype="<u8") if meta.get("has_ids") else None
    counts = np.fromfile(d / "cell_counts.bin", dtype=np.float32).reshape(nc, ncol) if ncol else np.ones((nc, 1), dtype=np.float32)
    pop = counts[:, 0].astype(np.float64)
    st = np.fromfile(d / "cell_station.bin", dtype=np.int32).reshape(nc, K)
    ds = np.fromfile(d / "cell_dist.bin", dtype=np.uint16).reshape(nc, K)
    if scorings is None and scoring_params:
        from .bake import node_scores

        try:
            scorings = {k: node_scores(d, p).astype(np.float64) for k, p in scoring_params.items()}
        except (OSError, RuntimeError, ValueError) as exc:   # no node to run the page's scoring: the sample is spread over the best-station proxy instead
            print(f"sample: scorings not computed ({exc!r})", flush=True)
    if scorings is not None and los is None:
        los = np.column_stack(list(scorings.values()))
    if los is None:
        P = int(meta["P"])
        h = np.fromfile(d / "stop_h.bin", dtype=np.float32).reshape(-1, P)[:, 0]
        hs = np.where(np.isfinite(h) & (h > 0), h, np.nan)
        ok = st >= 0
        sc = 1.0 / (1.0 + np.nan_to_num(hs[np.where(ok, st, 0)], nan=240.0) / 10.0) / (1.0 + ds.astype(np.float64) / 400.0)
        sc[~ok] = 0.0
        los = sc.max(1)[:, None]
    los = np.asarray(los, dtype=np.float64)
    if los.ndim == 1:
        los = los[:, None]
    density = None
    if ids is not None:
        par = h3_parent(ids, density_res)
        u, inv = np.unique(par, return_inverse=True)
        density = np.bincount(inv, weights=pop)[inv][:, None]
    cen = None
    if ncol > 1:
        cols = list(census_columns) if census_columns is not None else list(range(1, ncol))
        cen = counts[:, cols] / np.maximum(pop[:, None], 1.0)
    report = None
    if n == "auto":
        sc = dict(scorings) if scorings else {f"los{j}": los[:, j] for j in range(los.shape[1])}
        vals = cell_values(table, ids, kinds) if table is not None and ids is not None else {}
        n, group, rep, report = select_n(ll, pop, vals, sc, density=density, census=cen, tolerance=tolerance, mass_power=mass_power)
    else:
        group, rep = sample(ll, pop, n, los=los, density=density, census=cen, mass_power=mass_power)
    pk = pack(group, rep, counts)
    tb = _table(table, ids, group, rep, pop, kinds) if table is not None and ids is not None else None
    out = d / "sample"
    out.mkdir(exist_ok=True)
    k = len(rep)

    def put(name: str, arr: np.ndarray) -> None:
        a = np.ascontiguousarray(arr)
        a.tofile(out / name)
        (out / (name + ".gz")).write_bytes(gzip.compress(a.tobytes(), 9, mtime=0))

    put("cell_station.bin", st[rep].astype(np.int32))
    put("cell_dist.bin", ds[rep].astype(np.uint16))
    put("cell_ll.bin", ll[rep].astype(np.float32))
    if ids is not None:
        put("cell_h3.bin", ids[rep].astype("<u8"))
    if ncol:
        put("cell_counts.bin", pk["counts"].astype(np.float32))
    put("cell_w.bin", pk["cells"].astype(np.float32))
    for nm in ("cell_class.bin", "cell_bg.bin", "cell_tract.bin"):
        f = d / nm
        if f.is_file():
            dt = {"cell_class.bin": np.uint8}.get(nm, np.int32)
            put(nm, np.fromfile(f, dtype=dt)[rep])
    tcols = []
    for stale in ("table.bin", "table.bin.gz"):   # the table is used to measure the sample's error; the pages do not read it, so it is not shipped unless asked for
        if (out / stale).is_file() and not write_table:
            (out / stale).unlink()
    if tb is not None:
        q, tcols = tb
        if write_table:
            put("table.bin", q)
    sm = dict(meta)
    sm["table"] = tcols
    if report:
        sm["sample_error"] = report
    sm.update({"nc": int(k), "sample": True, "full_nc": nc, "stops_from": "../"})
    (out / "meta.json").write_text(json.dumps(sm))
    return sm



def _align(t: pd.DataFrame, ids: np.ndarray) -> tuple:
    """Rows of the table for each cell id: ``(table, pos, hit, share)`` (``pos`` indexes the sorted table; ``share``: 1 / cells of the pack under one coarser table cell)."""
    if "h3_cell" in t.columns:
        t = t.set_index("h3_cell")
    key = t.index.to_numpy()
    if key.dtype.kind in "OUS":
        key = np.array([int(x, 16) for x in key], dtype=np.uint64)
    else:
        key = key.astype(np.uint64)
    order = np.argsort(key)
    tres = int((int(key[0]) >> 52) & 15)
    share = np.ones(len(ids))
    ids2 = ids
    if tres < int((int(ids[0]) >> 52) & 15):
        ids2 = h3_parent(ids, tres)
        u, inv, cnt = np.unique(ids2, return_inverse=True, return_counts=True)
        share = 1.0 / cnt[inv]
    pos = np.searchsorted(key[order], ids2)
    pos[pos >= len(key)] = 0
    hit = key[order][pos] == ids2
    return t, order, pos, hit, share


def cell_values(table: pd.DataFrame, ids: np.ndarray, kinds: Optional[Dict[str, str]] = None, limit: int = 12) -> Dict[str, np.ndarray]:
    """The columns of a table that describe a cell (shares, densities, rates) at every cell id, for checking a sample (at most ``limit``, shares first)."""
    import pandas as pd

    t, order, pos, hit, share = _align(table, ids)
    names = [c for c in t.columns if _kind(c, kinds) == "mean"]
    names.sort(key=lambda c: (0 if "share" in c else 1 if "transit" in c else 2, c))
    out = {}
    for c in names[:limit]:
        col = pd.to_numeric(t[c], errors="coerce").to_numpy(dtype=np.float64)[order]
        v = np.where(hit, col[pos], np.nan)
        if np.isfinite(v).sum() > 100 and np.nanstd(v) > 0:
            out[c] = v
    return out


_ADD = re.compile(r"(Population|population|Count|count|Area|area|Jobs|jobs|residents|Floor|Footprint)(?!.*(density|per_km2|share|Median|Max|median|max))")


def _kind(name: str, kinds: Optional[Dict[str, str]]) -> str:
    if kinds and name in kinds:
        return kinds[name]
    return "sum" if _ADD.search(name) and not re.search(r"density|per_km2|share|Median|Max|median|max|rate|pct", name) else "mean"


def _table(table: pd.DataFrame, ids: np.ndarray, group: np.ndarray, rep: np.ndarray, pop: np.ndarray, kinds: Optional[Dict[str, str]]) -> Optional[tuple]:
    """The sample's rows of a table of cells, one 16-bit value a column (coarse steps over the column's range, relative steps for skewed ones).

    A row holds the values of the sample cell itself (so the pairs of columns are real cell-level pairs: correlations come out unbiased); the exact
    total (a count) or people-weighted mean (the rest) over ALL the cells is stored in the metadata (``total``) so the page's totals and means are exact.

    Returns:
        ``(uint16 [k, columns], [{name, kind, lo, hi, log, total}])``.
    """
    import pandas as pd

    t, order, pos, hit, share = _align(table, ids)
    out, meta = [], []
    for name in t.columns:
        col = pd.to_numeric(t[name], errors="coerce").to_numpy(dtype=np.float64)[order]
        if not np.isfinite(col).any():
            continue
        v = np.where(hit, col[pos], np.nan)
        kind = _kind(name, kinds)
        ok = np.isfinite(v)
        if kind == "sum":
            total = float(np.nansum(np.where(ok, v * share, 0.0)))
            g = (v * share)[rep]
        else:
            w = np.where(ok, np.maximum(pop, 1e-6), 0.0)
            total = float((np.where(ok, v, 0.0) * w).sum() / max(w.sum(), 1e-12))
            g = v[rep]
        fin = g[np.isfinite(g)]
        if not len(fin):
            continue
        lo, hi = float(fin.min()), float(fin.max())
        log = bool(lo >= 0 and hi > 50 * max(np.percentile(fin, 50), 1e-9))   # skewed and positive: steps are relative
        x = np.log1p(np.clip(g, 0, None)) if log else g
        lo2, hi2 = (float(np.log1p(max(lo, 0))), float(np.log1p(max(hi, 0)))) if log else (float(lo), float(hi))
        if hi2 <= lo2:
            hi2 = lo2 + 1e-9
        q = np.where(np.isfinite(x), np.clip(np.round((x - lo2) / (hi2 - lo2) * 65534), 0, 65534), 65535).astype(np.uint16)   # 65535: no value
        out.append(q); meta.append({"name": name, "kind": kind, "lo": lo2, "hi": hi2, "log": log, "total": total})
    if not out:
        return None
    return np.ascontiguousarray(np.column_stack(out)), meta
