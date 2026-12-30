"""The tables of the units as the inputs of the page builder (``transitlos.map.build.build_city_map``).

Every unit was run with a margin of half the search reach, so its tables hold cells, sections and municipalities of its neighbours: only what lies in the unit is kept, so everything appears once. The
heavy levels (H3 7-11, census sections) are tiled one unit at a time (``fancymaps.tiles.units``); the frames passed to the builder for them are small samples.
"""
from __future__ import annotations

from typing import Dict, List, Optional

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import shapely

from pycensus.derived_columns import add_housing_columns, add_worldpop_shares

from ..map.empty_cells import outlines
from ..web.mode_columns import page_columns
from . import empty_cells
from .landuse import by_group
from .spec import CountrySpec

H3_RES = (5, 7, 8, 9, 10, 11)
EXTERNAL_H3 = (7, 8, 9, 10, 11)     # tiled one unit at a time
SAMPLE = 1500                       # rows per unit of their placeholders


def cells(spec: CountrySpec, code: str, res: int) -> pd.DataFrame:
    """The unit's own cells at a resolution."""
    df = pd.read_parquet(spec.downloads(code) / f"h3_res{res}.parquet")
    df = df.drop(columns=[c for c in df.columns if c.startswith("__")])
    add_housing_columns(df)
    add_worldpop_shares(df)
    return page_columns(df[own_cells(spec, code, df["h3_cell"])].reset_index(drop=True))


def own_cells(spec: CountrySpec, code: str, cells: pd.Series) -> np.ndarray:
    """True for the cells whose centre lies in the unit."""
    ll = np.array([h3.cell_to_latlng(c) for c in cells])
    return shapely.contains_xy(spec.polygons().loc[code, "geometry"], ll[:, 1], ll[:, 0])


def hex_frame(spec: CountrySpec, code: str, res: int, circles: bool = False, sample: Optional[int] = None) -> Optional[gpd.GeoDataFrame]:
    """:func:`cells` as hexagons or points; ``sample``: at most about so many, the extremes of every column among them. All hexagons include those of :mod:`.empty_cells`. None without a table."""
    if not (spec.downloads(code) / f"h3_res{res}.parquet").is_file():
        return None
    df = cells(spec, code, res)
    if not sample and not circles:
        empty = empty_cells.rows(spec, code, res, df["h3_cell"])
        use = spec.downloads(code) / f"landuse_empty_res{res}.parquet"
        if len(empty) and use.is_file():
            empty = empty.merge(pd.read_parquet(use), on="h3_cell", how="left")
        df = pd.concat([df, empty], ignore_index=True) if len(empty) else df
    if sample and len(df) > sample:
        pick = {*df.sample(sample, random_state=0).index}
        for c in df.select_dtypes("number").columns:
            if df[c].notna().any():
                pick.update((df[c].idxmax(), df[c].idxmin()))
        df = df.loc[sorted(pick)].reset_index(drop=True)
    ids = df["h3_cell"].tolist()
    geoms = (shapely.points([h3.cell_to_latlng(c)[1] for c in ids], [h3.cell_to_latlng(c)[0] for c in ids]) if circles
             else outlines(ids))
    return gpd.GeoDataFrame(df, geometry=geoms, crs=4326)


def census_frame(spec: CountrySpec, code: str, level: str) -> Optional[gpd.GeoDataFrame]:
    """The unit's own areas of a level (without those of the margin); None without a table."""
    f = spec.downloads(code) / f"census_{level}.parquet"
    if not f.is_file():
        return None
    g = gpd.read_parquet(f).to_crs(4326)
    g = g[spec.unit_of(g) == code].reset_index(drop=True)   # what belongs to the unit only: its tables hold a margin of the neighbours
    g = g.drop(columns=[c for c in g.columns if c.startswith("__")])
    add_housing_columns(g)
    add_worldpop_shares(g)
    return page_columns(g)


def section_of(spec: CountrySpec, code: str, points: np.ndarray) -> np.ndarray:
    """The census section of points (shapely, EPSG:4326) of a unit; None outside every section."""
    g, out = census_frame(spec, code, spec.levels[3])[["GEOID", "geometry"]], np.full(len(points), None, object)
    point, of = shapely.STRtree(g.geometry.to_numpy()).query(points, predicate="within")
    out[point[::-1]] = g["GEOID"].to_numpy(object)[of[::-1]]
    return out


def _weighted(df: pd.DataFrame, w: str = "population") -> Dict[str, float]:
    out = {}
    wt = df[w].fillna(0).to_numpy(float)
    for c in df.select_dtypes("number").columns:
        if c == w:
            out[c] = float(np.nansum(df[c]))
        elif c == "area_m2":
            out[c] = float(np.nansum(df[c]))
        else:
            v = df[c].to_numpy(float)
            ok = np.isfinite(v) & (wt > 0)
            out[c] = float((v[ok] * wt[ok]).sum() / wt[ok].sum()) if ok.any() else np.nan
    return out


def upper_levels(spec: CountrySpec, codes: List[str], municipalities: gpd.GeoDataFrame) -> Dict[str, gpd.GeoDataFrame]:
    """The two coarse levels (the processing units and the first level): their polygons with the population-weighted means (sums for counts) of their municipalities."""
    muni = municipalities.assign(prov=spec.unit_of(municipalities))
    rows = []
    for code in codes:
        m = muni[muni["prov"] == code]
        if len(m):
            rows.append({"GEOID": code, "name": spec.polygons().loc[code, "name"], "_first": spec.first_level.get(code, ""), **_weighted(m)})
    prov = pd.DataFrame(rows)
    pg = spec.polygons().loc[prov["GEOID"], "geometry"].to_numpy()
    prov = gpd.GeoDataFrame(prov, geometry=pg, crs=4326)
    cc = []
    for name, grp in prov.groupby("_first"):
        cc.append({"GEOID": name, "name": name, **_weighted(pd.DataFrame(grp.drop(columns=["geometry", "GEOID", "name", "_first"]))), "geometry": shapely.union_all(grp.geometry.to_numpy())})
    first = muni.assign(_first=muni["prov"].map(spec.first_level).fillna(""))
    cc = _with_land_use(gpd.GeoDataFrame(cc, crs=4326), by_group(first, "_first"))
    return {spec.levels[0]: cc, spec.levels[1]: _with_land_use(prov.drop(columns=["_first"]), by_group(muni, "prov"))}


def _with_land_use(level: gpd.GeoDataFrame, use: pd.DataFrame) -> gpd.GeoDataFrame:
    """The areas (by ``GEOID``) with the land use of their parts, by area instead of people."""
    return level.assign(**{c: level["GEOID"].map(use[c]) for c in use.columns})


def stops_frame(spec: CountrySpec, code: str) -> Optional[gpd.GeoDataFrame]:
    """The unit's own stops (those inside it) with their scores."""
    f = spec.unit(code) / "results" / "stops_by_id.parquet"
    if not f.is_file():
        return None
    t = pd.read_parquet(f)
    g = gpd.GeoDataFrame(t.drop(columns=["geometry"], errors="ignore"), geometry=gpd.points_from_xy(t["stop_lon"], t["stop_lat"]), crs=4326)
    g = g[shapely.contains_xy(spec.polygons().loc[code, "geometry"], t["stop_lon"].to_numpy(), t["stop_lat"].to_numpy())].reset_index(drop=True)
    g = g.rename(columns={"scoring_mode": "mode_category"}) if "scoring_mode" in g.columns and "mode_category" not in g.columns else g
    ff = spec.unit(code) / "results" / "stops_fit.parquet"
    if ff.is_file():   # the stop scores of the fitted model (mode, headway and speed factors and their product), as the cells' level of service
        fit = pd.read_parquet(ff).drop_duplicates("stop_id").set_index("stop_id")
        for c in ("mrc_score", "frequency_score", "speed_score", "stop_score"):
            if c in g.columns:
                g[c + "_literature"] = g[c]
            g[c] = g["stop_id"].map(fit[c]).where(g["stop_id"].isin(fit.index), g.get(c))
        for c in ("headway_minutes", "avg_speed_kmh"):   # the service of the stop's station, the one the cells use
            if c in fit:
                g[c] = g["stop_id"].map(fit[c]).fillna(g[c])
        if "score_station" in fit:   # the scoring station each stop takes its score from, and its lines
            g["score_station"], g["route_info"] = g["stop_id"].map(fit["score_station"]), g["stop_id"].map(fit["route_info"]).where(g["stop_id"].isin(fit.index), g["route_info"])
    return g


def routes_chunks(spec: CountrySpec, codes: List[str]) -> Dict[str, gpd.GeoDataFrame]:
    """Route lines per unit, cut at its border."""
    from . import lines as rl

    lines = rl.all_lines(spec)
    out = {}
    for c in codes:
        g = rl.cut(lines, spec.polygons().loc[c, "geometry"])
        if len(g):
            out[c] = g
    return out


def straight_chunks(spec: CountrySpec, codes: List[str]) -> Dict[str, gpd.GeoDataFrame]:
    """Per unit, the whole lines without a shape that pass there: for the card of a line, never drawn on the map."""
    from . import lines as rl

    lines, P = rl.straight_lines(spec), spec.polygons()
    return {c: g for c in codes if len(g := lines[lines.intersects(P.loc[c, "geometry"])])}


def assemble(spec: CountrySpec, codes: List[str]) -> dict:
    """Keyword arguments of ``build_city_map``: the coarse H3 resolution and the municipality and coarser levels in memory, the heavy levels as samples (tiled externally)."""
    h3_by_res: Dict[int, gpd.GeoDataFrame] = {}
    for res in H3_RES:
        parts = [hex_frame(spec, c, res, sample=SAMPLE if res in EXTERNAL_H3 else None) for c in codes]
        parts = [p for p in parts if p is not None and len(p)]
        if parts:
            h3_by_res[res] = gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), geometry="geometry", crs=4326)
    sec = [census_frame(spec, c, spec.levels[3]) for c in codes]
    sec = [s.head(SAMPLE) for s in sec if s is not None and len(s)]
    mun = [m for m in (census_frame(spec, c, spec.levels[2]) for c in codes) if m is not None and len(m)]
    municipality = gpd.GeoDataFrame(pd.concat(mun, ignore_index=True), geometry="geometry", crs=4326)
    census = {**upper_levels(spec, codes, municipality), spec.levels[2]: municipality, spec.levels[3]: gpd.GeoDataFrame(pd.concat(sec, ignore_index=True), geometry="geometry", crs=4326)}
    from pycensus import levels

    from . import sample

    return {"h3_by_resolution": h3_by_res, "census_by_level": census, "is_us": False, "country": levels.iso2(spec.country) or spec.country, "stats_by_area": {"metro": sample.national(spec, codes)},
            "stops_chunks": {c: g for c in codes if (g := stops_frame(spec, c)) is not None and len(g)}, "routes_chunks": routes_chunks(spec, codes)}
