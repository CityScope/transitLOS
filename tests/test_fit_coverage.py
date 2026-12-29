import polars as pl

from transitlos.country.fit_data import gaps


def test_a_control_must_be_known_everywhere():
    t = pl.DataFrame({"id": range(6), "place": ["a", "a", "a", "b", "b", "b"], "own": [True] * 5 + [False], "pop": [1.0, 1, 1, 9, 1, 50], "lit": [0.0] * 6, "unit": [0] * 6,
                      "everywhere": [1.0] * 6, "one_place": [1.0, 1, 1, None, None, None], "nearly": [1.0, 1, 1, 1, None, None], "nan": [1.0, 1, 1, float("nan"), 1, 1]})
    assert gaps(t) == ["one_place", "nan"]
