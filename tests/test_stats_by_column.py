"""The Distribution and Correlation tabs can bin or correlate by any column with enough medium or high resolution values (default: the level of service)."""
import numpy as np
import pandas as pd

from transitlos.map.build.stats_payload import _usable_columns


def test_usable_columns_keep_columns_with_resolution_and_values():
    gdf = pd.DataFrame({"population": [10.0, 10.0, 10.0, 10.0], "a": [1.0, 2.0, 3.0, 4.0], "b": [1.0, np.nan, np.nan, np.nan], "c": [5.0, 5.0, 5.0, 5.0], "d": [1.0, 2.0, 3.0, 4.0]})
    resolution = {"d": np.array([1, 1, 3, 3.0])}   # label 1 = coarse: only the last two cells count (half of the people)
    assert _usable_columns(gdf, ["a", "b", "c", "d"], resolution) == ["a", "d"]   # b has too few values, c is constant
    resolution = {"d": np.array([1, 1, 1, 3.0])}
    assert "d" not in _usable_columns(gdf, ["a", "d"], resolution)


def test_stats_panel_has_the_column_selects():
    from transitlos.map.build import stats_panel

    from transitlos.map.build.templates import _template

    src = open(stats_panel.__file__).read() + _template("stats_panel_html.css.html")
    assert 'id="distBySelect"' in src and 'id="corTargetSelect"' in src
