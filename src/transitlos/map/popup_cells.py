"""Res-9 data of the map's cells: the click / address popup and the colour or opacity of the finest cells (user 2026-11-16: "the stats popups stats resolution should be h3 res 9").

    popup9/index.json, popup9/<tile>.cells   every column of every populated res-9 cell (fancymaps.sampling.celltable): a click reads one tile, a colour one column of the tiles in view
    popup9/q/<kind>_<id>.json                {col: quantiles}   (101 points for the wider scopes, 21 for the many small ones)

`write_popup_cells(cells, out_dir, scopes)` writes them from one frame of res-9 cells (column `h3`, the numeric columns of the map and one
id column per scope kind). The browser side is `POPUP9_JS` (window.__popup9): row lookup, nearest populated neighbour, percentile tables, and window.__cellTable(base) (the table itself).
"""
from __future__ import annotations

from typing import Any, Union
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    import pandas as pd
    import geopandas as gpd

import json
import os
import re
from typing import Dict, Iterable, List, Optional, Sequence

import numpy as np

from fancymaps.sampling import celltable

POPUP_RES = 9
CHUNK_RES = 6
DIRNAME = "popup9"
COARSE_RES = (5, 7, 8)
_SKIP = {"h3", "h3_cell", "geometry", "_i", "GEOID", "geoid"}


def _num(v: float) -> Union[int, float, None]:
    if v is None or not np.isfinite(v):
        return None
    if v == 0:
        return 0
    return float(f"{v:.5g}")


def _safe(s: Any) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(s))


def _quantiles(a: np.ndarray, n: int) -> Optional[List]:
    a = a[np.isfinite(a)]
    if len(a) < 2:
        return None
    return [_num(x) for x in np.percentile(a, np.linspace(0, 100, n))]


def _classes(df: Any, cols: Sequence[str]) -> dict:
    """``{"landuse": class per cell}`` from the land use shares among ``cols``; empty without them."""
    import pandas as pd
    from pygeofeatures.landuse.worldwide.osm import SHARE_COLUMNS, majority

    have = [c for c in SHARE_COLUMNS if c in cols]
    return {"landuse": majority(pd.DataFrame({c: np.asarray(df[c], float) for c in have}))} if have else {}


def write_popup_cells(cells: pd.DataFrame, out_dir: str, scopes: Dict[str, Iterable], wide: Iterable[str] = (), cols: Optional[List[str]] = None,
                      chunk_res: int = CHUNK_RES, extra_quantiles: Optional[Dict[str, np.ndarray]] = None) -> str:
    """`cells`: pandas frame of populated res-9 cells (`h3` + numeric columns). `scopes`: {kind: array of scope ids, one per cell (None = none)}.
    `wide`: the scope kinds with few, large members (state, nation, metro ...) -> 101-point tables; others get 21 points.
    `extra_quantiles`: {name: boolean mask} for whole-frame tables such as the nation (written as q/<name>.json).

    Args:
        cells: Populated res-9 cells.
        out_dir: Output folder.
        scopes: ``{kind: scope id per cell}``.
        wide: Scope kinds with 101-point tables.
        cols: Columns; ``None`` = every numeric one.
        chunk_res: H3 resolution of the cell chunks.
        extra_quantiles: ``{name: boolean mask}`` whole-frame tables.

    Returns:
        The ``popup9`` folder.
    """
    import pandas as pd

    df = cells.reset_index(drop=True)
    cell_col = "h3" if "h3" in df.columns else "h3_cell"
    if cols is None:
        cols = [c for c in df.columns if c not in _SKIP and c not in scopes and not str(c).startswith("u_") and pd.api.types.is_numeric_dtype(df[c])]
    base = os.path.join(out_dir, DIRNAME)
    os.makedirs(os.path.join(base, "q"), exist_ok=True)
    V = np.column_stack([pd.to_numeric(df[c], errors="coerce").to_numpy(dtype="float64") for c in cols]) if cols else np.zeros((len(df), 0))
    ids = df[cell_col].astype(str).to_numpy()
    sc = {k: np.asarray(list(v), dtype=object) for k, v in scopes.items()}
    celltable.write(base, np.array([int(c, 16) for c in ids], np.uint64), {c: V[:, j] for j, c in enumerate(cols)}, chunk_res,
                    {**{k: [None if (x is None or x != x) else str(x) for x in v] for k, v in sc.items()}, **_classes(df, cols)}, {"scopes": list(sc)})
    write_coarse_cells(df[[cell_col, *cols]], base)
    wide = set(wide)
    for k, arr in sc.items():
        n = 101 if k in wide else 21
        keys = pd.Series(arr)
        for sid, idx in keys.groupby(keys).groups.items():
            if sid is None:
                continue
            tab = {c: q for j, c in enumerate(cols) if (q := _quantiles(V[np.asarray(idx), j], n)) is not None}
            with open(os.path.join(base, "q", f"{k}_{_safe(sid)}.json"), "w", encoding="utf-8") as f:
                json.dump(tab, f, separators=(",", ":"))
    for name, mask in (extra_quantiles or {}).items():
        m = np.asarray(mask, dtype=bool)
        tab = {c: q for j, c in enumerate(cols) if (q := _quantiles(V[m, j], 101)) is not None}
        with open(os.path.join(base, "q", f"{_safe(name)}.json"), "w", encoding="utf-8") as f:
            json.dump(tab, f, separators=(",", ":"))
    return base


def world_quantiles(frames: Iterable, out_path: str, cols: Optional[List[str]] = None) -> str:
    """101-point table over the res-9 cells of several frames (all the cities of the combined map) -> `out_path`.

    Args:
        frames: Cell tables of the cities.
        out_path: Output JSON.
        cols: Columns; ``None`` = every numeric one.

    Returns:
        ``out_path``.
    """
    import pandas as pd

    parts: Dict[str, list] = {}
    for df in frames:
        for c in df.columns:
            if c in _SKIP or (cols is not None and c not in cols) or not pd.api.types.is_numeric_dtype(df[c]):
                continue
            parts.setdefault(c, []).append(pd.to_numeric(df[c], errors="coerce").to_numpy(dtype="float64"))
    tab = {c: q for c, v in parts.items() if (q := _quantiles(np.concatenate(v), 101)) is not None}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(tab, f, separators=(",", ":"))
    return out_path


def write_coarse_cells(cells: pd.DataFrame, base: str, resolutions: Sequence[int] = COARSE_RES) -> None:
    """``<base>/r<res>/``: the columns of the res-9 cells over their parents (each by its kind), for the colours of coarse hexagons.

    Args:
        cells: Cell ids (first column) and numeric columns.
        base: The ``popup9`` folder.
        resolutions: Resolutions of the parents.
    """
    import h3
    import polars as pl
    from pycensus.resample import aggregate

    cell_col, cols = cells.columns[0], list(cells.columns[1:])
    table = pl.from_pandas(cells).with_columns(pl.col(cols).cast(pl.Float64).fill_nan(None))
    for res in resolutions:
        up = [h3.cell_to_parent(c, res) for c in table[cell_col].to_list()]
        out = aggregate(table.with_columns(pl.Series("_parent", up)), "_parent", cols)
        kept = [c for c in cols if c in out.columns]
        celltable.write(os.path.join(base, f"r{res}"), np.array([int(c, 16) for c in out["_parent"].to_list()], np.uint64),
                        {c: out[c].to_numpy().astype(float) for c in kept}, max(res - 4, 1), _classes(out, kept))   # coarse views read many cells: larger files


def write_popup_source(cells: pd.DataFrame, key: str, out_dir: str, county: Optional[gpd.GeoDataFrame] = None) -> str:
    """Per state / community, from the stats-chunk step: `<out_dir>/popup_src/<key>.parquet` = the populated res-9 cells (`h3` + the map's
    numeric columns as float32) with `u_county` (the county / province GeoDataFrame `county`, GEOID by cell centre) and `u_state` = `key`.

    Args:
        cells: Populated res-9 cells.
        key: State / community key.
        out_dir: Stats chunk folder.
        county: County / province polygons (GEOID).

    Returns:
        Path of the parquet.
    """
    import geopandas as gpd
    import h3
    import pandas as pd

    df = cells.reset_index(drop=True)
    cell_col = "h3" if "h3" in df.columns else "h3_cell"
    out = {"h3": df[cell_col].astype(str).to_numpy()}
    for c in df.columns:
        if c not in _SKIP and not str(c).startswith("u_") and pd.api.types.is_numeric_dtype(df[c]):
            out[c] = pd.to_numeric(df[c], errors="coerce").astype("float32")
    out["u_state"] = np.full(len(df), key, dtype=object)
    if county is not None and len(county):
        ll = np.asarray([h3.cell_to_latlng(c) for c in out["h3"]], dtype=float).reshape(-1, 2)
        pts = gpd.GeoDataFrame({"_i": np.arange(len(df))}, geometry=gpd.points_from_xy(ll[:, 1], ll[:, 0]), crs=4326)
        j = gpd.sjoin(pts, county[["GEOID", "geometry"]].to_crs(4326), how="left", predicate="within").drop_duplicates("_i").sort_values("_i")
        out["u_county"] = j["GEOID"].astype(object).where(j["GEOID"].notna(), None).to_numpy()
    path = os.path.join(out_dir, "popup_src", key + ".parquet")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pd.DataFrame(out).to_parquet(path)
    return path


def build_popup_from_sources(chunk_dir: str) -> str:
    """`popup9/` of a nation-wide map from every `popup_src/<state>.parquet`: county and state tables, and the nation's (q/nation.json).

    Args:
        chunk_dir: Stats chunk folder with ``popup_src/``.

    Returns:
        The ``popup9`` folder.
    """
    import pandas as pd

    src = os.path.join(chunk_dir, "popup_src")
    files = sorted(f for f in os.listdir(src) if f.endswith(".parquet"))
    df = pd.concat([pd.read_parquet(os.path.join(src, f)) for f in files], ignore_index=True)
    import shutil

    shutil.rmtree(os.path.join(chunk_dir, DIRNAME), ignore_errors=True)
    scopes = {k: df.pop(c).to_numpy(dtype=object) for k, c in (("county", "u_county"), ("state", "u_state")) if c in df.columns}
    return write_popup_cells(df, chunk_dir, scopes, wide=("state",), extra_quantiles={"nation": np.ones(len(df), dtype=bool)})


# Browser side: window.__popup9(base) -> {row(lng, lat) -> Promise<null | {cell, row, ids}>, q(name) -> Promise<table | null>}; the cells are read by CellTable.
POPUP9_JS = celltable.JS.read_text(encoding="utf-8") + r"""
(function() {
  if (window.__popup9) return;
  var inst = {}, tables = {};
  window.__cellTable = function(base) { return tables[base] || (tables[base] = new CellTable(base)); };
  window.__popup9 = function(base) {
    if (inst[base]) return inst[base];
    var T = window.__cellTable(base), qs = {};
    return (inst[base] = {
      row: function(lng, lat) {
        return T.nearest(lng, lat).then(function(o) {
          if (!o || !o.row) return null;
          var ids = {}, row = {}, sc = T.index.scopes || [];
          Object.keys(o.row).forEach(function(k) { if (sc.indexOf(k) >= 0) { if (o.row[k] !== null) ids[k] = o.row[k]; } else row[k] = o.row[k]; });
          return {cell: o.cell, row: row, ids: ids};
        });
      },
      q: function(name) {
        if (!(name in qs)) qs[name] = fetch(base + 'q/' + String(name).replace(/[^A-Za-z0-9_.-]/g, '_') + '.json').then(function(r) { return r.ok ? r.json() : null; }).catch(function() { return null; });
        return qs[name];
      }
    });
  };
})();
"""
