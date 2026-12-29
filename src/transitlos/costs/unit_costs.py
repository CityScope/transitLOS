"""The costs of the transit network of every county and place (province and municipality in Spain) of a state folder: ``<state>/service_modes.parquet`` and ``<state>/unit_costs.parquet``.

Same inputs as ``vehicle_km`` (every feed of the state on the day its stops were scored; trips x frequency runs x shape length clipped to the unit) but split by mode:
vehicle km, vehicle hours, route km and stops of a day per unit and mode (``transitlos.transit.service_modes.service_by_mode``). The costs follow ``transitlos.costs.network``: a day
becomes a year with ``network_costs.YEAR_FACTOR``; money in million USD 2023 at purchasing power parity (the page converts it to real money, price adjusted or mean incomes).

    python -m transitlos.costs.unit_costs <state folder> <ISO country> [YYYY-MM-DD]
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from typing import Optional

import geopandas as gpd
import pandas as pd
import pyproj
import shapely

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Callable

SERVICE_FILE = "service_modes.parquet"
COSTS_FILE = "unit_costs.parquet"
#: level -> the boundary files it may come from (the US names first, then Spain's province and municipality)
LEVELS = (("county", ("county.geoparquet", "province.geoparquet")), ("place", ("place.geoparquet", "municipality.geoparquet")))
KEYS = ("vehicle_km", "vehicle_hours", "route_km", "stops")


def compute_unit_service(state_dir: Path, analysis_date: date, log: Callable = print, feed_dirs: Optional[list] = None) -> pd.DataFrame:
    """Vehicle km, hours, route km and stops of a day per unit and mode, summed over the state's feeds.

    Args:
        state_dir: State (or community) folder with ``county.geoparquet``, ``place.geoparquet`` and ``gtfs/``.
        analysis_date: The day a feed is read on unless ``stops.geoparquet`` records its own representative date.
        log: Where warnings go.
        feed_dirs: The unzipped feeds to read; None = the state's own ``gtfs/`` folder.

    Returns:
        Rows ``level, GEOID, mode, vehicle_km, vehicle_hours, route_km, stops``.
    """
    from pyGTFSHandler.utils.feed_dedupe import drop_duplicate_feeds
    from transitlos.transit.service_modes import service_by_mode
    from transitlos.transit.vehicle_km import metric_crs_for

    state_dir = Path(state_dir)
    parts = []
    for level, files in LEVELS:
        p = next((state_dir / f for f in files if (state_dir / f).is_file()), None)
        if p is not None:
            g = gpd.read_parquet(p)[["GEOID", "geometry"]].to_crs(4326)
            g["level"] = level
            parts.append(g)
    if not parts:
        raise ValueError(f"{state_dir}: no county / place boundaries")
    areas = pd.concat(parts, ignore_index=True)
    centre = shapely.union_all(areas.geometry.values).centroid
    to_metric = pyproj.Transformer.from_crs(4326, metric_crs_for(centre.x, centre.y), always_xy=True)
    metric = gpd.GeoSeries([shapely.ops.transform(to_metric.transform, g) for g in areas.geometry])
    fallback = {}
    stops = state_dir / "stops.geoparquet"
    if stops.is_file():
        s = pd.read_parquet(stops)
        if {"source_feed", "representative_date"} <= set(s.columns):
            for feed, d in s[["source_feed", "representative_date"]].dropna().drop_duplicates().itertuples(index=False):
                fallback[Path(str(feed)).name] = date.fromisoformat(str(d)[:10])
    acc = {}
    feeds = drop_duplicate_feeds(sorted(Path(p) for p in feed_dirs) if feed_dirs is not None else sorted(p for p in (state_dir / "gtfs").iterdir() if p.is_dir() and (p / "stops.txt").is_file()))
    for d in feeds:
        try:
            for mode, vals in service_by_mode(d, fallback.get(d.name, analysis_date), metric, to_metric).items():
                a = acc.setdefault(mode, {k: 0.0 for k in KEYS})
                for k in KEYS:
                    a[k] = a[k] + vals[k]
        except Exception as exc:  # noqa: BLE001 -- one malformed feed must not discard the others
            log(f"{state_dir.name}/{d.name}: service by mode skipped ({type(exc).__name__}: {str(exc)[:80]})")
    rows = []
    for mode, a in acc.items():
        t = pd.DataFrame({"level": areas["level"], "GEOID": areas["GEOID"], "mode": mode, **{k: a[k] for k in KEYS}})
        rows.append(t[(t.vehicle_km > 0) | (t.route_km > 0)])
    out = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["level", "GEOID", "mode", *KEYS])
    out.to_parquet(state_dir / SERVICE_FILE)
    return out


def unit_costs(service: pd.DataFrame, country: str, day_type: str = "weekday") -> pd.DataFrame:
    """The costs of each unit's network from its service by mode (million USD 2023 PPP): ``operating``, ``construction``, ``annual``, ``vehicle_capital``, ``service_operating``.

    Args:
        service: ``compute_unit_service`` rows.
        country: ISO country code of the study.
        day_type: How many days of the year a day of service stands for (``network_costs.YEAR_FACTOR``).
    """
    from transitlos.costs.network import ModeService, network_costs

    from .area_costs import DEFAULT_YEAR_FACTOR, YEAR_FACTOR

    k = YEAR_FACTOR.get(day_type, DEFAULT_YEAR_FACTOR)
    rows = []
    for (level, gid), g in service.groupby(["level", "GEOID"]):
        svc = {r.mode: ModeService(vehicle_km=r.vehicle_km * k, vehicle_hours=r.vehicle_hours * k, route_km=r.route_km, stops=r.stops) for r in g.itertuples()}
        a = network_costs(svc, country)["all"]
        rows.append({"level": level, "GEOID": gid, **{m: a[m]["price"] for m in ("operating", "construction", "annual", "vehicle_capital", "service_operating")}})
    return pd.DataFrame(rows)


def build_state(state_dir: Path, country: str, analysis_date: date, feed_dirs: Optional[list] = None) -> pd.DataFrame:
    """``compute_unit_service`` then ``unit_costs``, both written next to the state's data; returns the costs."""
    service = compute_unit_service(state_dir, analysis_date, feed_dirs=feed_dirs)
    costs = unit_costs(service, country)
    costs.to_parquet(Path(state_dir) / COSTS_FILE)
    vkm = Path(state_dir) / "vehicle_km.parquet"
    if not vkm.is_file():   # a study without its own vehicle-km file (Spain): the offer is the sum of the modes
        service.groupby(["level", "GEOID"], as_index=False)["vehicle_km"].sum().round(1).to_parquet(vkm)
    return costs


if __name__ == "__main__":
    day = date.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else date(2026, 8, 21)
    print(build_state(Path(sys.argv[1]), sys.argv[2], day).describe().T)


def attach_to_index(data_root: Path, chunk_dir: Path, country: str) -> int:
    """Put every state's ``unit_costs.parquet`` into the stats chunks' ``index.json`` (the ``cap``, ``veh``, ``opx``, ``ann`` of each county and place, and the state's
    totals) and rebuild the ranking table, without rebuilding the chunks. Returns the number of units with a network cost.

    Args:
        data_root: The study's data folder (one folder per state or community).
        chunk_dir: Its ``stats_chunks`` folder.
        country: ``us`` or ``spain`` (the prices and income of the ranking page).
    """
    import json

    from transitlos.map.ranking_tab import build_ranking_table

    path = Path(chunk_dir) / "index.json"
    index = json.loads(path.read_text())
    n = 0
    for st in index["states"]:
        f = Path(data_root) / st["key"] / COSTS_FILE
        if not f.is_file():
            continue
        c = pd.read_parquet(f)
        costs = {(r.level, r.GEOID): r for r in c.itertuples()}
        for lvl, lst in (("county", st["counties"]), ("place", st["places"])):
            for e in lst:
                r = costs.get((lvl, e["id"]))
                if r is not None:
                    e.update(cap=round(float(r.construction), 3), veh=round(float(r.vehicle_capital), 3), opx=round(float(r.operating), 3), ann=round(float(r.annual), 3))
                    n += 1
        st["cap"] = round(sum(e.get("cap", 0.0) for e in st["counties"]), 3)
        st["veh"] = round(sum(e.get("veh", 0.0) for e in st["counties"]), 3)
    path.write_text(json.dumps(index, separators=(",", ":")))
    build_ranking_table(str(chunk_dir), country)
    return n
