"""Two runs of the stop table are equal, and import order does not matter."""
import subprocess
import sys
from datetime import date

import polars as pl
import pytest

from transitlos.transit.stop_routes import _own_mode


def test_own_route_is_the_lowest_id_of_the_highest_mode():
    rows = [("s", "b2", 2), ("s", "r9", 0), ("s", "r1", 0), ("t", "x", 2), ("t", "a", 2)]
    table = pl.DataFrame(rows, schema=["stop_id", "route_id", "_priority"], orient="row").with_columns(route_type=3)
    for frame in (table, table.reverse()):
        out = _own_mode(frame).sort("stop_id")
        assert out["own_route_id"].to_list() == ["r1", "a"]


def test_route_of_a_combined_headway_is_the_lowest_id():
    stops = pytest.importorskip("transitlos.transit.stops")

    class FakeFeed:
        def get_headway_at_stops(self, **kwargs):
            return pl.DataFrame({"stop_id": ["s", "s"], "route_id": ["L2", "L1"], "direction_id": [0, 0], "headway": [5.0, 9.0]})

    combined = pl.DataFrame({"stop_id": ["s"], "route_id": ["L2"], "direction_id": [0], "headway": [3.2]})
    day = date(2026, 3, 4)
    for how, expected in (("add", "L1"), ("best", "L2")):
        out = stops._lowest_route_id(combined, FakeFeed(), day, None, None, None, "stop_id", how)
        assert out["route_id"].to_list() == [expected]


@pytest.mark.parametrize("module", ["transitlos.access.distance_matrix", "transitlos.scoring"])
def test_either_module_can_be_imported_first(module):
    code = f"import {module}; from transitlos.scoring import ceil_to_grid; import transitlos.access.distance_matrix"
    subprocess.run([sys.executable, "-c", code], check=True)
