import geopandas as gpd
import shapely

from transitlos.country.lines import cut


def test_cut_keeps_water_and_drops_other_countries():
    units = gpd.GeoSeries([shapely.box(0, 0, 1, 1), shapely.box(2, 0, 3, 1)], index=["a", "b"], crs=4326)   # water between them
    lines = gpd.GeoDataFrame({"route_id": ["r"]}, geometry=[shapely.LineString([(0.5, 0.5), (4, 0.5)])], crs=4326)
    got = cut(lines, units, shapely.box(3.5, 0, 5, 1))
    total = shapely.union_all([g.geometry.iloc[0] for g in got.values()])
    assert abs(total.length - 3.0) < 1e-9 and total.bounds[2] == 3.5
    assert sum(g.geometry.length.sum() for g in got.values()) == total.length
