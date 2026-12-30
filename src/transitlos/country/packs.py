"""What the browser needs to score the country again: the stations with their services and a nested sample of the cells, and the hexagons of the development markers."""
from __future__ import annotations

import gzip
import itertools
import json
import shutil
import tempfile
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Callable, Optional

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .spec import CountrySpec
from .tables import cells, census_frame

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union

H3_LEVELS = (5, 7, 8, 9, 10, 11)      # the resolutions of the map
MARKER_RES = 9      # the level of the markers (map/build/city_map.py: development)
MARKER_COLUMNS = ["population_per_km2_buffer_1km", "pop_density", "population", "level_of_service", "level_of_service_literature", "unbuildable_share"]


def unit_cells(spec: CountrySpec, code: str, tag: str) -> pd.DataFrame:
    """The unit's own populated cells with their stations, people and census section."""
    f = spec.unit(code) / "scoring"
    own = pd.read_parquet(f / f"fit_cells_{tag}.parquet")
    own = own[own["pop"] > 0].drop_duplicates("h3")
    cs = pd.read_parquet(f / "cell_stops.parquet").drop_duplicates("h3").set_index("h3")
    k = sum(c.startswith("stop_") for c in cs.columns)
    t = cs.reindex(own["h3"].astype(str))
    st = t[[f"stop_{j}" for j in range(k)]].fillna(-1).to_numpy(np.int32)
    di = t[[f"dist_{j}" for j in range(k)]].fillna(0).clip(upper=65535).to_numpy(np.uint16)
    ll = np.array([h3.cell_to_latlng(c) for c in own["h3"]])
    pts = gpd.GeoDataFrame({"i": np.arange(len(own))}, geometry=gpd.points_from_xy(ll[:, 1], ll[:, 0]), crs=4326)
    sec = census_frame(spec, code, spec.levels[3])[["GEOID", "geometry"]].to_crs(4326)
    j = gpd.sjoin(pts, sec, how="left", predicate="within").drop_duplicates("i").set_index("i")["GEOID"].reindex(range(len(own)))
    d = pd.DataFrame({"id": [int(c, 16) for c in own["h3"]], "pop": own["pop"].to_numpy(np.float32), "los": own["los_fit"].to_numpy(np.float32), "lon": ll[:, 1], "lat": ll[:, 0], "section": j.to_numpy(object)})
    d["province"] = code
    d["st"], d["di"] = list(st), list(di)
    return d


def units(spec: CountrySpec, d: pd.DataFrame, table: Optional[pd.DataFrame]) -> dict:
    """Index, ids and place among the hexagon sizes of the census unit of every cell, for the levels of ``unit_res``."""
    sec = d["section"].where(d["section"].notna(), "")
    first, unit, municipality, section = spec.levels
    up = {level: spec.parent_of(sec, level, table).fillna("") for level in ("municipality", "district")}
    cols = {first: d["province"].map(spec.first_level), unit: d["province"], municipality: up["municipality"], "district": up["district"], section: sec}
    out = {}
    for (name, v), res in zip(cols.items(), spec.unit_res):
        ids = np.array(sorted(set(v) - {""}))
        if not len(ids):
            continue
        u = pd.Index(ids).get_indexer(v)
        out[name] = (u.astype(np.int32), ids.tolist(), res)
    return out


def share_levels(spec: CountrySpec, out_dir: Union[str, Path], names: Optional[Callable] = None) -> Optional[int]:
    """The survey areas of the observed transit shares (``transitlos.web.survey_areas``); their number, None if no unit has a survey.

    Args:
        spec: The country.
        out_dir: Folder of the map.
        names: ``names`` of :func:`transitlos.web.survey_areas.write`.
    """
    from ..fit.survey_year import survey_years
    from ..web import survey_areas

    areas, parts = [], []
    for code in spec.finished():
        f = spec.unit(code) / "results" / "outcomes.parquet"
        if not f.is_file():
            continue
        a = gpd.read_parquet(f, columns=["GEOID", "share_tc", "polygon_type", "survey_date", "geometry"]).to_crs(4326)
        a = a[np.isfinite(a["share_tc"]) & a["polygon_type"].isin(list(survey_areas.NAMES))]
        if not len(a):
            continue
        areas.append(a.assign(unit=code, level=a["polygon_type"].map(survey_areas.NAMES), share=a["share_tc"], year=survey_years(a["survey_date"])))
        folder, table = spec.unit(code) / "scoring", spec.downloads(code) / "h3_res11.parquet"
        d = pd.read_parquet(folder / "fit_cells_national.parquet", columns=["h3", "pop", "los_fit"]).rename(columns={"los_fit": "Fit"}).drop_duplicates("h3")
        d = d[d["pop"] > 0].merge(pd.read_parquet(folder / "scores_default.parquet", columns=["h3", "los"]).rename(columns={"los": "Literature"}).drop_duplicates("h3"), on="h3", how="left")
        have = pq.read_schema(table).names
        walk = {f"{k}_commute_share": f"{k}_share" for k in ("walk", "active") if f"{k}_commute_share" in have}
        d = d.merge(pd.read_parquet(table, columns=["h3_cell", *walk]).rename(columns={"h3_cell": "h3", **walk}).drop_duplicates("h3"), on="h3", how="left")
        parts.append(d.assign(h3=np.array([int(c, 16) for c in d["h3"]], np.uint64)))
    if not areas:
        return None
    return survey_areas.write(Path(out_dir) / spec.web, pd.concat(areas, ignore_index=True), pd.concat(parts, ignore_index=True).drop_duplicates("h3"), ["Fit", "Literature"], names)


def scoring_pack(spec: CountrySpec, out_dir: Union[str, Path], presets: list, tag: str = "national") -> dict:
    """The stations' services and the nested sample of the cells (``transitlos.web.sample_pack``), so the page rescores the country without all its cells.

    Args:
        spec: The country.
        out_dir: Folder of the map; run after :mod:`.chunks`.
        presets: The scorings that are baked, the first one being the page's (``name``, ``params``, ``custom``, ``share_mapping``).
        tag: Name of the fit in the units' ``scoring/fit_cells_<tag>.parquet``.
    """
    from ..web import sample_pack
    from ..web.cellscore import cell_scores

    out = Path(out_dir)
    sections = pd.concat([pd.DataFrame(census_frame(spec, c, spec.levels[3]).drop(columns="geometry")) for c in spec.finished()], ignore_index=True) if len(spec.section_digits) < 2 else None
    with ProcessPoolExecutor(6, mp_context=get_context("spawn")) as ex:
        d = pd.concat(ex.map(unit_cells, itertools.repeat(spec), spec.finished(), itertools.repeat(tag)), ignore_index=True)
    d = d.drop_duplicates("id").sort_values("id", kind="stable").reset_index(drop=True)
    width = max(map(len, d["st"]))       # a unit with fewer stations per cell has a narrower table
    st, di = np.full((len(d), width), -1, np.int32), np.zeros((len(d), width), np.uint16)
    for w in d["st"].map(len).unique():
        i = np.flatnonzero(d["st"].map(len) == w)
        st[i, :w], di[i, :w] = np.stack(d["st"].iloc[i].to_numpy()), np.stack(d["di"].iloc[i].to_numpy())
    d = d.drop(columns=["st", "di"])
    z = np.load(spec.scoring / "profiles.npz")
    mode, h, v = z["mode"].copy(), z["h"], z["v"]       # the real speeds: the curve of the score limits them
    h = np.where((h > spec.headway_max) & (h < spec.headway_max + 5), spec.headway_max + 5, h)      # past the step of the sampled headway curve: these services count nothing, as in the tables
    used = np.unique(st[st >= 0])          # only the stations somebody can walk to
    new = np.full(len(mode), -1, np.int32)
    new[used] = np.arange(len(used))
    st = np.where(st >= 0, new[st], -1).astype(np.int32)
    n_of = (mode >= 0).sum(1)
    order = np.argsort(mode < 0, axis=1, kind="stable")
    mode, h, v = (np.take_along_axis(a, order, 1)[used][:, : int(n_of.max())] for a in (mode, h, v))
    web = out / spec.web
    shutil.rmtree(web, ignore_errors=True)
    web.mkdir(parents=True)
    P = presets
    loc = pd.read_parquet(spec.scoring / "stations.parquet").iloc[used]
    meta = {"S": len(used), "P": mode.shape[1], "nc": len(d), "K": st.shape[1], "cell_res": 11, "params": P[0]["params"], "count_columns": ["Population"], "name": spec.country, "has_ids": True, "has_ll": True}
    stops = {"stop_mode.bin": mode.astype(np.int8), "stop_h.bin": np.nan_to_num(h).astype(np.float32), "stop_v.bin": np.nan_to_num(v).astype(np.float32), "stop_np.bin": n_of[used].astype(np.int32),
             "stop_lonlat.bin": loc[["lon", "lat"]].to_numpy(np.float32)}
    with tempfile.TemporaryDirectory(dir=out) as tmp:       # the cells themselves are not published
        t = Path(tmp)
        (t / "meta.json").write_text(json.dumps(meta))
        for n, a in {**stops, "cell_station.bin": st, "cell_dist.bin": di, "cell_counts.bin": d["pop"].to_numpy(np.float32), "cell_h3.bin": d["id"].to_numpy(np.uint64), "cell_ll.bin": d[["lon", "lat"]].to_numpy(np.float32)}.items():
            a.tofile(t / n)
        s = cell_scores(t, P[0]["params"])
        print(f"{len(d):,} cells, {len(used):,} stations x {mode.shape[1]}; against the tables: 99.9 % within {np.quantile(np.abs(s - d['los']), .999):.2f} points, worst {np.abs(s - d['los']).max():.2f}", flush=True)
        ix = sample_pack.build_pack(t, P, web / "sdb", levels=H3_LEVELS, extra_units=units(spec, d, sections))
        for name in ("Nation", *sorted(set(spec.first_level.values()))):     # the sampled tables of the statistics (stats_chunks): their cells' scores under a Custom score
            f = out / "stats_chunks" / f"{name}.json.gz"
            if f.is_file():
                sample_pack.build_stats_pack(t, P, web / "stats" / name, {"rows": json.loads(gzip.decompress(f.read_bytes()))["h3_cell"]})
    (web / "meta.json").write_text(json.dumps(meta))
    for n, a in stops.items():
        (web / f"{n}.gz").write_bytes(gzip.compress(np.ascontiguousarray(a).tobytes(), 9, mtime=0))
    (out / "presets.json").write_text(json.dumps(P))
    size = sum(f.stat().st_size for f in web.rglob("*") if f.is_file())
    print(f"{len(ix['tiles'])} tiles, {size / 1e6:.1f} MB; largest error " + ", ".join(f"{l['name']} {l['error']:.2f}" for l in ix["levels"]), flush=True)
    return ix


def markers(spec: CountrySpec, out_dir: Union[str, Path]) -> int:
    """The hexagons of the "more transit / more housing" borders (``transitlos.web.marker_cells``) with :data:`MARKER_COLUMNS`."""
    from ..web import marker_cells

    d = pd.concat([cells(spec, c, MARKER_RES).reindex(columns=["h3_cell", *MARKER_COLUMNS]) for c in spec.finished()], ignore_index=True)
    return marker_cells.write(Path(out_dir) / spec.web / "markers.bin.gz", d, MARKER_COLUMNS)


def share_years(spec: CountrySpec) -> str:
    """Years of the surveys of the observed transit shares, as text."""
    from ..fit.survey_year import survey_years
    from ..web.survey_areas import year_text

    files = [f for f in (spec.unit(code) / "results" / "outcomes.parquet" for code in spec.finished()) if f.is_file()]
    return year_text(y for f in files for y in survey_years(pd.read_parquet(f, columns=["survey_date"])["survey_date"]))
