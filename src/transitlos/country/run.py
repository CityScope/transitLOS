"""The scoring of a country, unit by unit (``transitlos.access.chunk_run``).

    national(spec)                   once: the stations and profiles of every feed (those that share a service day together) and the long-distance flag of each station
    part(spec, folder, osm_dir)      per unit: the candidate lists of its zone (unit + margin = half the reach)
    merge(spec, folder, folders)     per unit, after every part exists: union with the neighbours' lists, one cap, own cells only

Files: ``data/scoring/stations.parquet``, ``profiles.npz``, ``feed_groups.parquet``, ``feed_days.json`` and ``station_lines.parquet``; the editor's tables in ``data/editor_routes``; per unit ``scoring/part.parquet``, ``cell_stops.parquet`` and ``scores_default.parquet``.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from .spec import CountrySpec
from .stops import station_lines

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from transitlos.access import core

RES = 11
MATCH_M = 150.0


def log(msg: object, t0: list[float] = [time.time()]) -> None:
    """Print ``msg`` with the seconds since the module was first used."""
    print(f"[{time.time() - t0[0]:7.1f}s] {msg}", flush=True)


def interregional_flags(stations: pd.DataFrame, stops: pd.DataFrame, metric_crs: int = 3035) -> np.ndarray:
    """True for the stations (``lat``, ``lon``) within ``MATCH_M`` of a stop group (``lat``, ``lon``, ``route_levels``) with an interregional line."""
    from pyproj import Transformer
    from scipy.spatial import cKDTree

    inter = stops[stops["route_levels"].astype(str).str.contains("interregional")]
    if inter.empty or stations.empty:
        return np.zeros(len(stations), bool)
    tf = Transformer.from_crs(4326, metric_crs, always_xy=True)
    sx, sy = tf.transform(stations["lon"].to_numpy(), stations["lat"].to_numpy())
    ix, iy = tf.transform(inter["lon"].to_numpy(), inter["lat"].to_numpy())
    d, _ = cKDTree(np.c_[ix, iy]).query(np.c_[sx, sy])
    return d <= MATCH_M


def national(spec: CountrySpec) -> int:
    """The stations and profiles of all the feeds inside the country, and the interregional flags from the units' scored stop groups. Returns the station count."""
    from ..access import station_table
    from ..scoring import params as sc
    from ..transit import repeated_trips

    cfg = spec.config()
    dirs = sorted(p for p in spec.feeds.iterdir() if p.is_dir() and not p.name.startswith("_"))
    st, prof, cut, groups, repeated = station_table.build_by_unit(dirs, spec.polygons().geometry, cfg, spec.season, sc.DEFAULT, metric_crs=spec.metric_crs, routes_dir=spec.data / "editor_routes", log=log,
                                                    may_compete=spec.may_compete)
    spec.scoring.mkdir(parents=True, exist_ok=True)
    groups.to_parquet(spec.scoring / "feed_groups.parquet")
    repeated_trips.save(spec.scoring, repeated)
    used = groups.dropna(subset=["group"])
    (spec.scoring / "feed_days.json").write_text(json.dumps(dict(zip(used["feed"], used["day"].dt.strftime("%Y-%m-%d"))), indent=1, sort_keys=True))
    stops = pd.concat([_stops(f) for f in sorted((Path(spec.root) / spec.units_folder).glob("*/results/stops.parquet"))], ignore_index=True)
    st["interregional"] = interregional_flags(st, stops, spec.metric_crs)
    station_table.save(spec.scoring, st, prof, cut)
    station_lines(spec)
    log(f"national: {len(st)} stations, {int(st.interregional.sum())} interregional")
    return len(st)


def _stops(path: Path) -> pd.DataFrame:
    g = gpd.read_parquet(path)
    return pd.DataFrame({"lat": g.geometry.y, "lon": g.geometry.x, "route_levels": g["route_levels"]})


def load_national(spec: CountrySpec) -> tuple[pd.DataFrame, core.Profiles, np.ndarray]:
    """``(stations DataFrame, core.Profiles, reach per station)`` from the files of :func:`national`."""
    from ..access import station_table

    st, prof = station_table.load(spec.scoring)
    return st, prof, spec.station_reach(st["interregional"].to_numpy())


def streets(spec: CountrySpec, folder: Path, osm_dir: Path) -> None:
    """The street network of a unit's zone in ``<folder>/streets`` (removed when a unit is compacted), from the OpenStreetMap extract of ``osm_dir`` named in its ``pbf.txt``."""
    from ..access.street_network import AreaOfInterest, prepare_street_network

    folder = Path(folder)
    if (folder / "streets" / "meta.txt").is_file():
        return
    pbf = Path(osm_dir) / (folder / "pbf.txt").read_text().strip()
    prepare_street_network(AreaOfInterest(gpd.read_file(folder / "aoi.gpkg")), cache_dir=str(folder / "streets"), pbf_path=str(pbf), connected=False, cluster_distance=spec.street_simplify_m)
    log(f"{folder.name}: streets")


def part(spec: CountrySpec, folder: Path, osm_dir: Path) -> dict:
    """The candidate lists (before the cap, global station ids) of one unit's zone, written to ``<folder>/scoring/part.parquet``."""
    from ..access import chunk_run
    from ..access.land_cells import LandCells, water_of
    from ..scoring import params as sc
    from geohierarchy.h3_vector import cell_ids

    from . import empty_cells

    (Path(folder) / "scoring").mkdir(exist_ok=True)
    streets(spec, folder, osm_dir)
    st, prof, reach = load_national(spec)
    cells = pd.read_parquet(spec.downloads(Path(folder).name) / f"h3_res{RES}.parquet", columns=["h3_cell"])["h3_cell"].unique()
    bounds = gpd.read_file(Path(folder) / "aoi.gpkg").to_crs(4326).total_bounds
    near = (st["lon"].between(bounds[0] - .02, bounds[2] + .02) & st["lat"].between(bounds[1] - .02, bounds[3] + .02)).to_numpy()      # 800 m and more
    limit = LandCells.of_area(bounds, water_of(spec.water_files, bounds), cell_ids(cells), (st["lat"].to_numpy()[near], st["lon"].to_numpy()[near]), (), RES, spec.buildings_cache)
    empty_cells.write_shown(spec, Path(folder).name, limit)
    p = chunk_run.run_part(folder, st, prof, spec.config(), sc.DEFAULT, RES, reach, limit=limit)
    log(f"{Path(folder).name}: part with {len(p.cells)} cells")
    return {"cells": int(len(p.cells)), **{k: v for k, v in p.stats.items() if isinstance(v, (int, float))}}


def merge(spec: CountrySpec, folder: Path, folders: list) -> dict:
    """The final cells of one unit: the union of its own candidate lists and those of every neighbour whose zone meets it, one cap, own cells only."""
    from ..access import chunk_run
    from ..scoring import params as sc

    _, prof, _ = load_national(spec)
    info = chunk_run.run_merge(folder, folders, prof, spec.config(), sc.DEFAULT, RES)
    log(f"{Path(folder).name}: {info['cells']} cells merged with {len(info['neighbours']) - 1} neighbour parts")
    return {"cells": info["cells"], "neighbours": info["neighbours"]}
