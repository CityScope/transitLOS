"""Trips that repeat a service: which ones count nowhere, and what is left out."""
from datetime import date

import polars as pl

from test_country_network_costs import _feed
from transitlos.transit import repeated_trips as R
from transitlos.transit.vehicle_km import active_trips


def _table(rows):
    return pl.DataFrame(rows, schema=["feed", "trip_id", "kept"], orient="row")


def test_a_trip_that_an_area_keeps_is_a_service(tmp_path):
    out = R.combine([_table([("a", "1", False), ("a", "2", False), ("b", "1", True)]), _table([("a", "2", True), ("a", "1", False)])])
    assert out.rows() == [("a", "1")]
    R.save(tmp_path, out)
    assert R.load(tmp_path) == {"a": frozenset({"1"})}
    assert R.load(tmp_path / "none") == {} and R.combine([]).is_empty()


def test_the_mark_of_a_cache_changes_with_the_trips():
    assert R.mark(()) == "" and R.mark({"a", "b"}) == R.mark(["b", "a"]) != R.mark({"a"})


def test_repeated_trips_do_not_run(tmp_path):
    assert active_trips(_feed(tmp_path / "f"), date(2026, 10, 28), {"t1"})["trip_id"].to_list() == ["t2"]


def test_a_route_goes_only_when_all_its_trips_are_repeated():
    trips = pl.DataFrame({"trip_id": ["1", "2", "3", "4"], "route_id": ["A", "A", "B", "C"]})
    assert R.repeated_routes(trips.filter(pl.col("trip_id") != "4"), trips, {"1", "3"}) == {"B"}
