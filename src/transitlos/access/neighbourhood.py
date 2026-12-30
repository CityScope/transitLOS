"""Neighbourhood (buffer) statistics of H3 grids.

`density_within(cells, values, radius_m=1000)`: for every H3 cell, the sum of `values` over the grid's cells whose centres lie within
`radius_m` of its centre, divided by those cells' total area (per km2): :mod:`geohierarchy.h3_convolution`.
"""
from __future__ import annotations

import numpy as np

from geohierarchy.h3_convolution import disk_sum
from geohierarchy.h3_vector import cell_areas, cell_ids

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Sequence
    import geopandas as gpd
    import pandas as pd

# Residents per km2 within each radius of the cell, on every map and census layer.
DENSITY_RADII = (("population_per_km2_buffer_500m", 500.0), ("population_per_km2_buffer_1km", 1000.0), ("population_per_km2_buffer_2km", 2000.0),
                 ("population_per_km2_buffer_3km", 3000.0), ("population_per_km2_buffer_4km", 4000.0), ("population_per_km2_buffer_5km", 5000.0))
DENSITY_COLUMNS = tuple(c for c, _ in DENSITY_RADII)

# The general name of a buffer density: ``<column>_per_km2_buffer_<radius>`` (``population_per_km2_buffer_3km``, ``worldpop_population_per_km2_buffer_500m``): the column summed over the cells within
# the radius, per km2 of those cells. These are the only names written; the older spelling (``population_per_km2_buffer_3km``) is no longer produced (``legacy_buffer_name`` maps it for reading old files).
RADII_M = tuple(r for _, r in DENSITY_RADII)
#: the populations whose buffers are built by default: the best census population, WorldPop, and the Global Building Atlas population estimate
BUFFER_POPULATIONS = ("population", "worldpop_population", "gba_population")


def radius_label(radius_m: float) -> str:
    """``500m`` below a kilometre, ``3km`` from one kilometre up."""
    return f"{int(radius_m)}m" if radius_m < 1000 else f"{radius_m / 1000:g}km"


def buffer_column(column: str, radius_m: float) -> str:
    """Name of the buffer density of ``column`` within ``radius_m``: ``<column>_per_km2_buffer_<radius>``."""
    return f"{column}_per_km2_buffer_{radius_label(radius_m)}"


def legacy_buffer_name(column: str, radius_m: float) -> str:
    """The older name of the same column of the three default populations (``population_per_km2_buffer_3km``, ``worldpop_population_per_km2_buffer_3km``, ``gba_population_per_km2_buffer_3km``); the census one for ``population``."""
    prefix = {"population": "", "worldpop_population": "worldpop_", "gba_population": "gba_"}[column]
    return f"{prefix}pop_density_{radius_label(radius_m)}"


def density_within(cells: np.ndarray, values: np.ndarray, radius_m: float = 1000.0) -> np.ndarray:
    """Per cell: the sum of ``values`` over the cells within ``radius_m`` (itself included) per km2 of those cells.

    Args:
        cells: H3 ids (text or numbers) of one resolution.
        values: Value per cell (residents).
        radius_m: Radius (m).

    Returns:
        Density per cell (per km2).
    """
    return density_within_multi(cells, values, (radius_m,))[0]


def density_within_multi(cells: np.ndarray, values: np.ndarray, radii: Sequence[float]) -> list:
    """:func:`density_within` for several radii: a list of arrays in the order of ``radii``.

    Args:
        cells: H3 ids of one resolution.
        values: Value per cell.
        radii: Radii (m).
    """
    if not len(cells):
        return [np.full(0, np.nan) for _ in radii]
    ids, row = np.unique(cell_ids(cells), return_inverse=True)
    both = np.column_stack([np.bincount(row, np.nan_to_num(np.asarray(values, float)), len(ids)), cell_areas(ids)])
    sums = (disk_sum(ids, both, r)[row] for r in radii)
    return [s[:, 0] / s[:, 1] for s in sums]


#: residents plus workplaces per km2 within each radius, where a map has workplaces: preferred to the residents alone by the potential, the correlations and the share models
POP_WORKPLACES = "pop_workplaces_total"
POP_WORKPLACES_COLUMNS = tuple(buffer_column(POP_WORKPLACES, r) for r in RADII_M)


def add_pop_workplaces_densities(df: pd.DataFrame, cell_col: str = "h3_cell", col: str = POP_WORKPLACES) -> pd.DataFrame:
    """`df` with :data:`POP_WORKPLACES_COLUMNS` (residents plus workplaces per km2 within every radius), from its count column ``col``; unchanged without it.

    Args:
        df: Table of cells.
        cell_col: H3 id column.
        col: Residents plus workplaces of every cell.
    """
    if df is None or len(df) == 0 or cell_col not in df.columns or col not in df.columns:
        return df
    v = density_within_multi(df[cell_col].astype(str).to_numpy(), df[col].to_numpy(dtype=float), RADII_M)
    return df.assign(**dict(zip(POP_WORKPLACES_COLUMNS, v)))


def add_densities(df: pd.DataFrame, cell_col: str = "h3", pop_col: str = "population") -> pd.DataFrame:
    """`df` with every DENSITY_RADII column (residents per km2 within 500 m / 1 / 2 / 3 / 4 / 5 km); unchanged without the two columns.

    Args:
        df: Table of cells.
        cell_col: H3 id column.
        pop_col: Residents column.
    """
    if df is None or len(df) == 0 or cell_col not in df.columns or pop_col not in df.columns:
        return df
    df = df.copy()
    vals = density_within_multi(df[cell_col].astype(str).to_numpy(), df[pop_col].to_numpy(dtype=float), [r for _, r in DENSITY_RADII])
    for (col, _), v in zip(DENSITY_RADII, vals):
        df[col] = v
    return df


def add_density_1km(df: pd.DataFrame, cell_col: str = "h3", pop_col: str = "population", out_col: str = "population_per_km2_buffer_1km") -> pd.DataFrame:
    """`df` with `out_col` = residents per km2 within 1 km of each cell (see `density_within`); unchanged without the two columns.

    Args:
        df: Table of cells.
        cell_col: H3 id column.
        pop_col: Residents column.
        out_col: Output column.
    """
    if df is None or len(df) == 0 or cell_col not in df.columns or pop_col not in df.columns:
        return df
    df = df.copy()
    df[out_col] = density_within(df[cell_col].astype(str).to_numpy(), df[pop_col].to_numpy(dtype=float))
    return df


def densities_to_polygons(polys: gpd.GeoDataFrame, cells: pd.DataFrame, cols: Sequence[str] = DENSITY_COLUMNS, cell_col: str = "h3", pop_col: str = "population") -> gpd.GeoDataFrame:
    """`polys` with each of `cols` = residents-weighted mean of that cell column over the H3 cells whose centre lies in each polygon (the
    densities its residents live in); NaN where no populated cell centre falls inside. One spatial join for all columns.

    Args:
        polys: Polygons.
        cells: Cells with the density columns.
        cols: Density columns.
        cell_col: H3 id column.
        pop_col: Residents column.
    """
    import geopandas as gpd
    import h3
    import pandas as pd

    cols = [c for c in cols if c in cells.columns]
    c = cells[[cell_col, pop_col] + cols].copy()
    c = c[pd.to_numeric(c[pop_col], errors="coerce").fillna(0) > 0]
    out = polys.copy()
    if not len(c) or not len(out) or not cols:
        for k in cols:
            out[k] = np.nan
        return out
    ll = np.array([h3.cell_to_latlng(str(x)) for x in c[cell_col]])
    pts = gpd.GeoDataFrame({"_w": c[pop_col].to_numpy(dtype=float), **{f"_d{i}": c[k].to_numpy(dtype=float) for i, k in enumerate(cols)}},
                           geometry=gpd.points_from_xy(ll[:, 1], ll[:, 0]), crs=4326).to_crs(out.crs or 4326)
    left = gpd.GeoDataFrame({"_pi": np.arange(len(out))}, geometry=out.geometry.to_numpy(), crs=out.crs or 4326)
    j = gpd.sjoin(pts, left, predicate="within", how="inner")
    for i, k in enumerate(cols):
        ok = np.isfinite(j[f"_d{i}"].to_numpy())
        jj = j[ok]
        g = jj.assign(_wd=jj["_w"] * jj[f"_d{i}"]).groupby("_pi")[["_wd", "_w"]].sum()
        v = np.full(len(out), np.nan)
        v[g.index.to_numpy()] = (g["_wd"] / g["_w"]).to_numpy()
        out[k] = v
    return out


def density_1km_to_polygons(polys: gpd.GeoDataFrame, cells: pd.DataFrame, cell_col: str = "h3", pop_col: str = "population", dens_col: str = "population_per_km2_buffer_1km",
                            out_col: str = "population_per_km2_buffer_1km") -> gpd.GeoDataFrame:
    """`polys` (GeoDataFrame) with `out_col` = residents-weighted mean of `dens_col` over the H3 cells whose centre lies in each polygon
    (the 1 km density the polygon's residents live in); NaN where no populated cell centre falls inside.

    Args:
        polys: Polygons.
        cells: Cells with the density column.
        cell_col: H3 id column.
        pop_col: Residents column.
        dens_col: Density column of the cells.
        out_col: Output column.
    """
    import geopandas as gpd
    import h3
    import pandas as pd

    c = cells[[cell_col, pop_col, dens_col]].copy()
    c = c[pd.to_numeric(c[pop_col], errors="coerce").fillna(0) > 0]
    out = polys.copy()
    if not len(c) or not len(out):
        out[out_col] = np.nan
        return out
    ll = np.array([h3.cell_to_latlng(str(x)) for x in c[cell_col]])
    pts = gpd.GeoDataFrame({"_w": c[pop_col].to_numpy(dtype=float), "_d": c[dens_col].to_numpy(dtype=float)},
                           geometry=gpd.points_from_xy(ll[:, 1], ll[:, 0]), crs=4326).to_crs(out.crs or 4326)
    pts = pts[np.isfinite(pts["_d"])]
    left = gpd.GeoDataFrame({"_pi": np.arange(len(out))}, geometry=out.geometry.to_numpy(), crs=out.crs or 4326)
    j = gpd.sjoin(pts, left, predicate="within", how="inner")
    g = j.assign(_wd=j["_w"] * j["_d"]).groupby("_pi")[["_wd", "_w"]].sum()
    v = np.full(len(out), np.nan)
    v[g.index.to_numpy()] = (g["_wd"] / g["_w"]).to_numpy()
    out[out_col] = v
    return out


def nearest_cell_density(polys: gpd.GeoDataFrame, cells: pd.DataFrame, cell_col: str = "h3", dens_col: str="population_per_km2_buffer_1km") -> np.ndarray:
    """For each polygon: `dens_col` of the populated cell whose centre is nearest to the polygon's representative point (a list of
    columns: a 2-D array, one column each).

    Args:
        polys: Polygons.
        cells: Cells with the density column(s).
        cell_col: H3 id column.
        dens_col: Density column or list of columns.
    """
    import geopandas as gpd
    import h3

    many = not isinstance(dens_col, str)
    cols = list(dens_col) if many else [dens_col]
    c = cells[[cell_col] + cols].dropna()
    ll = np.array([h3.cell_to_latlng(str(x)) for x in c[cell_col]])
    pts = gpd.GeoDataFrame({f"_d{i}": c[k].to_numpy(dtype=float) for i, k in enumerate(cols)}, geometry=gpd.points_from_xy(ll[:, 1], ll[:, 0]), crs=4326).to_crs(3857)
    rp = gpd.GeoDataFrame({"_pi": np.arange(len(polys))}, geometry=polys.geometry.representative_point().to_numpy(), crs=polys.crs or 4326).to_crs(3857)
    j = gpd.sjoin_nearest(rp, pts, how="left").drop_duplicates("_pi").sort_values("_pi")
    a = j[[f"_d{i}" for i in range(len(cols))]].to_numpy(dtype=float)
    return a if many else a[:, 0]
