"""The transit network of a country and what it is worth: vehicle km, route km, stations and costs of every municipality, unit and first level unit.

    network_costs.compute(spec, ["spain.osm.pbf", "canary_islands.osm.pbf"])      # data/network_costs/*.parquet and alignment.json
    network_costs.add_to_map(spec, out)                                           # the ranking table and the top bar of the map

Where the tracks run (underground, on bridges, at grade) is found on OpenStreetMap, weighted by the services (``transit.track_alignment``), in groups of municipalities: a city of more than :data:`CITY_PEOPLE`
is a group of its own, the other municipalities of a unit are one group together. Every municipality is costed with the shares of its group, so the costs of a unit are the sum of its municipalities.
A line or track that several feeds use is built once, and a trip that repeats a service of another feed is left out (``transit.repeated_trips``).
"""
from __future__ import annotations

from typing import Any, Iterable

import gzip
import json
import logging
import multiprocessing
import pickle
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from typing import Dict, Sequence

import geopandas as gpd
import numpy as np
import pandas as pd
import pyproj
import shapely

from .spec import CountrySpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union

log = logging.getLogger(__name__)
CITY_PEOPLE = 50_000
OFFER = ("vehicle_km", "vehicle_hours", "vehicles")
SERVICE = ("vehicle_km", "vehicle_hours", "route_km", "stops", "vehicles")
MONEY = ("construction", "vehicle_capital", "operating", "annual")


def folder(spec: CountrySpec) -> Path:
    """Folder of the network cost files."""
    return spec.data / "network_costs"


def municipalities(spec: CountrySpec) -> gpd.GeoDataFrame:
    """``GEOID, unit, population, group, geometry`` (metric CRS) of the municipalities, each from the tables of its own unit."""
    parts = []
    for code in spec.finished():
        t = gpd.read_parquet(spec.downloads(code) / "census_municipality.parquet", columns=["GEOID", "population", "geometry"])
        t["unit"] = spec.unit_of(t)
        parts.append(t[t["unit"] == code])
    m = pd.concat(parts, ignore_index=True)
    m = gpd.GeoDataFrame(m, geometry="geometry", crs=parts[0].crs).to_crs(spec.metric_crs)
    m["geometry"] = shapely.make_valid(m.geometry.to_numpy())
    m["group"] = np.where(m["population"] > CITY_PEOPLE, m["GEOID"], m["unit"])
    return m


def _feed(folder_: Path, day: str, areas_file: Path, crs: int, out: Path, without: frozenset) -> str:
    """The parts of one feed (``transit.service_modes.mode_parts``) and its offer per municipality, into a file; what went wrong, or ''."""
    from ..transit.service_modes import area_offer, mode_parts
    from ..transit.track_alignment import USUAL

    if out.is_file():
        return ""
    try:
        areas = gpd.read_parquet(areas_file).geometry.reset_index(drop=True)
        to_metric = pyproj.Transformer.from_crs(4326, crs, always_xy=True)
        got = {}
        for part in mode_parts(folder_, date.fromisoformat(day), to_metric, without):
            segments = np.zeros((0, 4), np.int32) if part["lines"] is None else _segments(part["lines"])
            got[part["mode"]] = {**area_offer(folder_, part, areas, to_metric), "segments": segments, "points": shapely.get_coordinates(part["points"]), "pairs": part["pairs"]() if part["mode"] in USUAL else None}
        tmp = out.with_suffix(".part")
        tmp.write_bytes(pickle.dumps(got))
        tmp.replace(out)
    except Exception as exc:  # noqa: BLE001 -- named in the log and raised by `compute`
        return repr(exc)[:200]
    return ""


def _segments(lines: Sequence) -> np.ndarray:
    """The different stretches ``x0, y0, x1, y1`` (whole metres, either direction) of lines, whatever number of lines runs on them."""
    xy, of = shapely.get_coordinates(shapely.simplify(np.asarray(lines), 2.0), return_index=True)
    xy = np.rint(xy).astype(np.int32)
    same = of[1:] == of[:-1]
    a, b = xy[:-1][same], xy[1:][same]
    turn = (a[:, 0] > b[:, 0]) | ((a[:, 0] == b[:, 0]) & (a[:, 1] > b[:, 1]))
    s = np.where(turn[:, None], np.hstack([b, a]), np.hstack([a, b]))
    return np.unique(s[(s[:, :2] != s[:, 2:]).any(axis=1)], axis=0)


def _built(job: tuple) -> tuple:
    """``(municipality, mode, route km, stations)`` from the stretches and stops in it."""
    from ..transit.service_modes import corridor, corridor_km, station_count

    i, mode, area, segments, points = job
    area, km = shapely.from_wkb(area), 0.0
    if len(segments):
        lines = shapely.get_parts(shapely.line_merge(shapely.multilinestrings(shapely.linestrings(segments.reshape(-1, 2, 2).astype(float)))))
        km = corridor_km(corridor(lines, mode), area, mode)
    return i, mode, km, station_count(shapely.points(points), area, mode)


def read_feeds(spec: CountrySpec, muni: gpd.GeoDataFrame, workers: int = 5) -> Dict[str, dict]:
    """``{mode: {"vehicle_km", "vehicle_hours", "vehicles" (per municipality, a day), "segments", "points", "pairs" (one item per feed)}}``; every feed on its own day, without repeated trips."""
    from ..transit.repeated_trips import load, mark

    work = folder(spec) / "feeds"
    work.mkdir(parents=True, exist_ok=True)
    areas_file = folder(spec) / "municipalities.parquet"
    muni.to_parquet(areas_file)
    days, wrong, repeated = spec.feed_days(), {}, load(spec.scoring)
    file = {k: work / f"{k}_{days[k]}{mark(repeated.get(k, ()))}.pkl" for k in days}
    size = lambda k: -(spec.feeds / k / "stop_times.txt").stat().st_size   # noqa: E731
    with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        jobs = {pool.submit(_feed, spec.feeds / k, days[k], areas_file, spec.metric_crs, file[k], repeated.get(k, frozenset())): k for k in sorted(days, key=size)}
        for j in as_completed(jobs):
            if j.result():
                wrong[jobs[j]] = j.result()
    if wrong:
        raise RuntimeError(f"the network would lack feeds: {wrong}")
    log.info(f"{len(days)} feeds read")
    parts: Dict[str, dict] = {}
    for k in sorted(days):
        for mode, v in pickle.loads(file[k].read_bytes()).items():
            t = parts.setdefault(mode, {**{c: np.zeros(len(muni)) for c in OFFER}, "segments": [], "points": [], "pairs": []})
            for c in OFFER:
                t[c] += v[c]
            t["segments"].append(v["segments"])
            t["points"].append(v["points"])
            if v["pairs"] is not None:
                t["pairs"].append(v["pairs"])
    return parts


def on_real_tracks(parts: Dict[str, dict], used: Dict[str, tuple], areas: np.ndarray) -> None:
    """Replaces the drawn lines and the vehicle km of the modes on rails by those of the tracks they run on: a feed without route shapes draws straight lines between its stops, next to the real line
    and to those of other trains. A pair of stops without a way along the tracks keeps its straight line. In place."""
    tree = shapely.STRtree(areas)
    for mode, (pairs, lines, use) in used.items():
        if not use.found.any():
            continue
        track, lost = use.tracks, np.flatnonzero(~use.found)
        at, area = tree.query(shapely.points(track["x"].to_numpy(), track["y"].to_numpy()), predicate="intersects")
        at, one = np.unique(at, return_index=True)      # a point on a border counts once
        km = np.bincount(area[one], weights=(track["length_m"] * track["services"]).to_numpy()[at] / 1000.0, minlength=len(areas))
        li, la = tree.query(lines[lost], predicate="intersects")
        km += np.bincount(la, weights=shapely.length(shapely.intersection(lines[lost][li], areas[la])) * pairs["services"].to_numpy()[lost][li] / 1000.0, minlength=len(areas))
        parts[mode]["vehicle_km"] = km
        for c in ("vehicle_hours", "vehicles"):      # those of municipalities that only a straight line crossed go to the ones with the track, by vehicle km
            v = np.where(km > 0, parts[mode][c], 0.0)
            parts[mode][c] = v + (parts[mode][c].sum() - v.sum()) * km / km.sum()
        parts[mode]["segments"] = [np.rint(track.select("x0", "y0", "x1", "y1").to_numpy()).astype(np.int32), np.rint(pairs.select("x0", "y0", "x1", "y1").to_numpy()[lost]).astype(np.int32)]


def service(muni: gpd.GeoDataFrame, parts: Dict[str, dict], workers: int = 5) -> pd.DataFrame:
    """``GEOID, mode, vehicle_km, vehicle_hours, route_km, stops, vehicles`` of a day per municipality; a line or station of several feeds counts once."""
    areas, ctx = muni.geometry.to_numpy(), multiprocessing.get_context("spawn")
    tree, wkb = shapely.STRtree(areas), shapely.to_wkb(areas)
    tasks = []
    for mode, t in parts.items():
        seg, pts = np.unique(np.vstack(t["segments"]), axis=0), np.unique(np.vstack(t["points"]), axis=0)
        si, sa = tree.query(shapely.linestrings(seg.reshape(-1, 2, 2).astype(float)), predicate="intersects")
        pi, pa = tree.query(shapely.points(pts), predicate="intersects")
        o, q = np.argsort(sa, kind="stable"), np.argsort(pa, kind="stable")
        si, sa, pi, pa = si[o], sa[o], pi[q], pa[q]
        for i in np.union1d(sa, pa):
            tasks.append((int(i), mode, wkb[i], seg[si[np.searchsorted(sa, i):np.searchsorted(sa, i, "right")]], pts[pi[np.searchsorted(pa, i):np.searchsorted(pa, i, "right")]]))
        t["route_km"], t["stops"] = np.zeros(len(muni)), np.zeros(len(muni))
    tasks.sort(key=lambda t: -len(t[3]))
    with ProcessPoolExecutor(2 * workers, mp_context=ctx) as pool:
        for i, mode, km, stops in pool.map(_built, tasks, chunksize=4):
            parts[mode]["route_km"][i], parts[mode]["stops"][i] = km, stops
    rows = pd.concat([pd.DataFrame({"GEOID": muni["GEOID"], "mode": mode, **{c: t[c] for c in SERVICE}}) for mode, t in parts.items()], ignore_index=True)
    return rows[(rows["vehicle_km"] > 0) | (rows["route_km"] > 0)].reset_index(drop=True)


def costs(rows: pd.DataFrame, muni: pd.DataFrame, align: Dict[str, dict], country: str) -> pd.DataFrame:
    """``GEOID, mode`` and :data:`MONEY` (million USD 2023 at PPP; the last two per year) of the network of every municipality.

    Args:
        rows: Service of a day (:func:`service`).
        muni: ``GEOID, group``.
        align: ``{group: {mode: ...}}`` (``transit.track_alignment.alignment_by_area``); a mode a group lacks has its usual mix.
        country: Country of the prices.
    """
    from ..costs.area_costs import YEAR_FACTOR
    from ..costs.network import ModeService, network_costs

    k, group, out = YEAR_FACTOR["weekday"], dict(zip(muni["GEOID"], muni["group"])), []
    for gid, g in rows.groupby("GEOID", sort=True):
        own = align.get(str(group[gid]), {})
        services = {r.mode: ModeService(vehicle_km=r.vehicle_km * k, vehicle_hours=r.vehicle_hours * k, route_km=r.route_km, stops=r.stops, vehicles=r.vehicles, alignment=own.get(r.mode, {}).get("line"),
                                        station_alignment=own.get(r.mode, {}).get("stations")) for r in g.itertuples()}
        out += [{"GEOID": gid, "mode": m, **{c: v[c]["price"] for c in MONEY}} for m, v in network_costs(services, country).items() if m != "all"]
    return pd.DataFrame(out)


def compute(spec: CountrySpec, pbf: Sequence, workers: int = 5) -> pd.DataFrame:
    """Service, alignment and costs of the country's network, into ``data/network_costs``.

    Args:
        spec: The country.
        pbf: Its OpenStreetMap extracts.
        workers: Feeds at a time.
    """
    from pygeofeatures.transport.railways.worldwide.osm import load_railways

    from ..map.ranking_tab import iso_code
    from ..transit.track_alignment import alignment_by_area, tracks_used

    out = folder(spec)
    out.mkdir(parents=True, exist_ok=True)
    muni = municipalities(spec)
    parts = read_feeds(spec, muni, workers)
    tracks = {m: {"pairs": t["pairs"]} for m, t in parts.items() if t["pairs"]}
    railways, to_metric = load_railways([str(p) for p in pbf], service_tracks=True), pyproj.Transformer.from_crs(4326, spec.metric_crs, always_xy=True)
    groups = muni.dissolve("group")
    used = tracks_used(tracks, railways, groups.geometry.to_numpy(), to_metric)
    align = dict(zip(groups.index.astype(str), alignment_by_area(tracks, railways, groups.geometry.to_numpy(), to_metric, used)))
    (out / "alignment.json").write_text(json.dumps(align, indent=1), encoding="utf-8")
    log.info("services put on the tracks")
    on_real_tracks(parts, used, muni.geometry.to_numpy())
    rows = service(muni, parts, workers)
    log.info(f"service of {rows['GEOID'].nunique()} municipalities")
    money = costs(rows, muni, align, iso_code(spec.country))
    table = muni[["GEOID", "unit", "group", "population"]].merge(rows.merge(money, on=["GEOID", "mode"], how="left"), on="GEOID")
    table.to_parquet(out / "network.parquet")
    return table


def _by_area(table: pd.DataFrame) -> Dict[str, dict]:
    """``{municipality: {"vkm" (of a day), "cap" (network with its vehicles), "veh" (vehicles)}}``, the costs in million USD at PPP."""
    t = table.groupby("GEOID")[["vehicle_km", "construction", "vehicle_capital"]].sum()
    return {g: {"vkm": float(k), "cap": float(c), "veh": float(v)} for g, k, c, v in t.itertuples()}


def _write_json(path: Path, value: Any, packed: bool = False) -> None:
    text = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(gzip.compress(text, 6, mtime=0) if packed else text)
    tmp.replace(path)


def add_to_map(spec: CountrySpec, out: Union[str, Path]) -> int:
    """Offer and value of the network of every area of the map ``out``: its ranking (``vkm``, ``cap``, ``veh``, the residents by class and score that the investment needs, and the column
    ``network_value_musd``), the index of its areas and the top bar. Every area is the sum of its municipalities. Can be repeated.

    Returns:
        Number of municipalities with a network.
    """
    from ..map.ranking_tab import _attach_class_histograms, _state_cells, write_ranking_top

    folder_ = Path(out) / "stats_chunks"
    table = pd.read_parquet(folder(spec) / "network.parquet")
    own = _by_area(table)
    unit_of = dict(zip(table["GEOID"], table["unit"]))
    units: Dict[str, dict] = {}
    for g, v in own.items():
        t = units.setdefault(str(unit_of[g]), dict.fromkeys(v, 0.0))
        for c in v:
            t[c] += v[c]

    def total(parts: Iterable[dict]) -> dict:
        parts = [p for p in parts if p]
        return {c: sum(p[c] for p in parts) for c in ("vkm", "cap", "veh")} if parts else {}

    def put(row: dict, v: dict) -> None:
        for c in ("vkm", "cap", "veh", "W", "S"):
            row.pop(c, None)
        if v:
            row.update(vkm=round(v["vkm"]), cap=round(v["cap"], 3), veh=round(v["veh"], 3))

    index = json.loads((folder_ / "index.json").read_text(encoding="utf-8"))
    ranking = json.loads((folder_ / "ranking.json").read_text(encoding="utf-8"))
    levels, places = ranking["levels"], {}
    for st in index["states"]:
        for e in st["counties"]:
            put(e, units.get(e["id"], {}))
        for e in st["places"]:
            put(e, own.get(e["id"], {}))
        put(st, total(units.get(e["id"]) for e in st["counties"]))
        d = _state_cells(str(folder_), st)
        los = np.nan_to_num(np.asarray(d["level_of_service"], dtype=float))
        for level, entries in (("state", [st]), ("county", st["counties"]), ("place", st["places"])):
            rows = [r for r in levels[level] if r["state"] == st["key"]]
            for r in rows:
                e = entries[r["i"]]
                put(r, e if e.get("cap") else {})
            at = np.zeros(len(los), dtype=int) if level == "state" else np.asarray(d[level], dtype=int)
            _attach_class_histograms(rows, d, at, len(entries), los)
            if level == "place":
                places.update({r["id"]: r for r in rows})
    for level in ("metro", "core"):
        for r in levels.get(level, []):
            parts = [places[m] for m in r["munis"] if places.get(m, {}).get("cap")]
            put(r, total(parts))
            for c in ("W", "S"):
                got = [p[c] for p in parts if c in p]
                if got:
                    r[c] = np.sum(got, axis=0).tolist()
    _write_json(folder_ / "index.json", index)
    _write_json(folder_ / "ranking.json", ranking)
    write_ranking_top(str(folder_), levels, ranking.get("money"))
    _value_column(folder_ / "ranking_cols", levels)
    editor_rates(spec, out)
    return len(own)


def editor_rates(spec: CountrySpec, out: Union[str, Path]) -> bool:
    """What the map editor needs to cost an edit (``web/frontend/score_costs.js``), next to the stops of the map ``out``: ``costs_rates.json`` (``costs.network.client_rates`` of the country, the works of
    every unit with its own mix of tunnels, bridges and tracks at grade, the metro and rail lines, the municipalities) and ``stop_place.bin.gz`` (the municipality of every stop, uint16).

    Returns:
        False for a map without an editor.
    """
    from ..costs.area_costs import YEAR_FACTOR
    from ..costs.network import client_rates
    from ..costs.params import GTFS_ROUTE_MODE
    from ..map.ranking_tab import iso_code
    from ..transit.profiles import END, START

    web = Path(out) / spec.web
    if not (web / "stop_lonlat.bin.gz").is_file():
        return False
    muni, table = gpd.read_parquet(folder(spec) / "municipalities.parquet"), pd.read_parquet(folder(spec) / "network.parquet")
    align, iso = json.loads((folder(spec) / "alignment.json").read_text(encoding="utf-8")), iso_code(spec.country)
    rates, works = client_rates(iso), ("build_km", "build_stop", "build_annuity", "maint_km")
    units = {}
    for unit, g in table[table["route_km"] > 0].groupby("unit"):      # the mix of a unit: its groups by their km of route
        mix: Dict[str, dict] = {}
        for (mode, group), km in g.groupby(["mode", "group"])["route_km"].sum().items():
            for part, shares in (align.get(str(group), {}).get(mode) or {}).items():
                if isinstance(shares, dict):
                    t = mix.setdefault(mode, {}).setdefault(part, {})
                    for a, v in shares.items():
                        t[a] = t.get(a, 0.0) + km * v
        mix = {m: {p: {a: v / sum(s.values()) for a, v in s.items()} for p, s in x.items() if sum(s.values()) > 0} for m, x in mix.items()}
        own = client_rates(iso, alignments=mix)["modes"]
        units[str(unit)] = {m: {c: round(own[m][c], 6) for c in works} for m, x in mix.items() if x}
    ll = np.frombuffer(gzip.decompress((web / "stop_lonlat.bin.gz").read_bytes()), np.float32).reshape(-1, 2).astype(float)
    stops = gpd.GeoSeries(gpd.points_from_xy(ll[:, 0], ll[:, 1]), crs=4326).to_crs(muni.crs)
    i, at = shapely.STRtree(muni.geometry.to_numpy()).query_nearest(stops.to_numpy(), all_matches=False)
    place = np.zeros(len(ll), np.uint16)
    place[i] = at
    modes = {}
    for feed in spec.feed_days():
        r = pd.read_csv(spec.feeds / feed / "routes.txt", dtype=str, usecols=["route_id", "route_type"], skipinitialspace=True)
        kind = pd.to_numeric(r["route_type"], errors="coerce").map(GTFS_ROUTE_MODE)
        modes.update({f"{feed}:{k}": m for k, m in zip(r["route_id"].str.strip(), kind) if m in ("metro", "rail")})
    listed = sorted(set(muni["unit"].astype(str)))
    rates.update({"day_hours": 16.0, "year_factor": YEAR_FACTOR["weekday"], "window_hours": (END.hour * 60 + END.minute - START.hour * 60 - START.minute) / 60.0, "units": [units.get(u, {}) for u in listed],
                  "unit_of": muni["unit"].astype(str).map({u: k for k, u in enumerate(listed)}).tolist(), "places": muni["GEOID"].astype(str).tolist(), "route_modes": modes})
    _write_json(web / "costs_rates.json", rates)
    (web / "stop_place.bin.gz").write_bytes(gzip.compress(place.tobytes(), 6, mtime=0))
    return True


def _value_column(cols: Path, levels: dict) -> None:
    """The column ``network_value_musd`` of the ranking (million USD at PPP; the page turns it into the chosen money)."""
    name, listing = "network_value_musd", json.loads((cols / "columns.json").read_text(encoding="utf-8"))
    if name not in listing["columns"]:
        listing["columns"].append(name)
        listing["relative"].append(False)
        listing["pct"].append(0)
    i = listing["columns"].index(name)
    for level, rows in levels.items():
        have = listing["levels"].setdefault(level, [])
        if sum(bool(r.get("cap")) for r in rows) >= 2:
            (cols / level).mkdir(exist_ok=True)
            _write_json(cols / level / f"{i}.json.gz", [r.get("cap") for r in rows], packed=True)
            if i not in have:
                have.append(i)
        elif i in have:
            have.remove(i)
    _write_json(cols / "columns.json", listing)
