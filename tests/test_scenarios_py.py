"""The numpy port of the  scenarios (frontend/scenarios.js)."""
import math

import numpy as np
import pytest

from transitlos.scenarios import headway as sc


ROUTES = [{"mode": 0, "length": 10000.0, "v": 20.0, "h": 10.0}, {"mode": 2, "length": 20000.0, "v": 40.0, "h": 6.0}]


def test_vehicles_and_cost_of_doubling_the_frequency():
    # bus: cycle = 2 x 10 km / 20 km/h x 60 x 1.15 = 69 min; 69/5 - 69/10 = 6.9 vehicles
    c = sc.cost(ROUTES, [0.5, 1.0], "US")
    assert math.isclose(c["vehicles"][0], 6.9, rel_tol=1e-9) and c["vehicles"][2] == 0
    assert math.isclose(c["cost"], 6.9 * 650e3)
    assert sc.cost(ROUTES, [2.0, 1.0], "US")["vehicles"][0] < 0       # fewer vehicles, valued at the price
    assert sc.cost(ROUTES, [0.5, 1.0], "ZZ")["cost"] == 6.9 * 420e3     # an unknown country takes the default prices


def test_levels_are_capped_at_three_times_the_frequency_and_snap_picks_the_nearest():
    assert math.isclose(min(sc.LEVELS), 1 / 3) and math.isclose(max(sc.LEVELS), 2.0)
    assert sc.snap(0.51) == min(sc.LEVELS, key=lambda b: abs(math.log(b / 0.51)))


def test_groups_cut_at_the_quartiles():
    g = sc.groups(np.arange(1000.0))
    assert g["edges"] == [250.0, 500.0, 750.0] and np.bincount(g["group"]).tolist() == [250, 250, 250, 250]
    assert sc.groups(np.exp(np.linspace(0, 8, 400)), True)["log"]


def test_a_line_is_shared_by_the_people_it_serves():
    from transitlos.scenarios.line_people import line_shares, overlapping

    # cell 0 lists station 0 twice over two slots; line 0 runs through stations 0 and 1, line 1 through 2, line 2 has no people, line 3 no cells
    stations = np.array([[0, 1], [1, -1], [2, -1], [3, -1], [3, -1]])
    people, area = np.array([30.0, 10.0, 5.0, 0.0, 0.0]), np.array([0, 1, -1, 0, 1])
    m = line_shares(stations, [[0, 1], [2, 1], [3], [4]], people, area, 2).toarray()
    np.testing.assert_allclose(m, [[0.75, 0.25], [30 / 45, 10 / 45], [0.5, 0.5], [0, 0]])
    masks = np.array([[1, 1, 1, 0, 0], [1, 0, 0, 0, 0]], bool)      # two areas, one inside the other
    code, sets = overlapping(masks)
    np.testing.assert_allclose((line_shares(stations, [[0, 1], [2, 1]], people, code, len(sets)) @ sets), [[1, 0.75], [1, 30 / 45]])


def test_a_line_without_a_shape_is_as_long_as_its_stops_in_order():
    from transitlos.scenarios import headway as hw

    stops = [(2.0 + 0.01 * k, 41.0) for k in (4, 0, 7, 2, 6, 1, 3, 5)]      # a straight line, its stops in any order
    assert hw.straight_length(stops) == pytest.approx(hw.haversine((2.0, 41.0), (2.07, 41.0)), rel=1e-6)
    assert hw.straight_length(stops[:1]) == 0
