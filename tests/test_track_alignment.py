import numpy as np
import polars as pl
import pyproj
import pytest
import shapely

from transitlos.costs.network import ModeService, client_rates, network_costs
from transitlos.transit.track_alignment import alignment_by_area, stop_pairs

T = pyproj.Transformer.from_crs(4326, 32631, always_xy=True)
BACK = pyproj.Transformer.from_crs(32631, 4326, always_xy=True)
X, Y = 500000.0, 4600000.0


def _line(x0, x1, y=0.0):
    lon, lat = BACK.transform([X + x0, X + x1], [Y + y, Y + y])
    return shapely.to_wkb(shapely.linestrings(np.column_stack([lon, lat])))


def _tracks(rows):
    return pl.DataFrame({"kind": [r[0] for r in rows], "alignment": [r[1] for r in rows], "geometry": [r[2] for r in rows]})


def _pairs(*rows):
    return pl.DataFrame([(X + a, Y + c, X + b, Y + d, float(n)) for a, c, b, d, n in rows], schema=["x0", "y0", "x1", "y1", "services"], orient="row")


def _find(mode, pairs, rows):
    return alignment_by_area({mode: {"pairs": [pairs]}}, _tracks(rows), [shapely.box(X - 500, Y - 5000, X + 10500, Y + 5000)], T)[0]


def test_busy_lines_weigh_more_and_no_shapes_are_needed():
    rows = [("subway", "underground", _line(0, 5000)), ("subway", "bridge", _line(5000, 10000)), ("rail", "overground", _line(0, 10000, 30))]
    m = _find("metro", _pairs((0, 200, 5000, 200, 30), (5000, 200, 10000, 200, 10)), rows)["metro"]      # the stops of the feed lie 200 m away
    assert m["line"] == pytest.approx({"underground": 0.75, "bridge": 0.25}, abs=0.01) and m["found"] == 1.0
    assert m["stations"]["underground"] == pytest.approx(0.75, abs=0.26)


def test_services_change_track_over_a_crossover():
    lon, lat = BACK.transform([X + 5000, X + 5050], [Y, Y + 10])
    cross = shapely.to_wkb(shapely.linestrings(np.column_stack([lon, lat])))
    a, b = ("rail", "underground", _line(0, 5000)), ("rail", "overground", _line(5050, 10000, 10))
    pairs = _pairs((0, 0, 10000, 10, 5))
    assert _find("rail", pairs, [a, b]) == {}      # the tracks are not joined
    assert _find("rail", pairs, [a, b, ("rail", "overground", cross)])["rail"]["line"]["underground"] == pytest.approx(0.5, abs=0.01)


def test_stops_far_from_any_track_leave_the_usual_mix():
    assert _find("rail", _pairs((0, 600, 10000, 600, 5)), [("rail", "underground", _line(0, 10000))]) == {}


def test_tram_at_grade_is_split_as_usual():
    m = _find("tram", _pairs((0, 0, 10000, 0, 5)), [("tram", "overground", _line(0, 10000))])["tram"]
    assert m["line"] == pytest.approx({"overground": 0.6, "mixed": 0.4})


def test_stop_pairs_count_runs():
    st = pl.DataFrame({"trip_id": ["a", "a", "a", "b", "b"], "stop_id": ["1", "2", "3", "1", "2"], "stop_sequence": ["1", "2", "10", "1", "2"]})
    p = stop_pairs(st, pl.DataFrame({"trip_id": ["a", "b"], "runs": [3, 1]}), pl.DataFrame({"stop_id": ["1", "2", "3"], "x": [0.0, 1.0, 2.0], "y": [0.0] * 3}))
    assert p.select("x0", "x1", "services").rows() == [(0.0, 1.0, 4.0), (1.0, 2.0, 3.0)]


def test_tunnels_raise_the_cost_and_reach_the_editor():
    svc = lambda a, s=None: {"metro": ModeService(route_km=10, stops=10, alignment=a, station_alignment=s)}   # noqa: E731
    cost = lambda *a: network_costs(svc(*a), "US")["all"]["construction"]["price"]   # noqa: E731
    ground, tunnel = {"overground": 1.0}, {"underground": 1.0}
    assert cost(ground) < cost(ground, tunnel) < cost(tunnel)
    r = client_rates("US", alignments={"metro": {"line": tunnel, "stations": ground}})["modes"]["metro"]
    assert 10 * (r["build_km"] + r["build_stop"]) / 1e6 == pytest.approx(cost(tunnel, ground))
