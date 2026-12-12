"""Vehicle km, hours, route km and stops per mode of a GTFS feed inside an area (the inputs of the network costs)."""
import datetime

import geopandas as gpd
import pyproj
import pytest
import shapely

pytest.importorskip("pyGTFSHandler")
from pyGTFSHandler.plots.example_notebooks import write_shape_test_feed  # noqa: E402

from transitlos.service_modes import service_by_mode  # noqa: E402
from transitlos.vehicle_km import metric_crs_for  # noqa: E402


def test_bus_feed_gives_every_input(tmp_path):
    feed = write_shape_test_feed(tmp_path / "y")                      # four bus trips (route_type 3) around Madrid
    crs = metric_crs_for(-3.7, 40.0)
    to_metric = pyproj.Transformer.from_crs(4326, crs, always_xy=True)
    area = gpd.GeoSeries([shapely.box(-3.8, 39.9, -3.6, 40.1)], crs=4326).to_crs(crs)
    out = service_by_mode(feed, datetime.date(2026, 8, 3), area, to_metric)
    assert set(out) == {"bus"}
    b = out["bus"]
    assert b["vehicle_km"][0] > 0 and b["vehicle_hours"][0] > 0 and b["route_km"][0] > 0
    assert b["stops"][0] == 6                                          # S1 to S6
    assert 3 < b["vehicle_km"][0] / b["vehicle_hours"][0] < 200        # a commercial speed in km/h
