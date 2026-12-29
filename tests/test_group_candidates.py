"""One line published by two feeds is measured once."""
from datetime import date

import geopandas as gpd
import pandas as pd
import polars as pl
import pytest
from shapely.geometry import box

from transitlos.transit import profiles as pr

DAY = date(2024, 11, 6)
AREA = gpd.GeoDataFrame(geometry=[box(-3.1, 39.9, -2.9, 40.2)], crs=4326)


def _feed(folder, name, shift_min, per_hour):
    """Six stops 1.1 km apart, both ways from 5 to 23 h; ``shift_min`` moves the timetable."""
    folder = folder / name
    folder.mkdir()
    clock = lambda m: f"{m // 60:02d}:{m % 60:02d}:00"   # noqa: E731
    trips, times = [], []
    for way, stops in enumerate((range(6), range(5, -1, -1))):
        for n in range(18 * per_hour):
            start = 300 + shift_min + n * 60 // per_hour
            trips.append((f"{name}r", f"{name}s", f"{name}{way}_{n}"))
            times += [(f"{name}{way}_{n}", clock(start + 3 * i), clock(start + 3 * i), f"{name}{s}", i) for i, s in enumerate(stops)]
    tables = {
        "agency": pd.DataFrame([(name, name, "http://x.org", "Europe/Madrid")], columns=["agency_id", "agency_name", "agency_url", "agency_timezone"]),
        "stops": pd.DataFrame([(f"{name}{i}", str(i), 40 + 0.01 * i, -3.0) for i in range(6)], columns=["stop_id", "stop_name", "stop_lat", "stop_lon"]),
        "routes": pd.DataFrame([(f"{name}r", name, "1", 3)], columns=["route_id", "agency_id", "route_short_name", "route_type"]),
        "trips": pd.DataFrame(trips, columns=["route_id", "service_id", "trip_id"]),
        "stop_times": pd.DataFrame(times, columns=["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"]),
        "calendar": pd.DataFrame([(f"{name}s", *[1] * 7, 20240101, 20241231)], columns=["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "start_date", "end_date"]),
    }
    for t, d in tables.items():
        d.to_csv(folder / f"{t}.txt", index=False)
    return folder


def test_two_feeds_of_one_line_have_the_headway_of_one(tmp_path):
    x, y = _feed(tmp_path, "x", 0, 4), _feed(tmp_path, "y", 7, 3)
    said: list = []
    one = pr.group_candidates([x], DAY, AREA)
    both = pr.group_candidates([x, y], DAY, AREA, log=said.append)
    assert both["headway_min"].min() == pytest.approx(one["headway_min"].min())
    assert any("published twice" in s for s in said)


def test_the_repeated_trips_are_told(tmp_path):
    x, y = _feed(tmp_path, "x", 0, 4), _feed(tmp_path, "y", 7, 3)
    trips: list = []
    pr.group_candidates([x, y], DAY, AREA, trips_sink=trips)
    kept = trips[0].group_by("feed").agg(pl.col("kept").mean(), pl.len()).sort("feed")
    assert kept.rows() == [("x", 1.0, 144), ("y", 0.0, 108)]
