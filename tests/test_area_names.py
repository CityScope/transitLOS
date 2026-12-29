"""Names of the parts of a city: the place in the area, its municipality and the way to it from the centre."""
import json

import geopandas as gpd
import numpy as np
import shapely

from transitlos.web.area_names import describe, middle_cells, readable, write_places

PLACES = gpd.GeoDataFrame({"name": ["Hill", "Old Town", "Farm"], "kind": ["neighbourhood", "suburb", "hamlet"]}, geometry=gpd.points_from_xy([6000, 6100, 0], [0, 50, 9000]), crs=25830)
TOWNS = gpd.GeoDataFrame({"name": ["Region", "Port"], "level": ["6", "8"]}, geometry=[shapely.box(-50000, -50000, 50000, 50000), shapely.box(5000, -2000, 8000, 2000)], crs=25830)
XY = np.array([[5950.0, 0], [6050, 20], [6400, 0], [0, 8000], [100, 8000]])
OF, POP = np.array([0, 0, 0, 1, 1]), np.array([10.0, 10, 1, 5, 5])


def test_describe():
    assert describe(XY, POP, OF, 3, PLACES, TOWNS, (0.0, 0.0)) == ["Hill, Port · 6 km E", "Farm, Region · 8 km N", ""]


def test_middle_cells():
    assert middle_cells(XY, POP, OF, 3).tolist()[0] in (0, 1) and middle_cells(XY, POP, OF, 3)[2] == -1


def test_places_file(tmp_path):
    assert write_places(tmp_path / "p.json", PLACES, TOWNS, (0.0, 0.0)) == 3
    d = json.loads((tmp_path / "p.json").read_text())
    assert [d["towns"][k] for k in d["town"]] == ["Port", "Port", "Region"] and len(d["lon"]) == 3 and len(d["centre"]) == 2


def test_readable():
    assert readable({"name": "台北", "name:en": "Taipei"}) == "Taipei" and readable({"name": "Lirquén"}) == "Lirquén" and readable({}) is None
