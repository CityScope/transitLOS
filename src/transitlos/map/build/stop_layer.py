"""The stops layer of the map."""
from __future__ import annotations

from typing import Callable

from typing import Any

import json
from typing import Dict, List, Optional, Tuple
import geopandas as gpd
import numpy as np
import pandas as pd
from ..routes import MODE_FALLBACK_COLOR
from .templates import _template





# Zoom at or above which the optional per-stop text annotations ("stop names"
# / "routes" checkboxes) render. Deliberately high: these are per-stop DOM
# labels, and below this zoom a real city's stop density makes them both
# unreadable and slow.
STOP_ANNOTATION_MIN_ZOOM = 16

# Line weight per mode -- rail heaviest, bus lightest, so the network
# hierarchy reads at a glance even when all three modes are on (user 2026-11-17: bus thinner than tram, tram thinner than rail on
# every map; 1.2 / 1.7 / 2.2 with a constant-width casing looked alike, so the steps are wider and the casing scales with the line).
_ROUTE_MODE_WEIGHT = {"rail": 3.2, "tram": 2.0, "bus": 1.0}


# The client-side badge (see `_stops_layer_block`'s `svgFor`) now draws its
# own small line-art SVG per mode directly in JS -- no server-side glyph
# table is needed for it any more.

# Blue sequential scale (light -> dark) for stop_score, distinct from the
# RdYlGn scale used everywhere else -- stops are a genuinely different kind
# of marker (mode emoji, not a filled shape) so a different palette keeps
# them visually distinguishable from the hexagon/circle/census fill.
STOP_BLUE_HEX = ["#deebf7", "#9ecae1", "#4292c6", "#2171b5", "#084594"]


_MODE_RANK = {"rail": 0, "tram": 1, "bus": 2}


SAME_PLACE_M = 3.0     # any two stops this near are one stop
SAME_SIGN_M = 10.0     # ... of one mode
SAME_NAME_M = 30.0     # ... of one mode and one name


def _plain(name: Any) -> str:
    import re
    import unicodedata

    t = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower() if isinstance(name, str) else ""
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _merge_colocated_stops(stops_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Stops at practically one place (often the same stop published by two feeds, or as one id per mode) become ONE symbol: less than
    `SAME_PLACE_M` apart, or of one mode and less than `SAME_SIGN_M` (`SAME_NAME_M` with the same name) apart. The one with the best stop score
    (then the best mode: rail > tram > bus) keeps its id, position, mode symbol and scores, and takes in its neighbours (never a chain of them);
    its routes (all_routes / stop_routes / route_info) become the union of every member's, `modes_here` lists every member's mode (best first)
    and `merged_stop_ids` every member's id. With `score_station` (the scoring station of every stop; else `parent_station`), the
    lines of a stop of another one are marked in `route_info` as not among those that give the score. Display only."""
    if stops_gdf is None or len(stops_gdf) < 2:
        return stops_gdf
    from scipy.spatial import cKDTree

    g = stops_gdf.to_crs(4326) if stops_gdf.crs is not None else stops_gdf
    lon, lat = g.geometry.x.to_numpy(), g.geometry.y.to_numpy()
    ok = np.flatnonzero(np.isfinite(lon) & np.isfinite(lat))
    if len(ok) < 2:
        return stops_gdf
    xy = np.c_[lon * 111_320.0 * np.cos(np.radians(float(lat[ok].mean()))), lat * 110_574.0]
    score = pd.to_numeric(g["stop_score"], errors="coerce").to_numpy(dtype=float) if "stop_score" in g.columns else np.zeros(len(g))
    modes = g["mode_category"].astype(str).to_numpy() if "mode_category" in g.columns else np.full(len(g), "bus")
    names = [_plain(n) for n in g["stop_name"]] if "stop_name" in g.columns else [""] * len(g)
    pairs = ok[cKDTree(xy[ok]).query_pairs(SAME_NAME_M, output_type="ndarray")]
    near: Dict[int, List[int]] = {}
    if len(pairs):
        d = np.hypot(*(xy[pairs[:, 0]] - xy[pairs[:, 1]]).T)
        one = np.array([bool(names[i]) and names[i] == names[j] for i, j in pairs])
        same = modes[pairs[:, 0]] == modes[pairs[:, 1]]
        for i, j in pairs[(d < SAME_PLACE_M) | (same & ((d < SAME_SIGN_M) | one))].tolist():
            near.setdefault(i, []).append(j)
            near.setdefault(j, []).append(i)
    if not near:
        return stops_gdf
    station = next((g[c].to_numpy() for c in ("score_station", "parent_station") if c in g.columns), None)
    gone, extra = set(), {}
    for best in sorted(near, key=lambda k: (-(score[k] if np.isfinite(score[k]) else -1e9), _MODE_RANK.get(modes[k], 9), k)):
        if best in gone or best in extra:
            continue
        idx = [best] + [k for k in near[best] if k not in gone and k not in extra]
        if len(idx) == 1:
            continue
        gone.update(idx[1:])

        def union(col: str, sep: str) -> Optional[str]:
            if col not in g.columns:
                return None
            out: Dict[str, str] = {}
            for k in idx:
                v = g[col].iloc[k]
                for t in v.split(sep) if isinstance(v, str) else ():
                    if col == "route_info" and station is not None and station[k] != station[best] and t.count("~") == 4:
                        t = t[:t.rindex("~")] + "~0"
                    key = t[:t.rindex("~")] if t.count("~") == 4 else t
                    if t and (key not in out or (t.endswith("~1") and out[key].endswith("~0"))):
                        out[key] = t
            return sep.join(out.values()) or None
        extra[best] = {"all_routes": union("all_routes", ","), "stop_routes": union("stop_routes", ","), "route_info": union("route_info", ";"),
                       "modes_here": ",".join(sorted({modes[k] for k in idx}, key=lambda m: _MODE_RANK.get(m, 9))),
                       "merged_stop_ids": ",".join(dict.fromkeys(str(g["stop_id"].iloc[k]) for k in idx)) if "stop_id" in g.columns else None}
    keep = [k for k in range(len(g)) if k not in gone]
    out = stops_gdf.iloc[keep].copy()
    for col in ("all_routes", "stop_routes", "route_info", "modes_here", "merged_stop_ids"):
        if col not in out.columns:
            out[col] = None
        out[col] = out[col].astype(object)
    pos = {k: n for n, k in enumerate(keep)}
    for k, d in extra.items():
        for col, v in d.items():
            if v is not None:
                out.iat[pos[k], out.columns.get_loc(col)] = v
    return out


def merge_stop_records(records: List[Dict]) -> List[Dict]:
    """The stop records of a built map (`_stops_json_data`) with :func:`_merge_colocated_stops` applied."""
    t = pd.DataFrame(records)
    if len(t) < 2:
        return records
    t["mode_category"] = t["mode"]
    m = _merge_colocated_stops(gpd.GeoDataFrame(t, geometry=gpd.points_from_xy(t["lon"], t["lat"]), crs=4326))
    fields = ("all_routes", "stop_routes", "route_info", "modes_here", "merged_stop_ids")
    out = []
    for i, row in zip(m.index, m[[c for c in fields if c in m]].to_dict("records")):
        r = dict(records[i])
        if "merged_stop_ids" in r and isinstance(row.get("merged_stop_ids"), str):
            row["merged_stop_ids"] = ",".join(dict.fromkeys((r["merged_stop_ids"] + "," + row["merged_stop_ids"]).split(",")))
        r.update({k: v for k, v in row.items() if isinstance(v, str)})
        out.append(r)
    return out


def _stop_record(_num: Callable, _score01: Callable, i: int, lat: np.ndarray, lon: np.ndarray, mode: pd.Series, route_col: Optional[str], row: pd.Series) -> dict:
    """One stop as the page reads it."""
    route_val = row.get(route_col) if route_col else None
    # `stop_id`/`parent_station`: real GTFS identity fields, threaded
    # through from `transitlos.transit.stops.download_and_prepare_stops` (real
    # linkage where the agency provides it, else a `stop_group_distance`
    # proximity fallback -- see that module's docstring / round-19's
    # memory note). `parent_station` is never null on this pipeline's
    # output (falls back to the stop's own `stop_id` when ungrouped), so
    # the client can always tell "this platform" from "this station".
    stop_id_val = row.get("stop_id")
    parent_val = row.get("parent_station")
    # `stop_routes`: routes serving this exact `stop_id` (a real,
    # per-platform GTFS aggregation -- see `stops.py`'s
    # `per_stop_id_route_list`), distinct from `all_routes`/`route`
    # (station-wide, `at="parent_station"` grouped) so the popup can show
    # "routes at this stop" separately from "other routes via this
    # station" without fabricating anything.
    stop_routes_val = row.get("stop_routes") if "stop_routes" in row else None
    all_routes_val = row.get("all_routes") if "all_routes" in row else route_val
    # `reliability` (the optional MR_CV refinement) is NOT a measured metric on this pipeline -- `headway_cv`
    # (headway variance/regularity) is never available from
    # pyGTFSHandler today (`transitlos.scoring.stop_scores.compute_stop_scores`),
    # so `mrc_score` always falls back to the mode-categorical default
    # (`MR_mode`, Section 2.3(a)) and every row is flagged
    # `reliability_score_is_assumed=True`. This popup therefore never has
    # a real, distinct "reliability" number to show separately from
    # `mrc_score` (mode and reliability are one combined axis in the
    # current model -- `mrc.py`'s module docstring) -- shown as "N/A" so
    # nothing is fabricated. Only meaningful once a future pipeline
    # change actually measures headway_cv.
    reliability_assumed = bool(row.get("reliability_score_is_assumed", True))
    reliability_val = None
    rec = {
        "lon": float(lon[i]),
        "lat": float(lat[i]),
        "mode": str(mode[i]),
        "stop_id": str(stop_id_val) if pd.notna(stop_id_val) else None,
        "parent_station": str(parent_val) if pd.notna(parent_val) else None,
        "parent_station_name": str(row["parent_station_name"]) if "parent_station_name" in row and pd.notna(row["parent_station_name"]) else None,
        # Real set of mode classes present at this station (e.g. "bus +
        # rail"), from `stops.py`'s cheap `station_modes` -- see its
        # comment for why this replaced an earlier, memory-unsafe
        # attempt to also recompute a mode-restricted headway/speed.
        "station_modes": str(row["station_modes"]) if "station_modes" in row and pd.notna(row["station_modes"]) else None,
        "stop_name": str(row["stop_name"]) if "stop_name" in row and pd.notna(row["stop_name"]) else None,
        "route": str(route_val) if pd.notna(route_val) else None,
        "stop_routes": str(stop_routes_val) if pd.notna(stop_routes_val) else None,
        "all_routes": str(all_routes_val) if pd.notna(all_routes_val) else None,
        "route_info": str(row["route_info"]) if "route_info" in row and pd.notna(row["route_info"]) else None,
        "station_mode": str(row["scoring_mode"]) if "scoring_mode" in row and pd.notna(row["scoring_mode"]) else None,
        "headway_minutes": _num(row.get("headway_minutes")),
        "avg_speed_kmh": _num(row.get("avg_speed_kmh")),
        "mode_category": row.get("mode_category") if "mode_category" in row and pd.notna(row.get("mode_category")) else None,
        "mrc_score": _score01(row.get("mrc_score")),
        "speed_score": _score01(row.get("speed_score")),
        "frequency_score": _score01(row.get("frequency_score")),
        "stop_score": _score01(row.get("stop_score")),
        "reliability": reliability_val,
        "modes_here": str(row["modes_here"]) if "modes_here" in row and isinstance(row["modes_here"], str) else None,
        "merged_stop_ids": str(row["merged_stop_ids"]) if "merged_stop_ids" in row and isinstance(row["merged_stop_ids"], str) else None,
    }
    # Compact payload (a nationwide map embeds 100k+ stops): coordinates to ~0.1 m and no null-valued keys
    # (the client reads absent fields as null).
    rec["lon"], rec["lat"] = round(rec["lon"], 6), round(rec["lat"], 6)
    return rec


def _stops_json_data(stops_gdf: gpd.GeoDataFrame, score_domain: Tuple[float, float]) -> str:
    """Column-oriented JSON for the stops layer: lon/lat + mode/score + popup detail fields.

    Each source row is really a (physical stop, route) pair collapsed to one row per
    stop by `transitlos.transit.stops.download_and_prepare_stops`'s `how="best"` headway
    aggregation, so `route_label`/`route_id` on a given row is only that stop's single
    busiest route. `all_routes` (built there from raw GTFS `stop_times`/`trips`,
    independent of that collapse) lists *every* route actually serving the physical
    stop, and is preferred here when present.
    """
    stops_gdf = _merge_colocated_stops(stops_gdf)   # stops at one place: one symbol (best mode), every mode and route listed
    stops_wgs84 = stops_gdf.to_crs(4326) if stops_gdf.crs is not None else stops_gdf
    lon = stops_wgs84.geometry.x.to_numpy()
    lat = stops_wgs84.geometry.y.to_numpy()
    mode = (
        stops_wgs84["mode_category"].to_numpy() if "mode_category" in stops_wgs84.columns
        else np.full(len(stops_wgs84), "bus")
    )
    route_col = "all_routes" if "all_routes" in stops_wgs84.columns else (
        "route_label" if "route_label" in stops_wgs84.columns else (
            "route_id" if "route_id" in stops_wgs84.columns else None
        )
    )

    def _num(v: Any) -> Optional[float]:
        if v is None:
            return None
        try:
            fv = float(v)
            return None if not np.isfinite(fv) else round(fv, 4)
        except (TypeError, ValueError):
            return None

    def _score01(v: Any) -> Optional[float]:
        # 2026-09-23, explicit user request (item 4): every 0-1 score
        # displayed/stored as 0-100. `mode_score`/`speed_score`/
        # `frequency_score`/`stop_score` (unlike `level_of_service`) stay
        # genuinely [0, 1] at their Python source
        # (`transitlos.scoring.stop_scores.compute_stop_scores`) -- rescaling them
        # there would corrupt the internal stop_score_bucket/distance-matrix
        # math `level_of_service.py` builds from that same column. So the
        # x100 rescale happens only here, at this popup-data boundary,
        # purely for display -- consistent with `score_domain` below (itself
        # derived from the now-0-100 `level_of_service` column) so the blue
        # badge tint math (`(r.stop_score - sMin)/(sMax-sMin)`) still lines
        # up with the domain it's compared against.
        n = _num(v)
        return None if n is None else round(n * 100.0, 4)

    records = []
    for i in range(len(stops_wgs84)):
        # A single non-finite coordinate breaks the whole client-side `forEach` loop
        # (`L.marker([NaN, NaN])` throws), silently dropping every stop marker --
        # so stops without a usable point geometry are skipped here instead.
        if not (np.isfinite(lon[i]) and np.isfinite(lat[i])):
            continue
        row = stops_wgs84.iloc[i]
        rec = _stop_record(_num, _score01, i, lat, lon, mode, route_col, row)
        records.append({k: v for k, v in rec.items() if v is not None})
    return json.dumps(
        {"records": records, "score_domain": list(score_domain), "blue_scale": STOP_BLUE_HEX}, separators=(",", ":")
    )


def _stops_layer_block(stops_gdf: gpd.GeoDataFrame, score_domain: Tuple[float, float], map_var: Optional[str], layer_control_var: Optional[str]) -> str:
    """Assemble the stops-layer data + Leaflet.markercluster wiring for injection into the saved map.

    A genuinely different rendering path from every other layer here: real
    Leaflet `L.marker`s with `L.divIcon` content (an emoji, no background
    shape, per the request) inside a `Leaflet.markercluster` group --
    vector-tile canvas styling has no notion of "cluster nearby features
    into a bubble at low zoom" or arbitrary per-feature HTML content, both
    of which this needs.
    """
    map_ref = f'window["{map_var}"]' if map_var else "null"
    # NOT `window["<name>"]` -- the folium variable is `let`-scoped, which
    # never becomes a `window` property (see `_extract_layer_control_var`'s
    # docstring); `_inject_controls_into_saved_html` bridges it onto this
    # explicit global instead.
    control_ref = "window.__layerControlRef" if layer_control_var else "null"
    data_json = _stops_json_data(stops_gdf, score_domain)
    mode_fallback_json = json.dumps(MODE_FALLBACK_COLOR)
    anno_min_zoom = STOP_ANNOTATION_MIN_ZOOM

    js = _template("stops_layer_block_1.js", [data_json, map_ref, control_ref, mode_fallback_json, anno_min_zoom])
    return (
        _template("stops_layer_block_2.html") + js + "\n});\n</script>\n"
    )
