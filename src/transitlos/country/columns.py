"""The same columns at every level of a unit's tables.

:func:`fill_levels`: what the res-11 cells have and a coarser cell table, the sections or the municipalities lack is filled from the cells (people-weighted means; a label is the one of the most populated
cell), and the street metrics are added to every level (their density within 1 km and 3 km, the H3 levels also the amounts in the cell).

:func:`apply_scores`: the scores of a fit: ``level_of_service``, ``level_of_service_literature`` (the literature score of the same services) and ``predicted_transit_share``.
"""
from __future__ import annotations

from typing import Any

from pathlib import Path

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
from geohierarchy.sphere import sphere_xyz
from scipy.spatial import cKDTree

from ..access import neighbourhood as nb
from . import empty_cells
from .spec import CountrySpec
from .tables import own_cells

RES = (5, 7, 8, 9, 10, 11)
AMOUNTS, RADII = ("street_length_m", "street_intersections"), (1000.0, 3000.0)
DENSITY = [nb.buffer_column(c, r) for c in AMOUNTS for r in RADII]
SKIP = ("h3_cell", "__index_level_0__", "geometry")
HALO_DEG = 0.05   # more than the largest radius


def write(df: pd.DataFrame, f: Path, **options: Any) -> None:
    """Writes a table whole or not at all: an interrupted run leaves the old file."""
    part = f.with_suffix(".part")
    df.to_parquet(part, **options)
    part.replace(f)


def street_cells(streets: str | Path, ll: np.ndarray) -> pd.DataFrame:
    """The res-10 cells with streets around the points ``ll`` (lat, lon): amounts and densities. ``streets``: table of ``pygeofeatures.transport.streets`` of the country, by res-10 cell."""
    t = pd.read_parquet(streets, columns=list(AMOUNTS))
    near = {h3.latlng_to_cell(a, b, 5) for a, b in ll}
    near = {n for c in near for n in h3.grid_disk(c, 1)}
    t = t[[h3.cell_to_parent(c, 5) in near for c in t.index]]
    for c in AMOUNTS:
        for r, v in zip(RADII, nb.density_within_multi(list(t.index), t[c].to_numpy(float), RADII)):
            t[nb.buffer_column(c, r)] = v.astype(np.float32)
    return t


def groups(cells: pd.DataFrame, key: np.ndarray, cols: list) -> pd.DataFrame:
    """``cols`` of the cells by ``key``: people-weighted means of the numbers (the plain mean where nobody lives), the label of the most populated cell."""
    key = pd.Series(np.asarray(key), index=cells.index)
    ok = key.notna()
    cells, key = cells[ok], key[ok]
    pop = pd.to_numeric(cells["population"], errors="coerce").fillna(0).to_numpy(float)
    w = np.where(pd.Series(pop, index=cells.index).groupby(key).transform("sum").to_numpy() > 0, pop, 1.0)
    num = [c for c in cols if pd.api.types.is_numeric_dtype(cells[c])]
    v = cells[num].to_numpy(float)
    has = np.isfinite(v)
    top = pd.DataFrame(np.where(has, v, 0) * w[:, None], columns=num).groupby(key.to_numpy()).sum()
    den = pd.DataFrame(has * w[:, None], columns=num).groupby(key.to_numpy()).sum()
    out = (top / den.where(den > 0)).astype(np.float32)
    text = [c for c in cols if c not in num]
    if text:
        first = cells.assign(_k=key, _p=pop).sort_values("_p", ascending=False)
        out = out.join(first.groupby("_k")[text].first())
    return out


def polygon_of(ll: np.ndarray, polys: gpd.GeoDataFrame) -> np.ndarray:
    """``GEOID`` of the polygon every point (lat, lon) is in; missing outside all."""
    pts = gpd.GeoDataFrame({"i": np.arange(len(ll))}, geometry=gpd.points_from_xy(ll[:, 1], ll[:, 0]), crs=4326)
    j = gpd.sjoin(pts, polys[["GEOID", "geometry"]].to_crs(4326), how="left", predicate="within").drop_duplicates("i").set_index("i")
    return j["GEOID"].reindex(np.arange(len(ll))).to_numpy()


def fill_levels(spec: CountrySpec, code: str, streets: str | Path) -> str:
    """Gives every level of a unit the columns of its res-11 cells and the street metrics; safe to repeat."""
    d = spec.downloads(code)
    f11 = d / "h3_res11.parquet"
    c11 = pd.read_parquet(f11)
    c11 = c11.drop(columns=[c for c in c11.columns if c.startswith("street_") or c == "__index_level_0__"]).reset_index(drop=True)
    ids = c11["h3_cell"].astype(str)
    ll = np.array([h3.cell_to_latlng(c) for c in ids])
    st = street_cells(streets, ll)
    sll = np.array([h3.cell_to_latlng(c) for c in st.index])
    at = cKDTree(sphere_xyz(*sll.T)).query(sphere_xyz(*ll.T))[1]   # the street cell of a cell (its parent, or the next one)
    par = [h3.cell_to_parent(c, 10) for c in ids]
    c11 = pd.concat([c11, pd.DataFrame({c: st[c].to_numpy()[at] for c in DENSITY}), pd.DataFrame({c: (st[c].reindex(par).fillna(0).to_numpy() / 7).astype(np.float32) for c in AMOUNTS})], axis=1)
    write(c11, f11, compression="zstd")
    have = [c for c in c11.columns if c not in SKIP and c not in AMOUNTS]
    filled = 0
    for r in (10, 9, 8, 7, 5):
        f = d / f"h3_res{r}.parquet"
        t = pd.read_parquet(f)
        t = t.drop(columns=[c for c in t.columns if c.startswith("street_") or c == "__index_level_0__"]).reset_index(drop=True)
        cols = [c for c in have if c not in t.columns]
        new = groups(c11, [h3.cell_to_parent(c, r) for c in ids], cols)
        key = t["h3_cell"].astype(str)
        amount = st[list(AMOUNTS)] if r == 10 else st[list(AMOUNTS)].groupby([h3.cell_to_parent(c, r) for c in st.index]).sum()
        t = pd.concat([t, new.reindex(key).reset_index(drop=True), amount.reindex(key).fillna(0).astype(np.float32).reset_index(drop=True)], axis=1)
        write(t, f, compression="zstd")
        filled = max(filled, len(cols))
    for level in (spec.levels[3], spec.levels[2]):
        f = d / f"census_{level}.parquet"
        g = gpd.read_parquet(f)
        g = g.drop(columns=[c for c in g.columns if c.startswith("street_")]).reset_index(drop=True)
        cols = [c for c in have if c not in g.columns]
        new = groups(c11, polygon_of(ll, g), cols)
        lost = g.loc[~g["GEOID"].isin(new.index), ["GEOID", "geometry"]]   # a polygon without a populated cell centre: the values of the next cell
        if len(lost):
            p = lost.geometry.to_crs(4326).representative_point()
            i = cKDTree(sphere_xyz(*ll.T)).query(sphere_xyz(p.y, p.x))[1]
            new = pd.concat([new, c11.loc[i, cols].set_index(pd.Index(lost["GEOID"]))])
        g = gpd.GeoDataFrame(pd.concat([g, new.reindex(g["GEOID"]).reset_index(drop=True)], axis=1), geometry="geometry", crs=g.crs)
        write(g, f)
    return f"{code}: {len(c11)} cells, {len(st)} street cells, up to {filled} columns filled"


def wmean(g: pd.DataFrame, keys: object, cols: list[str]) -> pd.DataFrame:
    """People-weighted means of ``cols`` by ``keys`` (the plain mean where nobody lives)."""
    w = g["pop"].to_numpy(float)
    out = {}
    tot = pd.Series(w).groupby(keys).transform("sum").to_numpy()
    ww = np.where(tot > 0, w, 1.0)
    den = pd.Series(ww).groupby(keys).transform("sum").to_numpy()
    for c in cols:
        out[c] = (g[c].to_numpy(float) * ww / den)
    return pd.DataFrame(out).groupby(keys).sum()


COLS = {"los_fit": "level_of_service", "los_lit": "level_of_service_literature", "share_fit": "predicted_transit_share"}


def put(df: pd.DataFrame, new: pd.DataFrame, key: pd.Series) -> pd.DataFrame:
    """Writes the scores ``new`` (by id) into the rows of ``df`` with the ids ``key``."""
    for src, dst in COLS.items():
        v = key.map(new[src])
        df[dst] = v if dst == "predicted_transit_share" else v.fillna(0.0)
    return df


def literature_cells(spec: CountrySpec, code: str, tag: str = "literature") -> None:
    """``scoring/fit_cells_<tag>.parquet`` of a country without a fit of its own: the literature score of the unit's cells, no predicted share."""
    d = pd.read_parquet(spec.downloads(code) / "h3_res11.parquet", columns=["h3_cell", "population"])
    d = d[own_cells(spec, code, d["h3_cell"])].drop_duplicates("h3_cell")
    empty_cells.score(spec, code)
    los = pd.read_parquet(spec.unit(code) / "scoring" / "scores_default.parquet", columns=["h3", "los"]).drop_duplicates("h3").set_index("h3")["los"]
    pd.DataFrame({"h3": d["h3_cell"].astype(str), "pop": d["population"].fillna(0.0), "los_fit": d["h3_cell"].astype(str).map(los).fillna(0.0), "share_fit": np.nan}).to_parquet(
        spec.unit(code) / "scoring" / f"fit_cells_{tag}.parquet", index=False)


def apply_scores(spec: CountrySpec, code: str, tag: str) -> None:
    """Puts a fit's scores (``scoring/fit_cells_<tag>.parquet``: ``h3``, ``pop``, ``los_fit``, ``share_fit``) into every level of a unit; safe to repeat.

    Args:
        spec: The country.
        code: The unit.
        tag: Name of the fit.
    """
    fc = pd.read_parquet(spec.unit(code) / "scoring" / f"fit_cells_{tag}.parquet")
    lit = pd.read_parquet(spec.unit(code) / "scoring" / "scores_default.parquet", columns=["h3", "los"]).drop_duplicates("h3").set_index("h3")["los"]
    fc["los_lit"] = fc["h3"].map(lit).fillna(0.0)
    d = spec.downloads(code)
    uniq = fc["h3"].unique()
    for r in RES:
        f = d / f"h3_res{r}.parquet"
        if not f.is_file():
            continue
        if r == 11:
            new = fc.set_index("h3")[list(COLS)]
        else:
            par = pd.Series({c: h3.cell_to_parent(c, r) for c in uniq})
            new = wmean(fc.assign(k=fc["h3"].map(par)), fc["h3"].map(par).to_numpy(), list(COLS))
        df = pd.read_parquet(f)
        df = put(df, new, df["h3_cell"].astype(str))
        write(df, f)
    ll = np.array([h3.cell_to_latlng(c) for c in uniq])
    pts = gpd.GeoDataFrame({"h3": uniq}, geometry=gpd.points_from_xy(ll[:, 1], ll[:, 0]), crs=4326)
    for level in (spec.levels[3], spec.levels[2]):
        f = d / f"census_{level}.parquet"
        if not f.is_file():
            continue
        g = gpd.read_parquet(f)
        poly = g[["GEOID", "geometry"]].to_crs(4326)
        j = gpd.sjoin(pts, poly, how="inner", predicate="within")[["h3", "GEOID"]].drop_duplicates("h3")
        m = fc.merge(j, on="h3")
        new = wmean(m, m["GEOID"].to_numpy(), list(COLS))
        write(put(g, new, g["GEOID"].astype(str)), f)
