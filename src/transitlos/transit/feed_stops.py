"""The stops of a feed with service on a day, as the map draws them."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

MODES = ("rail", "tram", "bus")     # the best first; ferries and cable cars have no symbol


def feed_stops(feed: Path, day: str) -> pd.DataFrame:
    """The stops of a feed served on a day: position, name, parent, best mode and lines (the layout of ``results/stops_by_id.parquet``); empty without service.

    Args:
        feed: Unzipped feed.
        day: ISO date.
    """
    from ..map.routes import MODE_FALLBACK_COLOR, _hex_color
    from ..scoring.mrc import mode_category
    from pyGTFSHandler.service_day import _read, services_on

    on = services_on(feed, [pd.Timestamp(day)])[0]
    t = _read(feed / "trips.txt")[["trip_id", "route_id", "service_id"]]
    t = t[t["service_id"].isin(on)]
    st = _read(feed / "stop_times.txt")[["trip_id", "stop_id"]].merge(t[["trip_id", "route_id"]], on="trip_id")[["stop_id", "route_id"]].drop_duplicates()
    if st.empty:
        return pd.DataFrame()
    r = _read(feed / "routes.txt").drop_duplicates("route_id").set_index("route_id")
    col = lambda c: r[c] if c in r else pd.Series("", index=r.index)   # noqa: E731
    label = col("route_short_name").fillna("").where(lambda x: x != "", col("route_long_name")).fillna("").str.replace(r"[~;,]", " ", regex=True)
    mode = r["route_type"].map(lambda x: mode_category(int(x)))
    color = [_hex_color(c, MODE_FALLBACK_COLOR[m]) for c, m in zip(col("route_color"), mode)]
    info = pd.Series([f"{a}~{c}~{_hex_color(x, '#FFFFFF')}~{m}~1" for a, c, x, m in zip(label, color, col("route_text_color"), mode)], index=r.index)
    st["mode"], st["label"], st["info"] = st["route_id"].map(mode), st["route_id"].map(label), st["route_id"].map(info)
    st = st[st["mode"].isin(MODES)].sort_values("label")
    if st.empty:
        return pd.DataFrame()
    g = st.groupby("stop_id")
    out = pd.DataFrame({"mode_category": g["mode"].agg(lambda x: min(x, key=MODES.index)), "all_routes": g["label"].agg(lambda x: ",".join(dict.fromkeys(x))),
                        "route_info": g["info"].agg(lambda x: ";".join(dict.fromkeys(x)))}).reset_index()
    s = _read(feed / "stops.txt").drop_duplicates("stop_id")
    s["parent_station"] = s["parent_station"].fillna("").where(lambda x: x != "", s["stop_id"]) if "parent_station" in s else s["stop_id"]
    out = out.merge(s[["stop_id", "stop_name", "stop_lat", "stop_lon", "parent_station"]], on="stop_id")
    out[["stop_lat", "stop_lon"]] = out[["stop_lat", "stop_lon"]].apply(pd.to_numeric, errors="coerce")
    out["stop_id"], out["parent_station"] = feed.name + ":" + out["stop_id"], feed.name + ":" + out["parent_station"]
    return out.dropna(subset=["stop_lat", "stop_lon"]).assign(scoring_mode=lambda x: x["mode_category"], analysis_date=day, feed=feed.name)
