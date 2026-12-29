"""Stops at one place get one symbol with the lines of all of them."""
from types import SimpleNamespace

import geopandas as gpd
import numpy as np
import polars as pl

from transitlos.country.share_model import station_service
from transitlos.country.stops import counted_lines
from transitlos.map.build.stop_layer import _merge_colocated_stops, merge_stop_records
from transitlos.scoring.params import DEFAULT

M = 1 / 110_574.0


def _stops(rows):
    """rows: id, metres north, mode, name, score, line"""
    return gpd.GeoDataFrame({
        "stop_id": [r[0] for r in rows], "parent_station": [r[0] for r in rows], "mode_category": [r[2] for r in rows], "stop_name": [r[3] for r in rows],
        "stop_score": [r[4] for r in rows], "all_routes": [r[5] for r in rows], "route_info": [f"{r[5]}~#111111~#FFFFFF~{r[2]}~1" for r in rows],
    }, geometry=gpd.points_from_xy([0.0] * len(rows), [r[1] * M for r in rows]), crs=4326)


def test_copies_of_two_feeds_become_one_symbol_with_both_lines():
    out = _merge_colocated_stops(_stops([("a", 0, "bus", "Calle Mayor", 0.4, "1"), ("b", 22, "bus", "CALLE  MAYOR", 0.6, "2"), ("c", 60, "bus", "Plaza", 0.5, "3")]))
    assert out["stop_id"].tolist() == ["b", "c"]
    b = out.iloc[0]
    assert b["all_routes"] == "2,1" and b["merged_stop_ids"] == "b,a"
    assert [x[-1] for x in b["route_info"].split(";")] == ["1", "0"]     # the score is that of line 2 alone


def test_other_names_and_modes_need_to_be_nearer():
    far = _stops([("a", 0, "bus", "X", 0.4, "1"), ("b", 15, "bus", "Y", 0.6, "2")])
    assert len(_merge_colocated_stops(far)) == 2
    assert len(_merge_colocated_stops(_stops([("a", 0, "bus", "X", 0.4, "1"), ("b", 8, "bus", "Y", 0.6, "2")]))) == 1
    assert len(_merge_colocated_stops(_stops([("a", 0, "bus", "X", 0.4, "1"), ("b", 8, "rail", "X", 0.6, "2")]))) == 2
    assert len(_merge_colocated_stops(_stops([("a", 0, "bus", "X", 0.4, "1"), ("b", 2, "rail", "Y", 0.6, "2")]))) == 1


def test_a_row_of_stops_is_not_a_chain():
    out = _merge_colocated_stops(_stops([(str(i), 8 * i, "bus", str(i), 0.9 - i / 100, str(i)) for i in range(5)]))
    assert out["stop_id"].tolist() == ["0", "2", "4"]


def test_records_of_a_built_map():
    rec = [{"lon": 0.0, "lat": k * 5 * M, "mode": "bus", "stop_id": k, "parent_station": str(k), "stop_score": 50 + k, "route_info": f"L{k}~#1~#2~bus~1"} for k in range(2)]
    out = merge_stop_records([{**r, "stop_id": str(r["stop_id"])} for r in rec])
    assert len(out) == 1 and out[0]["stop_id"] == "1" and out[0]["route_info"].count("~bus~") == 2


def test_lines_of_another_scoring_station_do_not_count():
    g = _stops([("a", 0, "rail", "X", 0.9, "1"), ("b", 5, "rail", "X", 0.6, "2"), ("c", 8, "rail", "X", 0.5, "3")])
    g["route_info"], g["score_station"] = [f"{k}~#1~#2~rail~1" for k in "123"], [7, 7, 8]
    assert _merge_colocated_stops(g)["route_info"].iloc[0].split(";") == ["1~#1~#2~rail~1", "2~#1~#2~rail~1", "3~#1~#2~rail~0"]


def test_lines_marked_by_their_scoring_station():
    info = ["C1~#1~#2~rail~0;REGIONAL~#1~#2~rail~1", None, "9~#1~#2~bus~1"]
    assert counted_lines(info, np.array([4, 4, -1]), {4: ["rail|c1"]}) == ["C1~#1~#2~rail~1;REGIONAL~#1~#2~rail~0", None, info[2]]


def test_a_stop_shows_the_best_station_of_its_place(tmp_path):
    """Two feeds with a station on one point: the frequent one counts, whatever their order."""
    pl.DataFrame({"lat": [39.4, 39.4, 39.401], "lon": [-0.39] * 3}).write_parquet(tmp_path / "stations.parquet")
    np.savez(tmp_path / "profiles.npz", mode=np.array([[2], [2], [2]], np.int8), h=np.array([[260.0], [15.0], [5.0]]), v=np.full((3, 1), 48.0))
    t = pl.DataFrame({"stop_lat": [39.4], "stop_lon": [-0.39]})
    h, v, k = station_service(SimpleNamespace(scoring=tmp_path), t, np.array([2]), DEFAULT)
    assert (h[0], v[0], k[0]) == (15.0, 48.0, 1)
