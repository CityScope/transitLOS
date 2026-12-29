"""Lean tiles for the finest census level: the tiles keep the columns that matter most, the rest is fetched when a polygon is clicked.

A census layer with tens of thousands of polygons (US blocks) carries every census column on every feature and every tile zoom. `lean_fields` keeps in the tiles the columns the page needs to draw and filter (score, population, the simplified-census template) and
10 more numeric columns most correlated with the level of service and 10 more with the population density (weighted by population), none of them already kept. `write_attr_buckets` writes the other columns, per polygon, in small JSON files (`<out_dir>/results/census_attrs/<level>/<bucket>.json`, the bucket
being the crc32 of the polygon's id modulo the number of buckets) and `index.json` (levels, id column, number of buckets), so the popup reads one small file.
"""
from __future__ import annotations

from typing import Union

import json
import zlib
from pathlib import Path
from typing import Iterable, List

import numpy as np
import pandas as pd

PER_TARGET = 10            # columns added to the simplified census: this many most correlated with the level of service and this many with the density
MIN_FEATURES = 5000        # a census level with at least this many polygons is lean
ROWS_PER_BUCKET = 250
BLOCK_TIER = ("census_block", "census_manzana", "census_grid_100m", "census_dissemination-block")   # global level `block`: no fetch files, the popup shows the next coarser level


def is_lean(n_features: int) -> bool:
    """Whether a census level with this many polygons gets lean tiles."""
    return n_features >= MIN_FEATURES


def _weighted_corr(x: np.ndarray, y: np.ndarray, w: np.ndarray) -> float:
    ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(w) & (w > 0)
    if ok.sum() < max(30, 0.3 * len(x)):
        return 0.0
    x, y, w = x[ok], y[ok], w[ok]
    mx, my = np.average(x, weights=w), np.average(y, weights=w)
    sx, sy = np.sqrt(np.average((x - mx) ** 2, weights=w)), np.sqrt(np.average((y - my) ** 2, weights=w))
    return 0.0 if sx <= 0 or sy <= 0 else float(np.average((x - mx) * (y - my), weights=w) / (sx * sy))


def lean_fields(gdf: pd.DataFrame, fields: Iterable[str], must: Iterable[str], score_col: str, weight_col: str | None, density_col: str | None = None, per: int = PER_TARGET) -> List[str]:
    """The columns that stay in the tiles: those of ``must`` (the score, the population, the simplified census) present in ``fields``, then ``per`` more that are the most
    correlated with ``score_col`` (the level of service) and ``per`` more the most correlated with ``density_col`` (population density), none of them among the first."""
    fields = list(fields)
    first = [f for f in dict.fromkeys(must) if f in fields]
    rest = [f for f in fields if f not in first and f in gdf.columns and pd.api.types.is_numeric_dtype(gdf[f])]
    w = pd.to_numeric(gdf[weight_col], errors="coerce").to_numpy(float) if weight_col and weight_col in gdf.columns else np.ones(len(gdf))

    def top(target: str | None, pool: List[str]) -> List[str]:
        if not target or target not in gdf.columns:
            return []
        y = pd.to_numeric(gdf[target], errors="coerce").to_numpy(float)
        r = {f: abs(_weighted_corr(pd.to_numeric(gdf[f], errors="coerce").to_numpy(float), y, w)) for f in pool if f != target}
        return sorted(r, key=lambda f: -r[f])[:per]

    by_score = top(score_col, rest)
    by_density = top(density_col, [f for f in rest if f not in by_score])
    return first + by_score + by_density


def bucket_of(key: object, n: int) -> int:
    """The bucket of a polygon id (the same function is in the popup's script)."""
    return zlib.crc32(str(key).encode("utf-8")) % n


def write_attr_buckets(gdf: pd.DataFrame, id_col: str, columns: Iterable[str], out_dir: Union[str, Path], level: str) -> dict:
    """Write the ``columns`` of every polygon in bucket files and update ``index.json``; returns the level's entry."""
    root = Path(out_dir) / "results" / "census_attrs"
    d = root / level
    d.mkdir(parents=True, exist_ok=True)
    for old in d.glob("*.json"):
        old.unlink()
    cols = [c for c in columns if c in gdf.columns and pd.api.types.is_numeric_dtype(gdf[c])]
    n = len(gdf)
    nb = max(1, -(-n // ROWS_PER_BUCKET))
    vals = {c: pd.to_numeric(gdf[c], errors="coerce").to_numpy(float) for c in cols}
    ids = gdf[id_col].astype(str).to_numpy()
    buckets: list[dict] = [dict() for _ in range(nb)]
    for i in range(n):
        row = {c: float(f"{v[i]:.6g}") for c, v in vals.items() if np.isfinite(v[i])}
        buckets[bucket_of(ids[i], nb)][ids[i]] = row
    for b, rows in enumerate(buckets):
        (d / f"{b}.json").write_text(json.dumps(rows, separators=(",", ":")))
    idx_path = root / "index.json"
    idx = json.loads(idx_path.read_text()) if idx_path.is_file() else {}
    # 101 percentile points of every column over the whole level: the popup's bars are filled for every column, whatever the view holds
    qs = np.linspace(0, 100, 101)
    quant = {}
    for c, v in vals.items():
        f = v[np.isfinite(v)]
        if len(f) > 5:
            quant[c] = [float(f"{x:.5g}") for x in np.percentile(f, qs)]
    idx[level] = {"id": id_col, "buckets": nb, "columns": len(cols), "q": quant}
    idx_path.write_text(json.dumps(idx))
    return idx[level]
