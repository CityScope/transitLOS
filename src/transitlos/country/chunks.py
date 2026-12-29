"""The data behind the statistics panel, the ranking and the click cards of a nation-wide map: ``<map folder>/stats_chunks``.

The page's tables have fixed places for the levels: ``state`` is the first level of the country, ``county`` its processing unit and ``place`` the municipality, whatever their names are
(``transitlos.map.country_view`` gives the page the names).

``p_<unit>.json.gz``            the unit's populated res-8 cells, one list per column, plus ``place`` (index in the municipality list of its first level unit in ``index.json``, -1 = none)
``<first level>.json.gz``       a sample of its cells (``transitlos.web.stats_sample``: at most :data:`ROWS` rows whatever the size; the means and totals of every column are kept)
``m_<municipality>.json.gz``     the res-9 cells of a municipality of :data:`LARGE` people or more, like the first level's (at most :data:`ROWS`): the unit's res-8 cells are too few to read it alone
``index.json``                  per first level unit: name, bounding box, outline, its units and municipalities (names, populations; ``own``: has the table above)
``Nation.json.gz``              the same for the country
``nation_quantiles.json``       the 101 quantiles of every statistic over all cells
``outlines/``, ``un_areas.geojson`` :mod:`.outlines`
``rank_cells/``, ``popup_src/`` the cells of the ranking's "Rank by" (res 10) and of the click card (res 9)
"""
from __future__ import annotations

from typing import Optional, Union, Sequence

import gzip
import json
import logging
import shutil
from pathlib import Path

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import shapely

from ..web.marker_cells import area_of
from . import outlines
from .sample import is_count
from .spec import CountrySpec
from .tables import cells as own_table
from .tables import census_frame

log = logging.getLogger(__name__)
DIRNAME = "stats_chunks"
LARGE = 20_000  # people of a municipality with a table of its own
ROWS = 5000   # rows of the sample of the country and of a first level unit


def _cells(spec: CountrySpec, code: str, res: int) -> pd.DataFrame:
    return own_table(spec, code, res).assign(province=code)


def _section_table(spec: CountrySpec, code: str) -> pd.DataFrame:
    """The sections of a unit with their parents, what the ranking reads for its two finest levels."""
    t = census_frame(spec, code, spec.levels[3])
    ids = t["GEOID"].astype(str)
    up = {"place": spec.parent_of(ids, "municipality", t), "district": spec.parent_of(ids, "district", t)}
    return pd.DataFrame(t[["GEOID", "population", "level_of_service"]]).assign(county=code, **{k: v.to_numpy(object) for k, v in up.items() if v.notna().any()})


def _districts(spec: CountrySpec, sections: Sequence, table: pd.DataFrame) -> list:
    if "district" not in table:
        return [None] * len(sections)
    return pd.Series(list(sections), dtype=object).map(dict(zip(table["GEOID"].astype(str), table["district"]))).where(lambda v: v.notna(), None).tolist()


def _points(cells: Sequence[str]) -> gpd.GeoDataFrame:
    ll = np.array([h3.cell_to_latlng(c) for c in cells]).reshape(-1, 2)
    return gpd.GeoDataFrame({"_i": np.arange(len(cells))}, geometry=gpd.points_from_xy(ll[:, 1], ll[:, 0]), crs=4326)


def _assign(cells: Sequence[str], polys: gpd.GeoDataFrame) -> np.ndarray:
    j = gpd.sjoin(_points(cells), polys[["GEOID", "geometry"]], how="left", predicate="within").drop_duplicates("_i").sort_values("_i")
    return j["GEOID"].to_numpy()


def _rows(df: pd.DataFrame, cols: Optional[Sequence[str]] = None) -> dict:
    out = {"h3_cell": df["h3_cell"].tolist()}
    for c in cols or [c for c in df.columns if c not in ("h3_cell", "province", "geometry") and pd.api.types.is_numeric_dtype(df[c])]:
        v = df[c].to_numpy(float).round(2)
        out[c] = [None if not np.isfinite(x) else float(x) for x in v]
    return out


def first_level_chunk(spec: CountrySpec, name: str, codes: list, out: Path, names: dict) -> dict:
    """Write the statistics chunk of one first-level area; returns its hexagons and names."""
    cells = pd.concat([_cells(spec, c, 8) for c in codes], ignore_index=True)
    muni = gpd.GeoDataFrame(pd.concat([census_frame(spec, c, spec.levels[2])[["GEOID", "geometry"]] for c in codes], ignore_index=True), crs=4326)
    prov = spec.polygons().loc[codes].reset_index()[["GEOID", "name", "geometry"]]
    pcode = cells["province"].to_numpy()
    mcode = _assign(cells["h3_cell"], muni)
    pop = pd.to_numeric(cells["population"], errors="coerce").fillna(0.0)
    provs = [{"id": c, "name": str(prov.set_index("GEOID").loc[c, "name"]), "pop": int(pop[pcode == c].sum()), "vkm": 0} for c in codes]
    pidx = {c: i for i, c in enumerate(codes)}
    used = sorted({m for m in mcode if isinstance(m, str)}, key=lambda m: (names.get(m, m), m))
    midx = {m: i for i, m in enumerate(used)}
    pm = pop.groupby(pd.Series(mcode)).sum()
    places = [{"id": m, "name": names.get(m, m), "pop": int(pm.get(m, 0)), "vkm": 0} for m in used]
    place = np.array([midx.get(m, -1) if isinstance(m, str) else -1 for m in mcode])
    county_of = pd.Series(pcode)[pd.notna(pd.Series(mcode))].groupby(pd.Series(mcode)).agg(lambda v: v.value_counts().index[0])
    for p in places:
        p["c"] = pidx[county_of[p["id"]]]
    live = (pop > 0).to_numpy()
    for c in codes:
        k = live & (pcode == c)
        write_rows({**_rows(cells[k]), "place": place[k].tolist()}, out / f"p_{c}.json.gz")
    note = write_rows(_rows(cells[live]), out / f"{name}.json.gz", ROWS)
    log.info(f"{name}: {note}")
    _rank_and_popup(spec, name, codes, out, prov, muni)
    geom = shapely.union_all(prov.geometry.to_numpy()).simplify(0.02)
    polys = [geom] if geom.geom_type == "Polygon" else list(geom.geoms)
    return {"key": name, "name": name, "bbox": [round(v, 3) for v in prov.total_bounds], "rings": [[[round(x, 3), round(y, 3)] for x, y in p.exterior.coords] for p in polys],
            "counties": provs, "places": places, "vkm": 0, "cap": 0.0, "veh": 0.0, "n": len(cells), "pop": int(pop.sum())}


def large_places(spec: CountrySpec, codes: list, out: Path) -> int:
    """The tables of the large municipalities, noted in ``index.json``; returns their number."""
    f = Path(out) / "index.json"
    index = json.loads(f.read_text(encoding="utf-8"))
    large = {p["id"]: p for s in index["states"] for p in s["places"] if p["pop"] >= LARGE}
    for c in codes:
        muni = census_frame(spec, c, spec.levels[2])[["GEOID", "geometry"]]
        muni = muni[muni["GEOID"].astype(str).isin(large)]
        if not len(muni):
            continue
        cells = _cells(spec, c, 9)
        cells = cells[pd.to_numeric(cells["population"], errors="coerce") > 0].reset_index(drop=True)
        for place, t in cells.groupby(pd.Series(area_of(cells["h3_cell"], muni), dtype=object)):
            write_rows(_rows(t), Path(out) / f"m_{place}.json.gz", ROWS)
            large[place]["own"] = 1
    f.write_text(json.dumps(index, separators=(",", ":")), encoding="utf-8")
    return sum("own" in p for p in large.values())


def _rank_and_popup(spec: CountrySpec, name: str, codes: Sequence[str], out: Union[str, Path], prov: gpd.GeoDataFrame, muni: gpd.GeoDataFrame) -> None:
    from transitlos.map.popup_cells import write_popup_source
    from transitlos.map.ranking_tab import write_rank_cells

    sec = gpd.GeoDataFrame(pd.concat([census_frame(spec, c, spec.levels[3])[["GEOID", "geometry"]] for c in codes], ignore_index=True), crs=4326)
    try:   # the census sections of the first level unit (the ranking's section and district levels read them)
        secs = pd.concat([_section_table(spec, c) for c in codes], ignore_index=True)
        d = Path(out) / "section_data" / name
        d.mkdir(parents=True, exist_ok=True)
        secs.to_parquet(d / "section.geoparquet")
    except Exception as exc:  # noqa: BLE001
        log.warning(f"section table skipped for {name}: {exc!r}")
    try:
        c10 = pd.concat([_cells(spec, c, 10) for c in codes], ignore_index=True)
        c10 = c10[pd.to_numeric(c10["population"], errors="coerce").fillna(0) > 0].reset_index(drop=True)
        units = {"county": prov[["GEOID", "geometry"]], "place": muni, "section": sec,
                 "district": lambda o: _districts(spec, o.get("u_section", [None] * len(c10)), secs)}
        write_rank_cells(c10.rename(columns={"h3_cell": "h3"}), name, units, str(out))
    except Exception as exc:  # noqa: BLE001
        log.warning(f"rank cells skipped for {name}: {exc!r}")
    try:
        c9 = pd.concat([_cells(spec, c, 9) for c in codes], ignore_index=True)
        c9 = c9[pd.to_numeric(c9["population"], errors="coerce").fillna(0) > 0].reset_index(drop=True)
        write_popup_source(c9.rename(columns={"h3_cell": "h3"}), name, str(out), prov[["GEOID", "geometry"]])
    except Exception as exc:  # noqa: BLE001
        log.warning(f"popup cells skipped for {name}: {exc!r}")


def write_rows(cols: dict, f: Path, rows: int = 0) -> dict:
    """Writes a table of cells; with ``rows``, at most that many of them (the sample that keeps the area's means and totals)."""
    from transitlos.web.stats_sample import sample_area

    note = {}
    if rows:
        cols, note = sample_area(cols, [c for c in cols if c != "h3_cell" and is_count(c)], rows)
        cols = {k: [None if x is None else round(float(x), 4) for x in v] if isinstance(v, list) and k != "h3_cell" else v for k, v in cols.items()}
    with gzip.open(f, "wt", encoding="utf-8", compresslevel=6) as fh:
        json.dump(cols, fh, separators=(",", ":"))
    return note


def nation_quantiles(out: Path) -> None:
    """Write the national column quantiles of the chunks in ``out``."""
    columns: dict = {}
    for f in sorted(out.glob("p_*.json.gz")):
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            d = json.load(fh)
        for k, v in d.items():
            if k in ("h3_cell", "place"):
                continue
            columns.setdefault(k, []).append(np.array([np.nan if x is None else x for x in v], dtype="float64"))
    table = {}
    for k, parts in columns.items():
        a = np.concatenate(parts)
        a = a[np.isfinite(a)]
        if len(a) > 1:
            table[k] = [float(f"{x:.5g}") for x in np.percentile(a, np.arange(101))]
    (out / "nation_quantiles.json").write_text(json.dumps(table, separators=(",", ":")))


def metro_map(spec: CountrySpec, codes: list, out: Path) -> None:
    """``metro_map.json`` and ``core_map.json``: the official metropolitan areas (``spec.official_metro``; else the UN's) and the UN urban cores, levels of the ranking."""
    from transitlos.map.metro_areas import write_un_areas

    s = gpd.GeoDataFrame(pd.concat([census_frame(spec, c, spec.levels[3]) for c in codes], ignore_index=True), crs=4326)
    ids = s["GEOID"].astype(str)
    write_un_areas(s, spec.parent_of(ids, "municipality", s), out, spec.names() or _table_names(spec, codes), spec.metro_cache and str(spec.metro_cache),
                   spec.country if spec.official_metro else None)


def _table_names(spec: CountrySpec, codes: list) -> dict:
    """Municipality names of the tables, for a country without a file of them."""
    tables = [census_frame(spec, c, spec.levels[2]) for c in codes]
    return {str(i): n for t in tables if t is not None and "name" in t for i, n in zip(t["GEOID"], t["name"])}


def clear_ranking(out: Path) -> None:
    """Deletes the ranking tables of an earlier build: the page rebuilds them only when they are missing, and would keep its old scores."""
    for name in ("ranking.json", "ranking_top.json"):
        (out / name).unlink(missing_ok=True)
    shutil.rmtree(out / "ranking_cols", ignore_errors=True)


def build(spec: CountrySpec, codes: list, out_dir: Path) -> dict:
    """All the files of the statistics, the ranking and the cards of the units ``codes``; returns the ``stats_scope_cfg`` of ``build_city_map``."""
    out = Path(out_dir) / DIRNAME
    out.mkdir(parents=True, exist_ok=True)
    clear_ranking(out)
    names = spec.names() or _table_names(spec, codes)
    states = [first_level_chunk(spec, n, cs, out, names) for n, cs in spec.groups(codes).items()]
    (out / "index.json").write_text(json.dumps({"states": states}, separators=(",", ":")))
    log.info(f"{large_places(spec, codes, out)} large municipalities")
    metro_map(spec, codes, out)
    outlines.write_outlines(spec, codes, out)
    outlines.write_un_contours(spec, codes, out)
    outlines.write_boxes(spec, codes, out)
    cells = pd.concat([_cells(spec, c, 8) for c in codes], ignore_index=True)
    note = write_rows(_rows(cells[pd.to_numeric(cells["population"], errors="coerce") > 0]), out / "Nation.json.gz", ROWS)
    log.info(f"{spec.country}: {note}")
    nation_quantiles(out)
    log.info(f"stats chunks: {len(states)} first level units -> {out}")
    return {"dir": DIRNAME, "country": spec.country, "codes": dict(spec.codes), "split": True, "outlines": True, "min_zoom": 5, "address_zoom": 6, "dev_min_zoom": 8,
            **({"labels": {"metro": "Metro area"}} if spec.official_metro else {})}
