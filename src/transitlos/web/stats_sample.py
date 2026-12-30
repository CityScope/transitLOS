"""The statistics of an area as a sample of its cells, made when the map is built.

The statistics panel reads one value per cell and column (hundreds of thousands of rows on a large metro area). What it shows are figures of the whole area, so a few thousand cells give them
within 1 %, whatever the size of the area. The rows are cells with their own values, not averages of cells: the distributions and the correlations are those of the cells.
"""
from __future__ import annotations

from typing import Any

import re
from typing import Optional, Sequence

import numpy as np

#: rows of an area's sample
ROWS = 4000
#: columns that are scores of a scoring: the people-weighted mean of the group, and the values the sample is checked on
LOS_COLUMNS = ("level_of_service", "level_of_service_literature")
#: columns of the table that are not data of a cell
SKIP = {"h3_cell", "equity_curve", "correlation", "h3"}

_DENSITY = re.compile(r"^(worldpop_population|population|pop_workplaces_total)_per_km2_buffer_(1|3)km$|^transit_(commute_)?share$")


def _is_column(v: Any, n: int) -> bool:
    return isinstance(v, list) and len(v) == n


def _numeric(v: Any) -> Optional[np.ndarray]:
    """The column as floats (None for a missing value) or None when it holds anything else."""
    try:
        return np.array([np.nan if x is None else float(x) for x in v], dtype=np.float64)
    except (TypeError, ValueError):
        return None


def sample_area(a: dict, counts: Sequence[str], rows: int = ROWS) -> tuple[dict, dict]:
    """The rows of one statistics area: at most ``rows`` of its cells (:func:`fancymaps.sampling.area_sample`).

    Args:
        a: The area as the page reads it: ``{column: [value per cell]}`` with ``h3_cell`` and the scalars/curves (``correlation``, ``equity_curve``, ...), which are kept.
        counts: Names of the columns that are sums over cells (the others are values of a cell: shares, densities, rates, scores).
        rows: Size of the sample.

    Returns:
        ``(area with its rows replaced, report)``. ``population`` holds the people each row stands for and the other count columns keep their totals; every other column is the cell's own value.
    """
    from fancymaps.sampling import area_sample

    n = len(a["h3_cell"])
    cols = {k: _numeric(v) for k, v in a.items() if k not in SKIP and _is_column(v, n)}
    cols = {k: v for k, v in cols.items() if v is not None}
    pop = np.nan_to_num(cols.get("population", np.ones(n)), nan=0.0)
    if (pop > 0).sum() <= rows:
        return a, {"cells": n, "rows": n, "error": 0.0}
    values = {k: v for k, v in cols.items() if k not in counts}
    weight_on = {k: 1.0 for k in LOS_COLUMNS}
    weight_on.update({k: 0.7 for k in values if _DENSITY.search(k)})
    idx, w = area_sample(values, pop, rows, weight_on)
    grow = w / pop[idx]
    out: dict = {}
    for name, v in a.items():
        if name in counts and name in cols and name not in LOS_COLUMNS:
            x = np.nan_to_num(cols[name])
            got = w if name == "population" else x[idx] * grow
            total = got.sum()
            out[name] = [float(f"{t:.5g}") for t in (got * (x.sum() / total) if total > 0 else got)]
        elif _is_column(v, n):
            out[name] = [v[i] for i in idx]
        else:
            out[name] = v
    return out, {"cells": n, "rows": len(idx), "error": max((_gap(cols[k], pop, idx, w) for k in LOS_COLUMNS if k in cols), default=0.0)}


def _gap(v: np.ndarray, w: np.ndarray, idx: np.ndarray, wi: np.ndarray) -> float:
    """Largest difference between the distribution of a column over all cells and over the sample (share of the people)."""
    v = np.nan_to_num(v)
    q = np.unique(np.quantile(v[w > 0], np.linspace(0.02, 0.98, 49)))
    return float(max(abs(w[v <= x].sum() / w.sum() - wi[v[idx] <= x].sum() / wi.sum()) for x in q))
