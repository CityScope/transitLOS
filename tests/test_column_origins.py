"""Source and native level of computed columns."""
import pandas as pd

from transitlos.map.build.metadata import _column_metadata_rows
from transitlos.map.build.origins import Origins


def test_derived_columns_take_the_coarsest_parent():
    o = Origins(["population", "acs5_workers", "dhc_population", "gba_builtSurfacePopulation", "gba_population_per_km2_buffer_1km"],
                known={"elec_national_2024_*": ("Election office", "precinct")}, ratios={"x_share": ("acs5_workers", "dhc_population")})
    assert o.get("x_share")[1] == "block group"
    assert o.get("gba_population_per_km2_buffer_1km")[1] == "building"
    assert o.get("elec_national_2024_left_share") == ("Election office", "precinct")
    assert o.get("park_share")[1] == "OSM polygon"
    assert o.get("workplaces_share") is None and o.get("unknown") is None


def test_metadata_rows_carry_the_stated_origin():
    grid = pd.DataFrame({"population": [1.0, 2.0], "pop_density": [3.0, 4.0], "municipality_population": [3.0, 3.0]})
    rows = {r["column"]: r for r in _column_metadata_rows(grid, origins={"population": ("Census", "block")})}
    assert all(rows[c]["native_levels"] == ["block"] and rows[c]["source"] == "Census" for c in grid.columns)
