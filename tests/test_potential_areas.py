"""The areas of a country's map the development potential marks as a whole."""
import numpy as np
import pandas as pd

from transitlos.country import potential_areas


def test_an_area_is_marked_from_a_tenth_of_its_people():
    people = np.array([90.0, 10, 95, 5, 50, 50, 100])
    flags = np.array([None, "more_transit", None, "more_transit", "more_housing", "more_transit", "more_housing"], object)
    factor = np.array([1, 1, 1, 1, 3.0, 1, 1.05])
    out = potential_areas.marked(people, flags, factor, pd.Series(["a", "a", "b", "b", "c", "c", "d"]))
    assert out == {"transit": ["a"], "housing": ["c"]}   # b: 5 % of the people; c: housing adds 100 %, more than the half without transit; d: 5 % more


def test_rows_point_to_their_areas():
    import h3

    c8 = h3.latlng_to_cell(40.4, -3.7, 8)
    other = h3.latlng_to_cell(41.4, 2.1, 8)
    hexes = pd.DataFrame({"h3_cell": [c8], "area_0": ["Madrid"], "area_1": ["28"], "area_2": ["28079"]})
    out = potential_areas.rows_of(pd.DataFrame({"h3_cell": [h3.cell_to_center_child(c8, 10), other]}), hexes, ("region", "province", "municipality"))
    assert out["municipality"] == {"ids": ["28079"], "of": [0, -1]} and out["region"]["ids"] == ["Madrid"]
