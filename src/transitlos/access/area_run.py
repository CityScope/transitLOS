"""Scoring of one study area: station profiles, street-network search, cell and station tables, default scores.

    from transitlos.access.area_run import run
    run(area_folder)                                  # area_folder holds gtfs/, streets/ and aoi.gpkg

Defaults: H3 resolution 11, up to 20 service options (profiles) per stop, up to 15 stops per cell. ``run`` takes the
configuration (``cfg``), the score parameters and a ``reach`` function (search reach per station, metres).
Reads (never writes) `gtfs/` and `streets/`; writes `<folder>/scoring/`:
    stop_profiles.parquet  one row per station: lat, lon, profiles cropped, mode_j / h_j / v_j / cut_j per slot
    route_departures_*.parquet, routes_*.parquet, route_shapes_*.parquet  departures per station and route, the routes
                           and their shapes (the map editor exports them with transitlos.web.export.export_routes)
    stops_by_id.parquet    the real stops of every station (the map draws these)
    cell_stops.parquet     h3 (res 11), stop_k / dist_k (m) per slot, flags
    scores_default.parquet h3, default score, winning slot and profile
    params.json, run.json  scoring, configuration, timings and counts
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from transitlos.access.land_cells import LandCells
    from typing import Callable, Optional
    from transitlos.scoring.params import ScoreParams
    from transitlos.access import core

RES = 11
P_PROFILES, K_STOPS = 20, 15


def log(msg: object, t0: list[float] = [time.time()]) -> None:
    """Print ``msg`` with the seconds since the module was first used."""
    print(f"[{time.time() - t0[0]:7.1f}s] {msg}", flush=True)


def config() -> core.Config:
    """The configuration of the city maps: res-11 cells, 20 profiles per station, 15 stations per cell."""
    import h3

    from transitlos.access import core

    return core.Config(P=P_PROFILES, K=K_STOPS, cell_radius_m=float(h3.average_hexagon_edge_length(RES, unit="m")))


def profiles(folder: Path, out: Path, cfg: core.Config, params: ScoreParams) -> tuple[pd.DataFrame, core.Profiles, np.ndarray]:
    """Stations and their profiles from the city's feeds inside its AOI (candidates cached: they are the slow part)."""
    import geopandas as gpd

    from transitlos.transit import profiles as pr
    from transitlos.transit import direction_subset as ds
    from transitlos.transit import repeated_trips

    tag = f"{ds.SPEED_METHOD}{ds.SPEED_WINDOW_MIN:g}{ds.SPEED_WINDOW_DIRECTION}"
    cache = out / f"candidates_{tag}.parquet"
    raw = out / f"stops_raw_{tag}.parquet"
    rfiles = [out / f"route_departures_{tag}.parquet", out / f"routes_{tag}.parquet", out / f"route_shapes_{tag}.parquet"]
    dirs = sorted(p for p in (folder / "gtfs").iterdir() if p.is_dir() and not p.name.startswith("_"))
    # unzipped files keep the dates of the archive: the folders' own dates (set when a feed is unpacked) count too
    newest = max([d.stat().st_mtime for d in dirs] + [f.stat().st_mtime for d in dirs for f in d.iterdir() if f.is_file()], default=0.0)
    fresh = cache.is_file() and cache.stat().st_mtime >= newest and json.loads((out / "run.json").read_text()).get("feeds") == [d.name for d in dirs] \
        if (out / "run.json").is_file() else False
    fresh = fresh and all(p.is_file() and p.stat().st_mtime >= newest for p in [*rfiles, out / repeated_trips.FILE])
    if fresh:   # the cache is kept only while the city's feeds are the same folders and none changed since
        cand = pd.read_parquet(cache)
        log(f"candidates: {len(cand)} rows (cache)")
    else:
        aoi = gpd.read_file(folder / "aoi.gpkg")[["geometry"]].to_crs(4326)
        sink: list = []
        rsink: list = []
        tsink: list = []
        cand = pr.state_candidates(dirs, aoi, log=log, stops_sink=sink, routes_sink=rsink, trips_sink=tsink)
        repeated_trips.save(out, repeated_trips.combine(tsink))
        cand.to_parquet(cache)
        save_routes(rsink, rfiles)
        if sink:
            pd.concat(sink, ignore_index=True).drop_duplicates(["stop_id", "station_lat", "station_lon"]).to_parquet(raw)
        log(f"candidates: {len(cand)} rows from {len(dirs)} feeds")
    stations, prof, cut = pr.select(cand, cfg, params)
    if raw.is_file():   # the real stops of each kept station
        key = {(a, b): i for i, (a, b) in enumerate(zip(stations.lat.round(6), stations.lon.round(6)))}
        r = pd.read_parquet(raw)
        r["station"] = [key.get((a, b), -1) for a, b in zip(r.station_lat.round(6), r.station_lon.round(6))]
        r = r[r.station >= 0].drop(columns=["station_lat", "station_lon"]).reset_index(drop=True)
        r["stop_name"] = r["stop_name"].astype(str)
        r.to_parquet(out / "stops_by_id.parquet")
    return stations, prof, cut


def save_routes(parts: list, files: list) -> None:
    """The editor's route data of every feed group (profiles.state_candidates routes_sink) as three parquet files (library: `transitlos.transit.profiles.save_routes`)."""
    from transitlos.transit.profiles import save_routes as pr_save

    pr_save(parts, files, log)


def route_parts(folder: Path) -> list:
    """The saved route data of an area as one `export_routes` part (empty when run() has not written them)."""
    import geopandas as gpd
    from transitlos.transit import direction_subset as ds

    out = folder / "scoring"
    tag = f"{ds.SPEED_METHOD}{ds.SPEED_WINDOW_MIN:g}{ds.SPEED_WINDOW_DIRECTION}"
    files = [out / f"route_departures_{tag}.parquet", out / f"routes_{tag}.parquet", out / f"route_shapes_{tag}.parquet"]
    if not all(p.is_file() for p in files):
        return []
    return [(pd.read_parquet(files[0]), pd.read_parquet(files[1]), gpd.read_parquet(files[2]))]


def land(folder: Path, stations: pd.DataFrame, water: object, cache_dir: Optional[Path] = None) -> LandCells:
    """The hexagons of an area that get a level of service (:class:`transitlos.access.land_cells.LandCells`), from its box, its ``stations``, its table of residents and its ``water``
    files; ``cache_dir``: the cache with the building footprints (None: the shared one)."""
    import geopandas as gpd

    from transitlos.access.land_cells import LandCells, water_of

    folder, people = Path(folder), None
    f = folder / "results" / "downloads" / f"h3_res{RES}.parquet"
    if f.is_file():
        people = np.array([int(c, 16) for c in pd.read_parquet(f, columns=["h3_cell"])["h3_cell"].unique()], np.uint64)
    bounds = gpd.read_file(folder / "aoi.gpkg").to_crs(4326).total_bounds
    return LandCells.of_area(bounds, water_of(water, bounds), people, (stations.lat.to_numpy(), stations.lon.to_numpy()), (), RES, cache_dir)


def run(folder: Path, cfg: Optional[core.Config] = None, params: Optional[ScoreParams] = None, reach: Optional[Callable] = None, limit: Optional[Callable] = None) -> dict:
    """One area end to end (see the module docstring).

    Args:
        folder: Area folder (gtfs/, streets/, aoi.gpkg).
        cfg: ``core.Config`` (default ``config()``).
        params: Score parameters (default ``scoring.params.DEFAULT``).
        reach: Optional ``f(stations) -> float32 array`` of the search reach per station in metres (``None`` = the configuration's reach for all).
        limit: ``f(stations)``: the hexagons that count and their longest straight line to a street (:func:`land`); None: only those a street touches.

    Returns:
        The run summary (also written to ``<city>/scoring/run.json``).
    """
    from UrbanAccessAnalyzer.csr_network import CsrNetwork as Net

    from transitlos.access import core
    from transitlos.access.land_cells import BUILT_M
    from transitlos.scoring import params as sc

    folder = Path(folder)
    city = folder.name
    out = folder / "scoring"
    out.mkdir(parents=True, exist_ok=True)
    cfg, params = cfg or config(), params or sc.DEFAULT
    res: dict = {"city": city, "resolution": RES, "config": cfg.__dict__,
                 "feeds": sorted(p.name for p in (folder / "gtfs").iterdir() if p.is_dir() and not p.name.startswith("_"))}

    stations, prof, cut = profiles(folder, out, cfg, params)
    res["stations"] = int(len(stations))
    log(f"stations {len(stations)} (profiles per station {stations.n_profiles.value_counts().sort_index().to_dict()})")

    limit = None if limit is None else limit(stations)
    if limit is not None:
        pd.DataFrame({"cell": limit.shown}).to_parquet(out / "shown_cells.parquet")
    t = time.time()
    net = Net.load(folder / "streets")
    log(f"network: {net.n} nodes, {len(net.eu)} edges ({time.time() - t:.0f}s)")
    sn, so, ss, ok = net.snap(stations.lat.to_numpy(), stations.lon.to_numpy())
    res["stations_snapped"] = int(ok.sum())
    log(f"snapped {int(ok.sum())}/{len(stations)} stations")

    t = time.time()
    ls, ld, ln, lc, stats = core.multilabel_search(net.indptr, net.adj, net.w, sn, so, ss, prof, cfg, reach=None if reach is None else reach(stations))
    res["t_search_s"] = round(time.time() - t, 1)
    res["search_stats"] = {"labels": int(stats[0]), "dropped_by_dominance": int(stats[1]), "node_cap_hits": int(stats[2])}
    log(f"search: {stats[0]} labels, {stats[1]} dominated, {stats[2]} cap hits ({res['t_search_s']}s)")

    t = time.time()
    reached = ln > 0
    cells, rec_off, ru, rv, ra, rb, rl = net.edge_cell_records(RES, edge_mask=reached[net.eu] | reached[net.ev],
                                                                **({} if limit is None else {"line_mask": net.edges_joined_to(reached), "max_line_m": BUILT_M, "limit": limit}))
    log(f"res-{RES} cells touched by reached streets: {len(cells)} ({time.time() - t:.0f}s)")

    t = time.time()
    cs, cd, cf, cr = core.process_cells(rec_off, ru, rv, ra, rb, rl, (ls, ld, ln, lc), prof, cfg, params)
    served = (cs >= 0).any(1)
    res.update(cells=int(len(cells)), cells_with_stops=int(served.sum()), cells_capped=int((cf & 1).sum()), t_cells_s=round(time.time() - t, 1),
               stations_with_cropped_profiles=int((stations.dropped > 0).sum()), profiles_cropped_total=int(stations.dropped.sum()))
    log(f"cells with stops {served.sum()}, capped {res['cells_capped']} ({res['t_cells_s']}s)")

    los, slot, pidx = core.recompute_cells(cs, cd, prof, params)

    st = pd.DataFrame({"lat": stations.lat, "lon": stations.lon, "cropped": stations.dropped.to_numpy().astype(np.uint8)})
    for j in range(prof.P):
        st[f"mode_{j}"] = prof.mode[:, j]; st[f"h_{j}"] = prof.h[:, j]; st[f"v_{j}"] = prof.v[:, j]; st[f"cut_{j}"] = cut[:, j]
    st.to_parquet(out / "stop_profiles.parquet")
    ids = np.array([f"{int(c):x}" for c in cells])
    cdf = pd.DataFrame({"h3": ids})
    for k in range(cfg.K):
        cdf[f"stop_{k}"] = cs[:, k]; cdf[f"dist_{k}"] = cd[:, k]
    cdf["flag"] = cf; cdf["cropped"] = cr
    cdf.to_parquet(out / "cell_stops.parquet")
    pd.DataFrame({"h3": ids, "los": los, "slot": slot, "profile": pidx}).to_parquet(out / "scores_default.parquet")
    (out / "params.json").write_text(json.dumps({"score": json.loads(params.to_json()), "config": cfg.__dict__, "resolution": RES}, indent=1))
    (out / "run.json").write_text(json.dumps(res, indent=1, default=float))
    log(f"{city}: done")
    return res

