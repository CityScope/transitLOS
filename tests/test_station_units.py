"""Units of the station table."""
import geopandas as gpd
import shapely

from transitlos.access.station_table import with_edges


def test_gap_and_coast_belong_to_one_unit():
    flat = gpd.GeoSeries({"a": shapely.box(0, 0, 1000, 1000), "b": shapely.box(1100, 0, 2000, 1000)}, crs=3035)
    grown = with_edges(flat.set_crs(3035).to_crs(4326), 300).to_crs(3035)
    owners = lambda x, y: [k for k, p in grown.items() if p.covers(shapely.Point(x, y))]   # noqa: E731
    assert len(owners(1050, 500)) == 1 and owners(500, -200) == ["a"] and owners(1500, 1200) == ["b"]
    assert owners(500, -400) == [] and owners(500, 500) == ["a"] and owners(1500, 500) == ["b"]
