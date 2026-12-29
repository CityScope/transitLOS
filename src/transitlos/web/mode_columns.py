"""The mode shares a page shows, under one set of names on every map.

``transit_share`` is transit / (transit + motorized), the share the fits predict: walking and cycling are left out of it. How much is walked is told on its own, as a share of all trips:
``walk_share``, ``bike_share`` and ``active_share`` (walking and cycling together, only where a survey does not tell them apart).

The study tables keep every share under its own name (``pycensus.transport.mode_groups``); :func:`page_columns` gives a page's table the names above and leaves out the shares that would say the same on
another base. :func:`put_units` puts the shares of the survey areas of a city on its cells.
"""
from __future__ import annotations

from typing import Sequence

from typing import Mapping, Optional

import numpy as np
import pandas as pd

RENAME = {"transit_over_motorized_share": "transit_share", "walk_commute_share": "walk_share", "bike_commute_share": "bike_share", "active_commute_share": "active_share"}
OTHER_BASE = ("transit_commute_share", "motorized_commute_share", "car_commute_share")     # of all trips: transit and motorized trips are told against each other
SUFFIXES = ("", "_source", "_resolution", "_polygon_type", "_survey_date")
UNIT_COLUMNS = {"share_tc": "transit_over_motorized_share", "walk_share": "walk_commute_share", "active_share": "active_commute_share"}     # of the survey areas -> of the tables


def page_columns(table: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
    """``table`` with the mode shares of a page; safe to repeat. Where the table has only the shares of all trips, ``transit_share`` is worked out from them."""
    t = table
    if RENAME_FROM not in t.columns and {"transit_commute_share", "motorized_commute_share"} <= set(t.columns):
        a, b = (pd.to_numeric(t[c], errors="coerce") for c in ("transit_commute_share", "motorized_commute_share"))
        t = t.assign(**{RENAME_FROM: (a / (a + b).where(a + b > 0)).astype("float32")})
    drop = [c + s for c in OTHER_BASE for s in SUFFIXES]
    new = {o + s: n + s for o, n in RENAME.items() for s in SUFFIXES if o + s in t.columns}
    t = t.drop(columns=[c for c in {*drop, *new.values()} if c in t.columns]).rename(columns=new)
    if "active_share" in t.columns and "walk_share" in t.columns:     # both: walking says it, the sum only where walking is missing
        walk = pd.to_numeric(t["walk_share"], errors="coerce")
        if (walk.notna() | t["active_share"].isna()).all():
            t = t.drop(columns=[c for c in ("active_share" + s for s in SUFFIXES) if c in t.columns])
        else:
            t = t.assign(active_share=pd.to_numeric(t["active_share"], errors="coerce").where(walk.isna()))
    return t


RENAME_FROM = "transit_over_motorized_share"


def put_units(table: pd.DataFrame, row: np.ndarray, unit: np.ndarray, people: np.ndarray, units: Mapping[str, np.ndarray]) -> pd.DataFrame:
    """The shares of survey areas in a table of cells or polygons, as people-weighted means of the finest cells.

    Args:
        table: The table; its mode shares are replaced.
        row: The row of ``table`` every finest cell lies in, -1 for none.
        unit: The survey area of every finest cell, -1 for none.
        people: The people of every finest cell.
        units: Of the survey areas: ``share_tc``, ``walk_share``, ``active_share`` (shares, missing where unknown) and ``motorized_part``, the part of all trips that is by transit or motorized (missing:
            taken as the same everywhere). The transit share is averaged over those trips only.

    Returns:
        The table with ``transit_over_motorized_share``, ``walk_commute_share`` and ``active_commute_share`` (missing where no survey area reaches; a column nobody has is left out).
    """
    n, ok = len(table), (row >= 0) & (unit >= 0)
    row, unit, w = row[ok], unit[ok], np.maximum(np.asarray(people, float)[ok], 1e-6)
    part = np.asarray(units.get("motorized_part", np.ones(1)), float)
    part = np.where(np.isfinite(part), part, np.nanmean(part) if np.isfinite(part).any() else 1.0)
    old = [c + s for c in (*RENAME, *OTHER_BASE, "transit_share") for s in SUFFIXES if c != "bike_commute_share"]
    out = table.drop(columns=[c for c in old if c in table.columns])
    for src, dst in UNIT_COLUMNS.items():
        v = units.get(src)
        if v is None or not np.isfinite(np.asarray(v, float)).any():
            continue
        x = np.asarray(v, float)[unit]
        k = np.where(np.isfinite(x), w * (part[unit] if src == "share_tc" and len(part) > 1 else 1.0), 0.0)
        den = np.bincount(row, k, n)
        out[dst] = np.where(den > 0, np.bincount(row, k * np.nan_to_num(x), n) / np.where(den > 0, den, 1.0), np.nan).astype("float32")
    return out


def rows_of_cells(cells: Sequence, ids: np.ndarray) -> np.ndarray:
    """The row of ``cells`` (H3 ids as text) every finest cell ``ids`` (uint64) lies in; for cells finer than ``ids`` see :func:`from_parents`."""
    from geohierarchy.h3_vector import parent_rows

    return parent_rows(list(cells), ids)


def from_parents(cells: Sequence, ids: np.ndarray, res: int) -> tuple:
    """``(row, index of the finest cell)`` for a table of cells finer than ``ids`` (their resolution is ``res``): each takes the values of the cell it lies in."""
    import h3

    at = {int(c): i for i, c in enumerate(ids)}
    k: Optional[np.ndarray] = np.array([at.get(int(h3.cell_to_parent(str(c), res), 16), -1) for c in cells], np.int64)
    return np.flatnonzero(k >= 0), k[k >= 0]
