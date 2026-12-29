"""Lines side by side are one corridor and platforms of a station one station."""
import numpy as np
import pytest
import shapely

from transitlos.transit.service_modes import corridor, corridor_km, station_count

AREA = shapely.box(-1e5, -1e5, 1e5, 1e5)


def test_the_two_directions_of_a_line_count_once():
    out, back = shapely.linestrings([[0, 0], [10_000, 0]]), shapely.linestrings([[10_000, 8], [0, 8]])
    assert corridor_km(corridor([out, back], "metro"), AREA, "metro") == pytest.approx(10, rel=0.1)
    assert corridor_km(corridor([out, back], "metro"), shapely.box(0, -100, 5_000, 100), "metro") == pytest.approx(5, rel=0.1)


def test_other_streets_count_again():
    a, b = shapely.linestrings([[0, 0], [10_000, 0]]), shapely.linestrings([[0, 200], [10_000, 200]])
    assert corridor_km(corridor([a, b], "bus"), AREA, "bus") == pytest.approx(20, rel=0.02)


def test_platforms_of_a_station_count_once():
    p = shapely.points(np.array([[0, 0], [30, 10], [900, 0]]))
    assert station_count(p, AREA, "metro") == 2 and station_count(p, AREA, "bus") == 3


def test_extended_route_types_have_a_mode():
    """A local bus (704), a coach (200) or a high speed train (101) is not dropped; a ferry and an aeroplane are."""
    from transitlos.costs.params import GTFS_ROUTE_MODE as M

    assert [M.get(k) for k in (704, 715, 702, 200, 101, 109, 401, 906, 5)] == ["bus", "bus", "bus", "bus", "rail", "rail", "metro", "tram", "tram"]
    assert [M.get(k) for k in (4, 1000, 1102)] == [None] * 3
