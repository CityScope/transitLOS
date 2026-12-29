import geopandas as gpd
from shapely.geometry import box

from transitlos.transit.buffered_area import cells_inside, halo_of, prepare_area


def test_halo_grows_by_the_margin_and_is_clipped():
    unit = gpd.GeoDataFrame(geometry=[box(0, 40, 0.1, 40.1)], crs=4326)
    h = halo_of(unit, 10000, 3035)
    assert h.contains(unit.geometry.iloc[0]) and h.bounds[0] < -0.05
    clipped = halo_of(unit, 10000, 3035, clip=box(0, 40, 1, 41))
    assert clipped.bounds[0] >= 0 - 1e-9


def test_prepare_area_writes_unit_and_aoi(tmp_path):
    unit = gpd.GeoDataFrame(geometry=[box(0, 40, 0.1, 40.1)], crs=4326)
    area = prepare_area(tmp_path / "a", unit, 10000, 3035, [])   # margin = reach / 2
    assert (tmp_path / "a" / "county.gpkg").exists() and (tmp_path / "a" / "aoi.gpkg").exists() and not area.is_empty


def test_cells_inside_uses_cell_centres():
    import h3

    c_in, c_out = h3.latlng_to_cell(40.05, 0.05, 9), h3.latlng_to_cell(41.5, 0.05, 9)
    assert list(cells_inside([c_in, c_out], box(0, 40, 0.1, 40.1))) == [True, False]


def test_margin_is_half_the_reach():
    from transitlos.transit.buffered_area import buffer_for_reach

    assert buffer_for_reach(50000) == 25000 and buffer_for_reach(20000) == 10000
