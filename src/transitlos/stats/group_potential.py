"""The development flag (more housing / more transit) fitted one group (US county, Spanish province) at a time, res-9 cells.

The flag is that of :mod:`transitlos.stats.potential`: a cell is marked when, of the people at about its density, only
its worst 15 % have less service (``more_transit``, above 1000 people per km2), or of those with about its service only
the worst 15 % live less densely (``more_housing``), and it is well below the typical value. There is no national line:
each state folder stores ``{group id: fit | null}`` in ``equity_thresholds.json``. Stored straight-line fits
(``{"slope", "intercept", "std"}``) are still applied, at one standard deviation, until the file is recomputed.

The studies' ``code/equity.py`` bind the folder names (``counties`` / ``provinces``) and the group column.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Optional

import numpy as np
import pandas as pd

from transitlos.stats import potential

DENSE_MIN_PER_KM2 = 1000.0
FLAG_RESOLUTION = 9
THRESHOLDS_NAME = "equity_thresholds.json"


#: radii (m) of the buffer density the development potential is measured on (people per km2 within the radius of the cell): the level of service of a cell
#: follows the density of its neighbourhood, not of its own few hundred metres. Of these the radius that correlates best with the service is used.
POTENTIAL_RADII_M = (3000.0, 4000.0, 5000.0)


def best_radius(table: pd.DataFrame) -> float:
    """The radius of ``POTENTIAL_RADII_M`` whose buffer density correlates best (log density against level of service, weighted by population).

    Args:
        table: The group's res-9 cells (``h3``, ``population``, ``level_of_service``).

    Returns:
        The radius in metres (the smallest when the group has too few cells to tell).
    """
    from transitlos.access.neighbourhood import density_within_multi

    dens = density_within_multi(table["h3"], table["population"].to_numpy(float), POTENTIAL_RADII_M)
    y, w = table["level_of_service"].to_numpy(float), table["population"].to_numpy(float)
    best, best_r = POTENTIAL_RADII_M[0], -np.inf
    for r, d in zip(POTENTIAL_RADII_M, dens):
        ok = np.isfinite(y) & np.isfinite(d) & (d > 0) & (w > 0)
        if ok.sum() < 30:
            continue
        x = np.log(d[ok])
        mx, my = np.average(x, weights=w[ok]), np.average(y[ok], weights=w[ok])
        cov = np.average((x - mx) * (y[ok] - my), weights=w[ok])
        corr = cov / np.sqrt(np.average((x - mx) ** 2, weights=w[ok]) * np.average((y[ok] - my) ** 2, weights=w[ok]) + 1e-12)
        if corr > best_r:
            best, best_r = r, corr
    return best


def density_per_km2(table: pd.DataFrame, radius_m: Optional[float] = None) -> np.ndarray:
    """People per km2 within ``radius_m`` of each cell of ``table`` (columns ``h3`` and ``population``).

    Args:
        table: The group's res-9 cells.
        radius_m: Radius in metres; None = the best correlated of ``POTENTIAL_RADII_M`` (``best_radius``).

    Returns:
        The buffer density of each cell.
    """
    from transitlos.access.neighbourhood import density_within

    r = best_radius(table) if radius_m is None else radius_m
    return density_within(table["h3"], table["population"].to_numpy(float), radius_m=r)


def fit_thresholds(table: pd.DataFrame, density: np.ndarray, radius_m: Optional[float] = None) -> Optional[dict]:
    """The fit of one group, or None when it degenerates (too few cells with a service and a density, no spread)."""
    fit = potential.fit_potential(density, table["level_of_service"].to_numpy(float))
    return None if fit is None else {**fit, "radius_m": best_radius(table) if radius_m is None else radius_m}


def flags_from_thresholds(table: pd.DataFrame, thr: Optional[dict]) -> np.ndarray:
    """Object array of ``more_housing`` / ``more_transit`` / None for each row of ``table`` (columns ``h3``, ``population``, ``level_of_service``)."""
    flags = np.full(len(table), None, dtype=object)
    if thr is None or not len(table):
        return flags
    density = density_per_km2(table, thr.get("radius_m", POTENTIAL_RADII_M[0]))
    los = table["level_of_service"].to_numpy(float)
    if thr.get("method") == "potential":
        return potential.potential_flags(density, los, thr, min_transit_density=DENSE_MIN_PER_KM2)
    ok = np.isfinite(density) & np.isfinite(los) & (density > 0)     # the earlier straight line: level_of_service ~ log(density)
    resid = np.full(len(table), np.nan)
    resid[ok] = los[ok] - (thr["slope"] * np.log(density[ok]) + thr["intercept"])
    flags[ok & (resid > thr["std"])] = "more_housing"
    flags[ok & (resid < -thr["std"]) & (density > DENSE_MIN_PER_KM2)] = "more_transit"
    return flags


def group_tables(state_dir: Path, group_dirname: str) -> Iterable[tuple]:
    """``(group id, res-9 table[h3, population, level_of_service])`` for every group folder of the state folder."""
    for d in sorted((Path(state_dir) / group_dirname).iterdir()):
        f = d / f"h3_res{FLAG_RESOLUTION}.geoparquet"
        if f.is_file():
            yield d.name, pd.read_parquet(f, columns=["h3", "population", "level_of_service"])


def state_thresholds(state_dir: Path, group_dirname: str, write: bool = True) -> dict:
    """``{group id: fit | None}`` for one state folder (written to ``<state>/equity_thresholds.json``)."""
    thr = {}
    for gid, t in group_tables(state_dir, group_dirname):
        r = best_radius(t)
        thr[gid] = fit_thresholds(t, density_per_km2(t, r), r)
    if write:
        (Path(state_dir) / THRESHOLDS_NAME).write_text(json.dumps(thr))
    return thr


def load_thresholds(state_dir: Path, group_dirname: str) -> dict:
    """The state's per-group fits (computed and saved when the file does not exist yet)."""
    f = Path(state_dir) / THRESHOLDS_NAME
    return json.loads(f.read_text()) if f.is_file() else state_thresholds(state_dir, group_dirname)


def state_flagged_cells(state_dir: Path, group_dirname: str, group_col: str, only_flagged: bool = True) -> pd.DataFrame:
    """Res-9 cells of every group of the state with ``equity_flag`` from THEIR group's own fit (``h3``, population, level_of_service, <group_col>)."""
    thr = load_thresholds(state_dir, group_dirname)
    parts = []
    for gid, t in group_tables(state_dir, group_dirname):
        t = t.copy()
        t["equity_flag"] = flags_from_thresholds(t, thr.get(gid))
        t[group_col] = gid
        parts.append(t[t["equity_flag"].notna()] if only_flagged else t)
    if not parts:
        return pd.DataFrame(columns=["h3", "population", "level_of_service", "equity_flag", group_col])
    out = pd.concat(parts, ignore_index=True)
    return out.sort_values("population", ascending=False).drop_duplicates("h3")   # a border cell listed by two groups: its larger share wins


def add_equity_flag(res9: pd.DataFrame, group_dirname: str, group_col: str, state_dirs: Optional[Iterable[Path]] = None) -> pd.DataFrame:
    """``res9`` (the map's res-9 table, column ``h3``) with ``equity_flag`` from each cell's own group fit. Lazy: only reads the groups' res-9 files."""
    flagged = pd.concat([state_flagged_cells(d, group_dirname, group_col, only_flagged=False) for d in (state_dirs or [])], ignore_index=True) if state_dirs else None
    out = res9.copy()
    if flagged is None or flagged.empty:
        out["equity_flag"] = None
        return out
    flagged = flagged.sort_values("population", ascending=False).drop_duplicates("h3")
    out["equity_flag"] = out["h3"].map(flagged.set_index("h3")["equity_flag"])
    out["equity_flag"] = out["equity_flag"].astype(object).where(out["equity_flag"].notna(), None)
    return out


def write_all_thresholds(data_dir: Path, group_dirname: str) -> int:
    """Recompute every state's ``equity_thresholds.json`` from the finished group outputs; returns the number of states."""
    n = 0
    for d in sorted(Path(data_dir).iterdir()):
        if (d / group_dirname).is_dir():
            state_thresholds(d, group_dirname)
            n += 1
    return n
