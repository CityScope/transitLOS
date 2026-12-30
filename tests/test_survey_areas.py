"""The files of the survey areas of the card of a place."""
import json

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import shapely

from transitlos.web import survey_areas


def test_nested_overlapping_and_tiny(tmp_path):
    big, small = shapely.box(0, 40, 0.04, 40.04), shapely.box(0.01, 40.01, 0.02, 40.02)
    tiny = shapely.box(0.1, 40.1, 0.10001, 40.10001)
    big = shapely.GeometryCollection([big, shapely.LineString([(0, 40), (1, 41)])])
    areas = gpd.GeoDataFrame({"level": ["District", "Neighborhood", "Parish"], "share": [0.2, 0.3, 0.4], "walk": [0.5, np.nan, np.nan]}, geometry=[big, small, tiny], crs=4326)
    inside = [h3.str_to_int(h3.latlng_to_cell(lat, lon, 11)) for lat, lon in ((40.015, 0.015), (40.03, 0.03), (40.035, 0.03))]
    cells = pd.DataFrame({"h3": np.array(inside, np.uint64), "pop": [1.0, 1.0, 3.0], "Fit": [80.0, 10.0, 30.0], "walk_share": [0.1, 0.2, 0.2]})
    assert survey_areas.write(tmp_path, areas, cells, ["Fit"]) == 3
    folder = tmp_path / survey_areas.FOLDER
    index = json.loads((folder / "index.json").read_text())
    rows, found = {}, {}
    for block in index:
        d = json.loads((folder / f"{block}.json").read_text())
        rows.update(d["areas"])
        for i, c in d["cells"].items():
            assert all(h3.cell_to_parent(x, survey_areas.BLOCK) == block for x in c)
            found.setdefault(i, set()).update(h3.uncompact_cells(c, survey_areas.RES))
    assert rows["1"][6] == {"Fit": 80.0} and rows["0"][6] == {"Fit": 25.0}
    assert rows["1"][3:5] == [0.1, "walk"] and rows["0"][3] == 0.5
    assert not found["0"] & found["1"] and len(found["2"]) == 1
    assert [len(found[i]) for i in "012"] == [rows[i][5] for i in "012"]
