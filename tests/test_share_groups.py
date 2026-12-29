"""The groups of the survey areas behind the graphs of the transit share."""
import numpy as np
import pandas as pd

from transitlos.scoring import share_groups as G


def test_thirds_are_taken_inside_each_place():
    v = np.r_[np.arange(9.0), np.arange(9.0) * 1000, [1.0, 2.0], [np.nan]]
    of = G.thirds(v, ["a"] * 9 + ["b"] * 9 + ["few"] * 2 + ["a"])
    assert of.tolist() == [0, 0, 0, 1, 1, 1, 2, 2, 2] * 2 + [-1, -1, -1]


def test_equal_values_stay_in_one_group():
    assert G.thirds([0.0] * 8 + [1.0] * 4, ["a"] * 12).tolist() == [0] * 8 + [2] * 4


def test_no_group_is_made_from_the_transit_share():
    assert not [c for c in G.COLUMNS if ("commut" in c or "transit" in c) and c != "walk_commute_share"]


def test_means_need_half_of_the_people():
    t = G.area_means([0, 0, 1, 1], [3, 1, 1, 9], pd.DataFrame({"x": [1.0, 5.0, 2.0, np.nan]}), 3)["x"]
    assert t[0] == 2 and np.isnan(t[1]) and np.isnan(t[2])


def test_groupings():
    m = pd.DataFrame({G.DENSITY: np.linspace(100, 20000, 20), "renter_share": np.arange(20.0), "university_share": np.nan, "incomePerCapitaMean": [np.nan] * 10 + list(range(10)),
                      "statcan_incomeTotalMedianRecipients": list(range(10)) + [np.nan] * 10})
    by = {g["key"]: g for g in G.groupings(m, [30] * 15 + [13] * 4 + [np.nan], ["a"] * 10 + ["b"] * 10)}
    assert set(by) == {"settlement", "density", "income", "renters"}
    assert by["settlement"]["names"] == ["Urban centre", "Village"] and by["settlement"]["of"][-2:] == [1, -1]
    assert by["density"]["of"][0] == 0 and by["density"]["of"][-1] == 3
    assert min(by["income"]["of"]) == 0 and by["income"]["of"][:10] == by["income"]["of"][10:]


def test_a_factor_of_one_place():
    m = pd.DataFrame({"cbs_jewish_share": [np.nan] * 190 + list(range(10))})
    place = ["a"] * 190 + ["b"] * 10
    assert "jewish" not in {g["key"] for g in G.groupings(m, [30] * 200, place)}
    assert "jewish" in {g["key"] for g in G.groupings(m, [30] * 200, place, each=True)}
