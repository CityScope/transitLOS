"""The network of a country: the day of a feed, untidy numbers, rail length along the tracks and the figures of the map's areas."""
import gzip
import json
from datetime import date
from types import SimpleNamespace

import numpy as np
import pandas as pd
import polars as pl
import shapely

from transitlos.country import network_costs as N
from transitlos.transit.service_modes import mode_parts
from transitlos.transit.vehicle_km import active_trips


def _feed(d, lat=("0.0", "0.1"), exception="20261028"):
    d.mkdir(exist_ok=True)
    (d / "routes.txt").write_text("route_id,route_type\nM,1\n")
    (d / "trips.txt").write_text("trip_id,route_id,service_id\nt1,M,weekday\nt2,M,by_date\n")
    (d / "stops.txt").write_text(f"stop_id,stop_lat,stop_lon\na,{lat[0]},0.0\nb,{lat[1]},0.0\n")
    (d / "stop_times.txt").write_text("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" + "".join(f"{t},08:00:00,08:00:00,a,1\n{t},08:10:00,08:10:00,b,2\n" for t in ("t1", "t2")))
    (d / "calendar.txt").write_text("service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nweekday,1,1,1,1,1,0,0,20261001,20261231\n")
    (d / "calendar_dates.txt").write_text(f"service_id,date,exception_type\nby_date,{exception},1\n")
    return d


def test_a_day_inside_the_calendar_is_never_moved(tmp_path):
    """A metro whose service is listed date by date runs on the chosen day."""
    assert set(active_trips(_feed(tmp_path / "f"), date(2026, 10, 28))["trip_id"]) == {"t1", "t2"}


def test_coordinates_with_spaces_are_read(tmp_path):
    same = SimpleNamespace(transform=lambda x, y: (np.asarray(x) * 1e5, np.asarray(y) * 1e5))
    part = next(mode_parts(_feed(tmp_path / "f", lat=("  0.0", "  0.1")), date(2026, 10, 28), same))
    assert part["mode"] == "metro" and len(part["points"]) == 2 and round(part["total_km"]) == 20


def test_rail_is_as_long_as_its_tracks():
    areas = np.array([shapely.box(0, -5000, 10000, 5000), shapely.box(10000, -5000, 20000, 5000)])
    ends = [[0, 0, 5000, 3000], [5000, 3000, 9000, 0]]      # the track goes round; the straight line 0-9000 does not exist
    track = pl.DataFrame({"x": [2500.0, 7000.0], "y": [1500.0, 1500.0], "length_m": [6000.0, 5000.0], "services": [10.0, 10.0], **{c: [float(e[i]) for e in ends] for i, c in enumerate(("x0", "y0", "x1", "y1"))}})
    pairs = pl.DataFrame({"x0": [0.0, 10500.0], "y0": [0.0, 0.0], "x1": [9000.0, 12500.0], "y1": [0.0, 0.0], "services": [10.0, 3.0]})
    lines = shapely.linestrings(pairs.select("x0", "y0", "x1", "y1").to_numpy().reshape(-1, 2, 2))
    parts = {"rail": {"vehicle_km": np.array([90.0, 6.0]), "vehicle_hours": np.array([2.0, 1.0]), "vehicles": np.array([4.0, 2.0]), "segments": [], "points": [], "pairs": []}}
    N.on_real_tracks(parts, {"rail": (pairs, lines, SimpleNamespace(found=np.array([True, False]), tracks=track))}, areas)
    assert parts["rail"]["vehicle_km"].tolist() == [110.0, 6.0]
    assert sorted(len(s) for s in parts["rail"]["segments"]) == [1, 2] and parts["rail"]["vehicles"].sum() == 6.0


def test_every_area_is_the_sum_of_its_municipalities(tmp_path):
    root, out = tmp_path / "study", tmp_path / "map"
    spec = SimpleNamespace(data=root, web="web")
    N.folder(spec).mkdir(parents=True)
    pd.DataFrame({"GEOID": ["m1", "m1", "m2"], "unit": ["01", "01", "02"], "mode": ["bus", "metro", "bus"], "vehicle_km": [100.0, 50.0, 30.0], "construction": [10.0, 90.0, 5.0],
                  "vehicle_capital": [2.0, 8.0, 1.0]}).to_parquet(N.folder(spec) / "network.parquet")
    chunks = out / "stats_chunks"
    (chunks / "ranking_cols").mkdir(parents=True)
    with gzip.open(chunks / "A.json.gz", "wt") as f:
        json.dump({"h3_cell": ["a", "b", "c"], "level_of_service": [50, 20, 0], "population": [10, 5, 1], "urbanization_smod": [30, 21, 13], "county": [0, 1, 1], "place": [0, 1, 2]}, f)
    (chunks / "index.json").write_text(json.dumps({"states": [{"key": "A", "name": "A", "vkm": 0, "counties": [{"id": "01"}, {"id": "02"}], "places": [{"id": "m1"}, {"id": "m2"}, {"id": "m3"}]}]}))
    row = lambda i, k: {"name": k, "state": "A", "i": i, "id": k, "mean_population": 1.0, "w_population": 5.0}
    levels = {"state": [{**row(0, "A")}], "county": [row(0, "01"), row(1, "02")], "place": [row(i, f"m{i + 1}") for i in range(3)], "metro": [{"name": "M", "id": "9", "munis": ["m1", "m2", "m3"]}]}
    (chunks / "ranking.json").write_text(json.dumps({"levels": levels, "weights": ["population"], "money": {"real": 0.6, "price": 1.0, "income": 17.0}}))
    (chunks / "ranking_cols" / "columns.json").write_text(json.dumps({"columns": ["population"], "relative": [False], "pct": [0], "levels": {"place": [0]}}))
    for _ in range(2):      # repeating changes nothing
        assert N.add_to_map(spec, out) == 2
        r = json.loads((chunks / "ranking.json").read_text())["levels"]
        assert [x.get("cap") for x in r["place"]] == [100.0, 5.0, None] and [x["cap"] for x in r["county"]] == [100.0, 5.0]
        assert r["state"][0]["cap"] == r["metro"][0]["cap"] == 105.0 and r["state"][0]["vkm"] == 180 and r["metro"][0]["veh"] == 11.0
        assert sum(r["metro"][0]["W"]) == sum(r["place"][0]["W"]) + sum(r["place"][1]["W"]) == 15
        top = json.loads((chunks / "ranking_top.json").read_text())
        assert top["money"]["real"] == 0.6 and top["levels"]["county"][0]["cap"] == 100.0
        cols = json.loads((chunks / "ranking_cols" / "columns.json").read_text())
        assert cols["columns"] == ["population", "network_value_musd"] and cols["levels"]["place"] == [0, 1]
        assert json.loads(gzip.open(chunks / "ranking_cols" / "place" / "1.json.gz").read()) == [100.0, 5.0, None]


def test_editor_rates(tmp_path):
    """The editor's file: the works of every unit with its own tunnels, the metro lines and the municipality of every stop."""
    import gzip
    import json
    from types import SimpleNamespace

    import geopandas as gpd
    import numpy as np
    import pandas as pd
    import shapely
    from transitlos.country import network_costs

    data = tmp_path / "data"
    (data / "network_costs").mkdir(parents=True)
    (tmp_path / "web").mkdir()
    (tmp_path / "feeds" / "7").mkdir(parents=True)
    (tmp_path / "feeds" / "7" / "routes.txt").write_text("route_id,route_type\na,1\nb,3\nc,109\n")
    gpd.GeoDataFrame({"GEOID": ["01001", "02001"], "unit": ["01", "02"], "group": ["01001", "02"]}, geometry=[shapely.box(0, 0, 9e4, 1e5), shapely.box(1e5, 0, 2e5, 1e5)], crs=32631).to_parquet(data / "network_costs" / "municipalities.parquet")
    pd.DataFrame({"GEOID": ["01001", "02001"], "unit": ["01", "02"], "group": ["01001", "02"], "mode": "metro", "route_km": [5.0, 5.0]}).to_parquet(data / "network_costs" / "network.parquet")
    line = lambda a: {"metro": {"line": {a: 1.0}, "stations": {a: 1.0}, "found": 1.0}}   # noqa: E731
    (data / "network_costs" / "alignment.json").write_text(json.dumps({"01001": line("underground"), "02": line("overground")}))
    ll = gpd.GeoSeries([shapely.Point(1.5e5, 5e4), shapely.Point(5e4, 5e4)], crs=32631).to_crs(4326)
    (tmp_path / "web" / "stop_lonlat.bin.gz").write_bytes(gzip.compress(np.column_stack([ll.x, ll.y]).astype(np.float32).tobytes()))
    spec = SimpleNamespace(web="web", data=data, country="spain", feeds=tmp_path / "feeds", feed_days=lambda: {"7": "2026-10-01"})
    assert network_costs.editor_rates(spec, tmp_path)
    r = json.loads((tmp_path / "web" / "costs_rates.json").read_text())
    assert r["units"][0]["metro"]["build_km"] > 2 * r["units"][1]["metro"]["build_km"] and r["route_modes"] == {"7:a": "metro", "7:c": "rail"}
    assert np.frombuffer(gzip.decompress((tmp_path / "web" / "stop_place.bin.gz").read_bytes()), np.uint16).tolist() == [1, 0]
