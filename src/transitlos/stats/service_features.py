"""Summaries of the stop list for statistical models: per cell, then per unit (block group) weighted by the people in each cell."""
from __future__ import annotations

from typing import Any

import pandas as pd

MODES = {0: "bus", 1: "tram", 2: "rail"}


def _duckdb() -> Any:
    try:
        import duckdb
    except ImportError as e:  # pragma: no cover
        raise ImportError("transitlos.stats.service_features needs duckdb: pip install duckdb") from e
    return duckdb


def cell_features(items: str, distances: tuple[int, ...] = (400, 800, 1600), threads: int = 8) -> pd.DataFrame:
    """Per cell and mode: stations and trips per hour within walking distances, best headway, nearest station, best speed.

    Args:
        items: Parquet of service items with columns cell, station, mode (0 bus, 1 tram, 2 rail), headway_min, speed_kmh, walk_m.
        distances: Walking distances in metres.
        threads: DuckDB threads.

    Returns:
        One row per cell: ``<mode>_st<d>``, ``<mode>_tph<d>``, ``<mode>_best_headway``, ``<mode>_min_walk``, ``<mode>_best_speed``.

    Example:
        >>> df = pd.DataFrame({"cell": [1, 1], "station": ["a", "b"], "mode": [0, 2], "headway_min": [10., 5.], "speed_kmh": [15., 40.], "walk_m": [300., 600.]})
        >>> import tempfile, os; f = os.path.join(tempfile.mkdtemp(), "items.parquet"); df.to_parquet(f)
        >>> int(cell_features(f, (400, 800)).loc[0, "bus_st400"])
        1
    """
    con = _duckdb().connect()
    con.execute(f"PRAGMA threads={threads}")
    agg = []
    for m, nm in MODES.items():
        for d in distances:
            agg.append(f"count(distinct CASE WHEN mode={m} AND walk_m<={d} THEN station END) AS {nm}_st{d}")
            agg.append(f"coalesce(sum(CASE WHEN mode={m} AND walk_m<={d} THEN 60.0/greatest(headway_min,1) END),0) AS {nm}_tph{d}")
        agg += [f"min(CASE WHEN mode={m} THEN headway_min END) AS {nm}_best_headway", f"min(CASE WHEN mode={m} THEN walk_m END) AS {nm}_min_walk",
                f"max(CASE WHEN mode={m} THEN speed_kmh END) AS {nm}_best_speed"]
    return con.execute(f"SELECT cell, {','.join(agg)} FROM read_parquet('{items}') GROUP BY cell").df()


def unit_features(cells: pd.DataFrame, cell_units: str) -> pd.DataFrame:
    """People-weighted mean of cell features per unit; counts and trips per hour count a cell without service as 0, headway / walk / speed average only the cells that have the mode.

    Args:
        cells: Output of ``cell_features``.
        cell_units: Parquet with cell, unit id column ``bg_geoid`` and ``share`` (part of the unit's people living in the cell; sums to 1 per unit).

    Returns:
        One row per unit (``GEOID``): the features, plus ``<col>_cover`` (share of people in cells that have the mode) for headway / walk / speed columns.
    """
    cu = pd.read_parquet(cell_units, columns=["cell", "bg_geoid", "share"]).merge(cells, on="cell", how="left")
    cols = [c for c in cells if c != "cell"]
    out = pd.DataFrame({"GEOID": cu.bg_geoid.unique()}).set_index("GEOID")
    for c in cols:
        has = cu[c].notna()
        partial = c.endswith(("headway", "walk", "speed"))
        num = (cu.share * cu[c].where(has, 0)).groupby(cu.bg_geoid).sum()
        den = (cu.share * has).groupby(cu.bg_geoid).sum() if partial else cu.share.groupby(cu.bg_geoid).sum() * 0 + 1
        out[c] = num / den.where(den > 0) if partial else num
        if partial:
            out[c + "_cover"] = den
    return out.reset_index()
