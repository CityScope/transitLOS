"""Scores baked into the map: the level of service of every H3 cell of every map resolution under the scoring the page opens with.

The page used to compute them in the browser from the whole per-cell pack (millions of cells) before it could colour anything. Computed here, once, they
come with the map's own data (the ``level_of_service`` of each resolution's table), so opening a map needs no computation at all; the browser only
recomputes the cells in view when the user changes the scoring.

The value of a cell of resolution ``r`` is the people-weighted mean of the scores of the pack cells under it (the same rule the page uses); a cell the
pack does not list takes the value of its nearest coarser ancestor that has one.
"""
from __future__ import annotations

from typing import Union
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    from pathlib import Path

from typing import Dict, Sequence

import numpy as np

from .sample import h3_parent


def aggregate(cell_ids: np.ndarray, los: np.ndarray, weight: np.ndarray, resolutions: Sequence[int], cell_res: int = 11) -> Dict[int, tuple]:
    """``{resolution: (sorted uint64 ids, float32 mean score)}`` of every resolution (coarser than ``cell_res`` are means over the cells below, finer are the cell's own)."""
    ids = np.asarray(cell_ids, dtype=np.uint64)
    w = np.where(np.asarray(weight, dtype=np.float64) > 0, weight, 1e-6)
    x = np.asarray(los, dtype=np.float64)
    out: Dict[int, tuple] = {}
    for r in sorted(set(resolutions)):
        key = ids if r >= cell_res else h3_parent(ids, r)
        u, inv = np.unique(key, return_inverse=True)
        num = np.bincount(inv, weights=x * w, minlength=len(u))
        den = np.bincount(inv, weights=w, minlength=len(u))
        out[r] = (u, (num / den).astype(np.float32))
    return out


def lookup(table: tuple, ids: np.ndarray, res: int, coarser: Dict[int, tuple], default: float = 0.0) -> np.ndarray:
    """The baked value of each id of resolution ``res``: its own, else the nearest coarser ancestor's, else ``default``."""
    ids = np.asarray(ids, dtype=np.uint64)
    val = np.full(len(ids), np.nan, dtype=np.float32)

    def fill(tab: tuple, key: np.ndarray) -> np.ndarray:
        u, v = tab
        pos = np.searchsorted(u, key)
        pos[pos >= len(u)] = 0
        hit = (u[pos] == key) & np.isnan(val)
        val[hit] = v[pos][hit]

    fill(table, ids)
    for r in sorted((q for q in coarser if q < res), reverse=True):
        if not np.isnan(val).any():
            break
        fill(coarser[r], h3_parent(ids, r))
    val[np.isnan(val)] = default
    return val


def patch_tables(paths: Dict[int, str], baked: Dict[int, tuple], column: str = "level_of_service", cell_col: str = "h3_cell") -> Dict[int, int]:
    """Write the baked scores into the ``column`` of each resolution's parquet table (``{resolution: path}``); returns ``{resolution: rows}``."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    done = {}
    for r, path in paths.items():
        tbl = pq.read_table(path)   # (read and written with pyarrow: the geometry encoding and the file's metadata stay as they are)
        ids = np.array([int(x, 16) for x in tbl[cell_col].to_pylist()], dtype=np.uint64)
        new = pa.array(lookup(baked[r], ids, r, baked))
        if column in tbl.column_names:
            tbl = tbl.set_column(tbl.column_names.index(column), column, new)
        else:
            tbl = tbl.append_column(column, new)
        pq.write_table(tbl, path)
        done[r] = len(ids)
    return done


def node_scores(web_dir: Union[str, Path], params: dict, node: str = "") -> np.ndarray:
    """The score of every cell of the pack in ``web_dir`` under ``params`` (a ScoreParams JSON dict), computed with the page's own code in node.

    ``node``: the executable (default the ``NODE`` variable, else ``node`` on the path).
    """
    import json
    import os
    import subprocess
    import tempfile
    from pathlib import Path

    exe = node or os.environ.get("NODE") or "node"
    with tempfile.TemporaryDirectory() as td:
        pj, out = Path(td) / "params.json", Path(td) / "los.bin"
        pj.write_text(json.dumps(params))
        subprocess.run([exe, str(Path(__file__).with_name("bake_los.js")), str(web_dir), str(pj), str(out)], check=True)
        return np.fromfile(out, dtype=np.float32)
