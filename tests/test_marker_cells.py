"""The hexagon file of the potential view, and the density of people and workplaces."""
import gzip

import numpy as np
import pandas as pd

from transitlos.access.neighbourhood import POP_WORKPLACES, POP_WORKPLACES_COLUMNS, add_pop_workplaces_densities
from transitlos.map.build.stats_payload import density_field
from transitlos.web import marker_cells

CELLS = ["8a2a306638d7fff", "8a2a306638c7fff", "8a2a30663817fff"]


def test_the_file_holds_the_inhabited_hexagons(tmp_path):
    d = pd.DataFrame({"h3_cell": CELLS, "population": [10, 0, 5], "density": [1200.5, 3, 40]})
    f = tmp_path / "markers.bin.gz"
    assert marker_cells.write(f, d, ("density", "level_of_service")) == 2
    raw = gzip.decompress(f.read_bytes())
    assert np.frombuffer(raw, np.uint32, 1)[0] == 2 and len(raw) == 8 + 2 * 8 + 2 * 2 * 4
    assert [f"{x:x}" for x in np.frombuffer(raw, np.uint64, 2, 8)] == [CELLS[0], CELLS[2]]
    v = np.frombuffer(raw, np.float32, 4, 24)
    assert v.tolist() == [1200.0, 40.0, 0.0, 0.0]   # three figures; a missing column is 0


def test_density_of_people_and_workplaces():
    d = pd.DataFrame({"h3_cell": CELLS, POP_WORKPLACES: [100.0, 50.0, 0.0]})
    out = add_pop_workplaces_densities(d)
    assert set(POP_WORKPLACES_COLUMNS) <= set(out.columns) and (out[POP_WORKPLACES_COLUMNS[0]] > 0).all()
    assert add_pop_workplaces_densities(d.drop(columns=POP_WORKPLACES)).shape[1] == 1


def test_people_and_workplaces_win_over_people_where_the_map_has_both():
    rng = np.random.default_rng(2)
    b = np.exp(rng.normal(7, 1, 200))
    g = pd.DataFrame({"level_of_service": 20 * np.log(b), "population": 1.0, "population_per_km2_buffer_1km": b, "pop_workplaces_total_per_km2_buffer_1km": b * np.exp(rng.normal(0, 1, 200))})
    assert density_field(g) == "pop_workplaces_total_per_km2_buffer_1km"
    assert density_field(g.drop(columns="pop_workplaces_total_per_km2_buffer_1km")) == "population_per_km2_buffer_1km"


def test_the_areas_of_the_hexagons_come_with_them(tmp_path):
    import json

    import geopandas as gpd
    import h3
    import shapely

    d = pd.DataFrame({"h3_cell": CELLS, "population": [10, 1, 5], "density": 1.0})
    squares = [shapely.Point(h3.cell_to_latlng(c)[::-1]).buffer(1e-5) for c in CELLS[:2]]
    f = tmp_path / "markers.bin.gz"
    marker_cells.write(f, d, ("density",), {"tract": gpd.GeoDataFrame({"GEOID": ["b", "a"]}, geometry=squares, crs=4326)})
    raw = gzip.decompress(f.read_bytes())
    size = int(np.frombuffer(raw[-4:], np.uint32)[0])
    assert np.frombuffer(raw, np.uint32, 2)[1] == 1 and json.loads(raw[-4 - size:-4]) == [["tract", 2, ["a", "b"]]]
    assert np.frombuffer(raw, np.uint16, 3, 8 + 3 * 8 + 3 * 4).tolist() == [2, 1, 0]   # the third is in no area
