"""The statistics baked into the stats panel next to the cell columns: the density curve of the development view and the census correlations."""
from __future__ import annotations

from typing import Callable

import re
from typing import List, Mapping, Optional

import geopandas as gpd
import numpy as np
import pandas as pd

from geohierarchy.resolution import MEDIUM

from .fields import is_relative_field
from .native_resolution import fine_columns

BUFFER_FIELD = "population_per_km2_buffer_1km"             # people per km2 within 1 km: the density of the development potential
WORKPLACES_BUFFER_FIELD = "pop_workplaces_total_per_km2_buffer_1km"    # people and workplaces, used instead wherever the map has workplaces
OWN_DENSITY = {BUFFER_FIELD: ("pop_density",), WORKPLACES_BUFFER_FIELD: ("pop_workplaces_density", "workplaces_and_population_density", "pop_density")}      # the same of the cell itself
DENSITY_FIELDS = ("pop_workplaces_density", "workplaces_and_population_density", "pop_density")                          # the cell's own density, when there is no buffer density


def density_field(gdf: gpd.GeoDataFrame) -> Optional[str]:
    """The density column the development view uses: of people and workplaces within 1 km where the map has workplaces, else of people within 1 km; else the cell's own. None when the grid has no density."""
    return next((f for f in (WORKPLACES_BUFFER_FIELD, BUFFER_FIELD, *DENSITY_FIELDS) if f in gdf.columns), None)


def own_density(gdf: gpd.GeoDataFrame, field: str) -> Optional[np.ndarray]:
    """The cell's own density that goes with the buffer density ``field`` (``stats.potential.potential_flags``); None when there is none."""
    own = next((c for c in OWN_DENSITY.get(field, ()) if c in gdf.columns), None)
    return None if own is None else gdf[own].to_numpy(float)


def equity_curve(gdf: gpd.GeoDataFrame, share_of_los: Optional[Callable] = None) -> Optional[dict]:
    """``{"field", "x", "y", "qx", "qy", "bx", "by", "bqx", "bqy"}`` (``stats.potential.curve_points``): the two curves between density and level of service (None when they cannot be fitted); one monotone curve pair for the whole study area.
    ``share_of_los``: the place's transit-share model (level of service -> share), which sets the reference level of the flags and adds ``"sh"``.
    """
    from ...stats import potential

    field = density_field(gdf)
    if field is None or "level_of_service" not in gdf.columns:
        return None
    d, s = gdf[field].to_numpy(float), gdf["level_of_service"].to_numpy(float)
    w = gdf["population"].to_numpy(float) if "population" in gdf.columns else None
    ub = gdf["unbuildable_share"].to_numpy(float) if "unbuildable_share" in gdf.columns else None   # land that takes no housing (pygeofeatures.landuse)
    fit = potential.fit_potential(d, s, w, share_of_los=share_of_los, unbuildable=ub, own_density=own_density(gdf, field))
    pts = potential.curve_points(fit)
    if pts is None:
        return None
    return {"field": field, **pts}


CORRELATION_DENSITY = "population_per_km2_buffer_3km"     # what the correlations hold constant: the people within 3 km


def _is_density(name: str) -> bool:
    """Another measure of how many people live (or live and work) around: what is held constant already. The density of workplaces alone is a variable like the others."""
    return name != "workplaces_density" and ("density" in name or re.search("(population|pop_workplaces(_total)?)_per_km2", name) is not None)


def correlation_payload(gdf: gpd.GeoDataFrame, fields: List[str], labels: Optional[Mapping[str, int]] = None, places: Optional[np.ndarray] = None) -> Optional[dict]:
    """The census variables of ``fields`` ranked by what they add to the density of people within 3 km in explaining the level of service (``transitlos.stats.correlation``).

    A column of low or very low resolution (``geohierarchy.resolution``) looks stronger than the same data at a fine one: it is corrected by what the fine
    columns do over the same units, and left out with fewer than 30 units. ``labels``: label of each column (``native_resolution.column_labels``). ``places``: place of each cell (the city, where several are
    pooled); each is then compared only with itself.

    None when the grid has no density, no H3 cells to group by, too few cells, or scipy / scikit-learn are not installed (the panel then says so).
    """
    try:
        from ...stats import correlation
    except ImportError:
        return None
    field = CORRELATION_DENSITY if CORRELATION_DENSITY in gdf.columns else density_field(gdf)
    if field is None or "h3_cell" not in gdf.columns or "level_of_service" not in gdf.columns or "population" not in gdf.columns:
        return None
    every, fields = fields, fine_columns(fields, labels)
    try:
        _y, _d, _w = (gdf[c].to_numpy(float) for c in ("level_of_service", field, "population"))
        groups = correlation.spatial_groups(gdf["h3_cell"].astype(str).tolist(), valid=np.isfinite(_y) & np.isfinite(_d) & (_d > 0) & np.isfinite(_w) & (_w > 0))   # the blocks of the cells the correlation uses
        if groups is None:
            return None
        names = [f for f in every if f in gdf.columns and f != field and not f.startswith("level_of_service") and is_relative_field(f) and not _is_density(f)
                 and not f.startswith("predicted_") and not f.endswith("_resolution")]   # the score under another scoring, or a prediction made from the score, explains it by itself; the labels are not census data
        variables = {f: gdf[f].to_numpy(float) for f in names}
        resolution = {}   # the label of the polygon each cell's value came from, in the `<source prefix>_resolution` column of the source of the variable
        for f in (f for f in names if f in fields):
            pre = max((c[:-len("resolution")] for c in gdf.columns if c.endswith("_resolution") and f.startswith(c[:-len("resolution")])), key=len, default=None)
            if pre:
                resolution[f] = gdf[pre + "resolution"].to_numpy(float)
        import h3

        ll = np.array([h3.cell_to_latlng(c) for c in gdf["h3_cell"].astype(str).tolist()])
        out = correlation.correlation(gdf["level_of_service"].to_numpy(float), gdf[field].to_numpy(float), gdf["population"].to_numpy(float), variables, groups, top=500,
                                      resolution=resolution or None, local_top=100, lon=ll[:, 1], lat=ll[:, 0], places=places, coarse=[f for f in names if f not in fields])
        if out is not None:
            out["columns"] = _usable_columns(gdf, [f for f in fields if f in gdf.columns and f != "level_of_service"], resolution)   # what the panel offers to bin or correlate by
        return out
    except (ImportError, ValueError, np.linalg.LinAlgError):
        return None


def _usable_columns(gdf: gpd.GeoDataFrame, names: List[str], resolution: dict, min_share: float = 0.5) -> List[str]:
    """The columns the panel may bin or correlate by: those with a value (at medium or high resolution, where the source labels it) for at least ``min_share`` of the people."""
    w = gdf["population"].to_numpy(float)
    w = np.where(np.isfinite(w) & (w > 0), w, 0.0)
    total = float(w.sum())
    out = []
    for f in names:
        v = gdf[f].to_numpy(float) if pd.api.types.is_numeric_dtype(gdf[f]) else None
        if v is None or total <= 0:
            continue
        good = np.isfinite(v)
        if f in resolution:
            good &= np.asarray(resolution[f], float) >= MEDIUM
        if float(w[good].sum()) / total >= min_share and np.nanstd(v[good]) > 0:
            out.append(f)
    return out
