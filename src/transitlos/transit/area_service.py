"""Daily vehicle-kilometres of a city's transit service inside its AOI (metro) and city core.

`vehicle_km = sum over trips running on the analysis day of  (runs of the trip) x (distance of the trip inside the area)`:
  * trips running that day: `calendar.txt` / `calendar_dates.txt` services active on the picked date (same date as the stop
    scoring, `picked_dates`);
  * runs: 1 for a normal trip; for a trip in `frequencies.txt` every headway window gives `(end - start) // headway` runs (a trip every
    5 minutes is 12 trips an hour);
  * distance inside the area: the length of the trip's `shapes.txt` line clipped to the area (metric UTM); a trip without a shape
    uses the straight lines between its stops.
Writes `<city>/results/vehicle_km.json`, read by the Place-rank tab of the map (population, vehicle-km, vehicle-km per person).
"""
from __future__ import annotations

import json
import pathlib
from datetime import date

import geopandas as gpd


import pyproj
import shapely

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Optional
    from pathlib import Path
    from typing import Union

#: tracks this far (degrees) outside the areas are read too: a service that crosses the edge is followed to its next stop
TRACK_MARGIN_DEG = 0.3


def compute_vehicle_km(city_dir: Union[str, Path], aoi: gpd.GeoDataFrame, core: gpd.GeoDataFrame | None = None, dates: dict | None = None, extra: dict | None = None, stops_per_feed: bool = False,
                      day_type: str = "weekday", country: str | None = None, region: str = "", pbf: Optional[Union[str, Path]] = None) -> dict:
    """Vehicle-km of the city's service by area, for the given ``dates`` and ``day_type``; with ``country`` also its costs, the tracks underground, on bridges and at
    grade read from the OpenStreetMap extract ``pbf`` (without it, the usual mix of each mode). Trips that the scoring found repeated are left out."""
    from transitlos.transit.repeated_trips import load
    from transitlos.transit.vehicle_km import metric_crs_for, vehicle_km_by_area

    city_dir = pathlib.Path(city_dir)
    aoi4326 = aoi.to_crs(4326)
    centre = aoi4326.union_all().centroid
    to_metric = pyproj.Transformer.from_crs(4326, metric_crs_for(centre.x, centre.y), always_xy=True)
    names = ["metro"] + (["core"] if core is not None and len(core) else [])
    geoms = [aoi4326.union_all()] + ([core.to_crs(4326).union_all()] if "core" in names else [])
    for n_, g_ in (extra or {}).items():   # further analysis areas (official metro area, municipality)
        names.append(n_); geoms.append(g_.to_crs(4326).union_all())
    areas = gpd.GeoSeries([shapely.ops.transform(to_metric.transform, g) for g in geoms])
    dates = dict(dates or picked_dates(city_dir, aoi4326, stops_per_feed, day_type))
    # the date each feed was really scored on (a feed without service on the shared date is scored alone on its own representative
    # day: results/stops.parquet records it per `source_feed`) -- vehicle-km on that same day, never a different one
    try:
        import pandas as pd

        sp = city_dir / "results" / "stops.parquet"
        if sp.is_file():
            st = pd.read_parquet(sp, columns=["source_feed", "analysis_date"])
            for f_, d_ in st.dropna().drop_duplicates("source_feed").itertuples(index=False):
                if f_ in dates:
                    dates[f_] = date.fromisoformat(str(d_)[:10])
    except Exception:  # noqa: BLE001 -- older stops tables without the columns
        pass
    total = {k: {"vehicle_km": 0.0, "trip_runs": 0.0} for k in names}
    modes: dict = {k: {} for k in names}   # per area and mode: vehicle km, vehicle hours, route km, stops of the day (for the costs)
    used, tracks, skipped = {}, {}, []
    repeated = load(city_dir / "scoring")
    for d in sorted(p for p in (city_dir / "gtfs").iterdir() if p.is_dir() and (p / "stops.txt").is_file()):
        day = dates.get(d.name)
        if day is None:
            continue
        km, runs = vehicle_km_by_area(d, day, areas, to_metric, repeated.get(d.name, ()))
        if runs.sum() > 0 or km.sum() > 0:
            used[d.name] = day.isoformat()
        for n, name in enumerate(names):
            total[name]["vehicle_km"] += float(km[n])
            total[name]["trip_runs"] += float(runs[n])
        if country:
            try:
                from transitlos.transit.service_modes import service_by_mode

                for mode, vals in service_by_mode(d, day, areas, to_metric, tracks, repeated.get(d.name, ())).items():
                    for n, name in enumerate(names):
                        m = modes[name].setdefault(mode, {"vehicle_km": 0.0, "vehicle_hours": 0.0, "route_km": 0.0, "stops": 0.0, "vehicles": 0.0})
                        for key in m:
                            m[key] += float(vals[key][n])
            except Exception as exc:  # noqa: BLE001 -- the costs are extra: never stop the vehicle-km
                skipped.append(d.name)
                print(f"[vehicle_km] service by mode skipped for {d.name}: {exc!r}")
    if tracks:   # a track or station that several feeds use is built once
        from transitlos.transit.service_modes import shared_tracks

        for mode, vals in shared_tracks(tracks, areas).items():
            for n, name in enumerate(names):
                modes[name][mode].update(route_km=float(vals["route_km"][n]), stops=float(vals["stops"][n]))
    alignments = None
    if country and pbf and any(m in tracks for m in ("tram", "metro", "rail")):
        from transitlos.transit.track_alignment import alignment_by_area
        from pygeofeatures.transport.railways.worldwide.osm import load_railways

        found = alignment_by_area(tracks, load_railways(pbf, gpd.GeoDataFrame(geometry=[shapely.box(*gpd.GeoSeries(geoms, crs=4326).total_bounds).buffer(TRACK_MARGIN_DEG)], crs=4326), service_tracks=True), areas, to_metric)
        alignments = {name: found[n] for n, name in enumerate(names)}
    out = {"city": city_dir.name, "dates": used, **{k: total[k] for k in names},
           "method": "daily vehicle-km on the analysis date inside the area: active trips x frequency runs x shape length clipped to the area"}
    for k in names:
        if k in out:
            out[k] = {a: round(b, 1) for a, b in out[k].items()}
    (city_dir / "results").mkdir(parents=True, exist_ok=True)
    (city_dir / "results" / "vehicle_km.json").write_text(json.dumps(out, indent=1))
    if skipped:
        raise RuntimeError(f"the network costs would lack the feeds {skipped}")
    if country:
        from ..costs.area_costs import write_network_costs

        write_network_costs(city_dir, modes, country, region, day_type, alignments)
    return out


def picked_dates(city_dir: Union[str, Path], aoi: Optional[gpd.GeoDataFrame] = None, stops_per_feed: bool = False, day_type: str = "weekday") -> dict[str, date]:
    """`{feed folder name: analysis date}` exactly as the stop scoring picks them (one shared date, or one per feed for `stops_per_feed`).

    Cached in `<city>/results/analysis_dates.json` (the pick is deterministic given the feeds, and loading the feeds is the slow part).
    """
    import json

    from pyGTFSHandler.feed import Feed
    from transitlos.transit import stops as tstops

    city_dir = pathlib.Path(city_dir)
    cache = city_dir / "results" / ("analysis_dates.json" if day_type == "weekday" else f"analysis_dates_{day_type}.json")
    dirs = [p for p in sorted((city_dir / "gtfs").iterdir()) if p.is_dir() and (p / "stops.txt").is_file()]
    if cache.is_file():
        cached = json.loads(cache.read_text())
        if set(cached) == {d.name for d in dirs}:
            return {k: date.fromisoformat(v) for k, v in cached.items()}
    if aoi is None and (city_dir / "aoi.gpkg").is_file():
        aoi = gpd.read_file(city_dir / "aoi.gpkg").to_crs(4326)
    groups = [[d] for d in dirs] if stops_per_feed else [dirs]
    out: dict[str, date] = {}
    for group in groups:
        try:
            picked = tstops.pick_analysis_date(Feed(gtfs_dirs=[str(d) for d in group], aoi=aoi), day_type=day_type)
        except Exception:  # feed with nothing inside the AOI (the pipeline skips it too)
            continue
        for d in group:
            out[d.name] = picked
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({k: v.isoformat() for k, v in out.items()}))
    return out
