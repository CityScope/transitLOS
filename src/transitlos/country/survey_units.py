"""Which survey units a national fit uses, with which share and weight: ``units_used.parquet``, and the same on every cell of ``cells.parquet`` (``share, weight, real, people`` of its unit), which is all
the fit reads (after :mod:`transitlos.country.fit_data`, before :mod:`transitlos.fit.national`).

The fit is on the transit share of the trips of every purpose, transit / (transit + motorized): walking and cycling are left out. A unit whose survey asks for the way to work only gets the all-trips share of its city's own survey where there is one; otherwise its share times the ratio of its own area (``local``) or its commuting share times the
mean ratio between the two measures in the cities that have both (every city the same), and it counts less, by the spread of that ratio (``real`` False: it never counts in a reported error).

Units whose services are not in the feeds do not count at all. This is decided from the timetables and the bus lines mapped in OpenStreetMap, never from the error of a fit
(``transitlos.transit.missing_services``); neither does what is left of a city already covered by its own detailed survey.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Iterable

import numpy as np
import polars as pl
from scipy.spatial import cKDTree

from geohierarchy.h3_vector import cell_centres
from geohierarchy.sphere import sphere_xyz

ERROR2 = 0.055 ** 2        # squared error of a fit on a unit of its own all-trips survey: the scale the spread of the ratio is compared with
UNSERVED = (0.10, 0.03)    # less level of service than the first, more transit use than the second: the feed is missing
DETAILED_KM, DETAILED_N = 4.0, 3     # so many units of detailed surveys this close to most of a unit's people: what is left of a city that has its own survey


def commute_ratio(pairs: pl.DataFrame) -> tuple:
    """The transit share of the trips of every purpose of the cities that have both measures ``{city: share}``, and their ratio of it to the commuting share (one per city).

    Args:
        pairs: ``city, share_all_trips, share_commute``, one row per survey.
    """
    city = pairs.group_by("city", maintain_order=True).agg(a=pl.col("share_all_trips").mean(), c=pl.col("share_commute").first())
    return dict(zip(city["city"], city["a"])), (city["a"] / city["c"]).to_numpy()


def cells(folder: Path) -> pl.DataFrame:
    """The units' own cells of ``cells.parquet``: ``id, place, unit`` (-1 = no survey), ``pop, lit`` and ``any90, bus60`` (a service every 90 minutes, a bus every hour, within 500 m)."""
    near = pl.scan_parquet(folder / "options.parquet").filter((pl.col("d") <= 500) & (pl.col("h") <= 90)).group_by("cell").agg(any90=pl.lit(True), bus60=((pl.col("m") == 0) & (pl.col("h") <= 60)).any())
    c = pl.scan_parquet(folder / "cells.parquet").select("id", "place", "own", "unit", pl.col("pop").cast(pl.Float64), "lit").with_row_index("cell").with_columns(pl.col("cell").cast(pl.Int32))
    return c.join(near, on="cell", how="left", maintain_order="left").filter("own").drop("cell", "own").with_columns(pl.col("any90", "bus60").fill_null(False)).collect()


def covered(c: pl.DataFrame, n: int, commuting: np.ndarray, detailed: np.ndarray) -> np.ndarray:
    """The units of a commuting survey most of whose people live within ``DETAILED_KM`` of ``DETAILED_N`` units of detailed surveys: they are what those leave of a city and carry the mean share of all of it.

    Args:
        c: The units' cells (:func:`cells`, those with a unit).
        n: Number of units.
        commuting, detailed: Which units are of the one and of the other kind.
    """
    lat, lon = cell_centres(c["id"].to_numpy())
    unit, pop = c["unit"].to_numpy(), c["pop"].to_numpy()
    people = np.maximum(np.bincount(unit, pop, n), 1e-9)
    centre = sphere_xyz(np.bincount(unit, pop * lat, n) / people, np.bincount(unit, pop * lon, n) / people)
    if detailed.sum() < DETAILED_N:
        return np.zeros(n, bool)
    i = np.flatnonzero(commuting[unit])
    d, _ = cKDTree(centre[detailed]).query(sphere_xyz(lat[i], lon[i]), k=DETAILED_N, distance_upper_bound=1000 * DETAILED_KM)
    return np.bincount(unit[i], pop[i] * np.isfinite(d[:, -1]), n) / people >= 0.5


def write(folder: Path, signs: Callable, pairs: pl.DataFrame, own: pl.DataFrame, commute: Iterable[str] = (), not_detailed: Iterable[str] = (), local: dict | None = None) -> pl.DataFrame:
    """Writes ``units_used.parquet`` and the columns of ``cells.parquet``; returns the units.

    Args:
        folder: Folder of the fit (``cells.parquet``, ``options.parquet``, ``units.parquet``).
        signs: :func:`transitlos.country.services.signs` of the country.
        pairs: Cities with both measures (:func:`commute_ratio`).
        own: ``place, GEOID, city, share_all_trips``: units of a commuting survey whose city has an all-trips one (``share_all_trips`` counts where ``pairs`` lacks the city).
        commute: Surveys (``basis`` of the units) that ask for the way to work only.
        local: ``{(place, GEOID): ratio}`` for units of a commuting survey whose own area has a survey that gives it; the mean ratio elsewhere.
        not_detailed: Further surveys that do not count as a city's own detailed one.
    """
    folder = Path(folder)
    c, u = cells(folder).filter(pl.col("unit") >= 0), pl.read_parquet(folder / "units.parquet")
    n = len(u)
    people = np.bincount(c["unit"], c["pop"], n)
    lit = np.bincount(c["unit"], c["pop"] * c["lit"], n) / np.maximum(people, 1e-9)
    y, tc = (u[k].cast(pl.Float64).fill_null(np.nan).to_numpy() for k in ("share_all", "share_tc"))
    commuting = u["basis"].is_in(list(commute)).to_numpy()
    people = u["pop"].cast(pl.Float64).to_numpy()
    ok = np.isfinite(y) & np.isfinite(tc) & (people > 0)
    unserved = (lit < UNSERVED[0]) & (np.nan_to_num(tc) > UNSERVED[1])
    y = np.nan_to_num(y)

    city, ratio = commute_ratio(pairs)
    own = own.join(u.select("place", "GEOID").with_row_index("k"), on=["place", "GEOID"])
    k = own["k"].to_numpy()
    real = ~commuting
    real[k] = True
    to_all = np.array([(local or {}).get(x, ratio.mean()) for x in zip(u["place"], u["GEOID"])])
    share = np.where(commuting & ~real, y * to_all, y)
    share[k] = own.select(pl.coalesce(pl.col("city").replace_strict(city, default=None, return_dtype=pl.Float64), pl.col("share_all_trips"))).to_series().to_numpy()

    detailed = ~commuting & (~u["basis"].is_in(list(not_detailed))).fill_null(True).to_numpy()
    why = np.full(n, "", object)
    for name, bad in (("no survey value", ~ok), ("transit used, no service", unserved), *signs(c.to_pandas(), n, commuting), ("covered by a detailed survey", covered(c, n, commuting, detailed))):
        why[(why == "") & bad] = name
    keep = np.where(why == "", people, 0.0)
    w = np.where(real, keep, keep / (1 + (ratio.std(ddof=1) * y) ** 2 / ERROR2))
    used = pl.DataFrame({"unit": np.arange(n, dtype=np.int32), "place": u["place"], "GEOID": u["GEOID"], "share": share, "real": real, "people": keep, "weight": w, "left_out": pl.Series(why.tolist(), dtype=pl.String)})
    used.drop("unit").write_parquet(folder / "units_used.parquet")
    block = u.select("f7").join(u.select("f7").unique(maintain_order=True).with_row_index("block"), on="f7", how="left", maintain_order="left")["block"].cast(pl.Int32)     # whole res-7 hexagons are left out together
    on_cells = used.select("unit", "share", "real", "people", "weight").with_columns(block)
    t = pl.read_parquet(folder / "cells.parquet")
    t.drop([x for x in on_cells.columns if x != "unit"], strict=False).join(on_cells, on="unit", how="left", maintain_order="left").write_parquet(folder / "cells.parquet")
    print(f"every purpose / commuting: {ratio.mean():.3f} +- {ratio.std(ddof=1):.3f} ({len(ratio)} cities); {(keep > 0).sum()} of {n} units, {keep.sum() / 1e6:.1f} M people, {(real & (keep > 0)).sum()} with their own all-trips share")
    print({x: int((why == x).sum()) for x in sorted(set(why) - {""})})
    return used
