"""Stations and buildings of the survey year."""
import geopandas as gpd
import h3
import numpy as np
import polars as pl
from shapely.geometry import Point, box

from transitlos.access.items import profile_table
from transitlos.fit import survey_year as sy

LAT, LON = np.array([40.40, 40.42, 40.44, 40.46]), np.full(4, -3.70)


def tables():
    """A metro station of 2019, an old one, an undated one, and a railway station of 2020 beside the old metro station."""
    from pygeofeatures.transport.stations.table import station_table
    rows = [dict(name=n, mode=m, start_date=d, end_date=None, bound=None, geometry=Point(-3.70, y), source="test", source_id=n, disused=False)
            for n, m, d, y in (("a", "metro", "2019-05", 40.40), ("b", "metro", "1990", 40.42), ("c", "metro", None, 40.44), ("d", "rail", "2020", 40.42), ("e", "rail", "2021", 40.46))]
    return [station_table(rows, (-4, 40, -3, 41))]


def test_years():
    assert sy.survey_years(["2018", "2013-05", "", None, "x"]).tolist() == [2018, 2013, 0, 0, 0]


def test_only_what_surely_opened_later_goes():
    mode = np.array([[2, 0], [2, -1], [2, -1], [2, -1]])
    o = sy.station_openings(LAT, LON, mode, stations=tables())
    assert sy.opened_later(o, 2018)["stop"].to_list() == [0, 3]
    assert sy.opened_later(o, 2019)["stop"].to_list() == [3]
    assert sy.opened_later(o, 2025)["stop"].to_list() == []


def test_items_of_each_year():
    mode = np.array([[2, 0], [2, -1], [2, -1], [2, -1]])
    o = sy.station_openings(LAT, LON, mode, stations=tables())
    options = profile_table(mode, np.full((4, 2), 10.0), np.full((4, 2), 20.0))
    cells = [h3.latlng_to_cell(40.40, -3.70, 11), h3.latlng_to_cell(40.401, -3.70, 11)]
    stops = pl.DataFrame({"h3": cells, "stop_0": pl.Series([0, 0], dtype=pl.Int32), "dist_0": pl.Series([10.0, 100.0], dtype=pl.Float32)}).lazy()
    t = sy.items_at(options, o, stops, cells, np.array([2018, 0]))
    assert t.filter(pl.col("cell") == 0)["mode"].to_list() == [0]
    assert sorted(t.filter(pl.col("cell") == 1)["mode"].to_list()) == [0, 2]


def test_people_in_later_buildings_go():
    cells = [h3.latlng_to_cell(40.40, -3.70, 11), h3.latlng_to_cell(40.42, -3.70, 11), h3.latlng_to_cell(40.44, -3.70, 11)]
    at = [h3.cell_to_latlng(c) for c in (cells[0], cells[0], cells[1])]
    b = gpd.GeoDataFrame({"year_built": [2000, 2020, 2020], "built_area_m2": [100.0, 300.0, 50.0]}, geometry=[box(x, y, x + 1e-6, y + 1e-6) for y, x in at], crs=4326)
    assert np.allclose(sy.existing_people(cells, np.array([40.0, 10.0, 5.0]), np.array([2018, 0, 2018]), b), [10, 10, 5])
