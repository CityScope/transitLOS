"""Cells without people: drawn with a level of service, in no table."""
from types import SimpleNamespace

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import shapely
from geohierarchy.h3_vector import cell_ids

from transitlos.access.land_cells import LandCells
from transitlos.country import empty_cells as E


def _spec(tmp_path):
    middle = h3.latlng_to_cell(40.4, -3.7, 11)
    near = sorted(h3.grid_disk(middle, 2))
    (tmp_path / "scoring").mkdir()
    area = shapely.Point(-3.7, 40.4).buffer(0.1)
    spec = SimpleNamespace(unit=lambda c: tmp_path, downloads=lambda c: tmp_path, polygons=lambda: gpd.GeoDataFrame({"geometry": [area]}, index=["01"], crs=4326))
    pd.DataFrame({"h3_cell": [middle], "population": [5.0]}).to_parquet(tmp_path / "h3_res11.parquet")
    pd.DataFrame({"h3": near[:10], "los": np.arange(10.0)}).to_parquet(tmp_path / "scoring" / "scores_default.parquet")
    limit = LandCells(cell_ids([middle]), [], [], cell_ids([*near, h3.latlng_to_cell(42.0, -3.7, 11)]))
    return spec, middle, near, limit


def test_only_the_cells_of_the_unit_without_a_table_are_scored(tmp_path):
    spec, middle, near, limit = _spec(tmp_path)
    assert E.score(spec, "01") == 0                       # before the walking step
    assert E.write_shown(spec, "01", limit) == len(near)
    assert E.score(spec, "01", lambda c: np.full(len(c), 50.0)) == len(near) - 1
    t = E.rows(spec, "01", 11, [middle]).set_index("h3_cell")
    assert middle not in t.index and len(t) == len(near) - 1
    for i, c in enumerate(near):
        if c != middle:
            assert tuple(t.loc[c]) == ((50.0, float(i)) if i < 10 else (0.0, 0.0))


def test_a_coarser_cell_has_the_mean_of_its_empty_cells(tmp_path):
    spec, middle, near, limit = _spec(tmp_path)
    E.write_shown(spec, "01", limit)
    E.score(spec, "01")
    t = E.rows(spec, "01", 9, []).set_index("h3_cell")
    known = {c: float(i) if i < 10 else 0.0 for i, c in enumerate(near) if c != middle}
    for c, v in t["level_of_service"].items():
        assert v == np.float32(np.mean([x for k, x in known.items() if h3.cell_to_parent(k, 9) == c]))
    assert E.rows(spec, "01", 9, t.index).empty


def test_added_to_a_hexagon_level() -> None:
    """The empty hexagons follow the level's own, once each, with an outline and no other value."""
    import geopandas as gpd
    import h3
    from geohierarchy.h3_vector import cell_ids
    from transitlos.map import empty_cells

    ring = sorted(h3.grid_disk(h3.latlng_to_cell(42.5, 1.5, 11), 1))
    level = gpd.GeoDataFrame({"h3_cell": ring[:2], "level_of_service": [10.0, 20.0], "people": [3.0, 4.0]}, geometry=empty_cells.outlines(ring[:2]), crs=4326)
    empty = pd.DataFrame({"cell": cell_ids(pd.Series(ring[1:])), "level_of_service": 5.0, "level_of_service_literature": 6.0})
    out = empty_cells.add(level, empty, 11)
    assert sorted(out["h3_cell"]) == ring and list(out.columns) == list(level.columns)
    assert out["people"].isna().sum() == len(ring) - 2 and out.geometry.is_valid.all()
    assert empty_cells.add(level, None, 11) is level
