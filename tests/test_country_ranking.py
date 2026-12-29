"""The observed share of the ranking: enough of the place covered, and never the value of a larger area."""
import pandas as pd
import pytest

from transitlos.country import ranking as ranking_shares

CELLS = pd.DataFrame({"unit": ["a", "a", "b", "c", "d"], "share": [0.2, 0.2, 0.4, float("nan"), 0.1], "commute": [False, False, False, False, True], "pop": [60.0, 40.0, 100.0, 300.0, 50.0]})


def test_people_weighted_mean_of_a_covered_place():
    r = ranking_shares.observed(CELLS, pd.Series(["X", "X", "X", "Y", "Z"]))
    assert r["X"][0] == pytest.approx(0.3) and not r["X"][1]
    assert "Y" not in r          # no survey
    assert r["Z"] == (pytest.approx(0.1), True)     # commuting only: marked


def test_the_value_of_a_city_is_not_given_to_its_parts():
    cells = pd.DataFrame({"unit": ["a"] * 3, "share": [0.2] * 3, "commute": [False] * 3, "pop": [30.0, 30.0, 40.0]})
    assert ranking_shares.observed(cells, pd.Series(["p", "q", "r"])) == {}


def test_too_little_covered():
    cells = pd.DataFrame({"unit": ["a", "b"], "share": [0.2, float("nan")], "commute": [False, False], "pop": [50.0, 50.0]})
    assert ranking_shares.observed(cells, pd.Series(["p", "p"])) == {}


def test_a_new_build_does_not_keep_the_ranking_of_the_last_one(tmp_path):
    from transitlos.country.chunks import clear_ranking

    (tmp_path / "ranking_cols" / "state").mkdir(parents=True)
    for name in ("ranking.json", "ranking_top.json", "ranking_cols/columns.json", "index.json"):
        (tmp_path / name).write_text("{}")
    clear_ranking(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["index.json"]
    clear_ranking(tmp_path)     # nothing to delete the first time
