"""Resolution of the native units of the map columns."""
import numpy as np

from transitlos.map.build.native_resolution import label_of, label_rows, match, people_label


def test_label_that_half_of_the_people_reach():
    assert people_label(np.array([3, 3, 0]), np.array([30.0, 30.0, 40.0])) == 3
    assert people_label(np.array([3, 1, 0]), np.array([20.0, 40.0, 40.0])) == 1
    assert people_label(np.array([3, 0]), np.array([np.nan, 0.0])) is None


def test_names_of_levels():
    labels = {"section": 3, "gemeinde": 0, "manzana": 3, "dissemination-area": 3}
    assert match("census section", labels) == 3 and match("municipality", labels) == 0 and match("block", labels) == 3
    assert label_of(["dissemination block"], labels) == 3      # inside a high unit
    assert label_of(["100m grid", "municipality"], labels) == 0   # the worst of two sources
    assert label_of(["precinct"], labels) is None and label_of([], labels) is None


def test_rows():
    rows = [{"native_levels": ["parish"]}, {"native_levels": ["polling place"]}]
    label_rows(rows, {"parish": 1})
    assert [r["resolution"] for r in rows] == ["low", ""]


def test_coarse_columns_leave_the_correlation():
    from transitlos.map.build.native_resolution import column_labels, fine_columns

    rows = [{"column": "usrc_muslim_share", "resolution": "very low", "native_levels": ["county"]}, {"column": "acs_owner_share", "resolution": "medium", "native_levels": ["tract"]},
            {"column": "zip_rent", "resolution": "", "native_levels": ["ZIP code"]}, {"column": "giniIndex", "resolution": "", "native_levels": []}]
    labels = column_labels(rows)
    assert fine_columns(["usrc_muslim_share", "usrc_congregations_share", "acs_owner_share", "acs_new_rate", "zip_rent", "giniIndex", "urban_share"], labels) == [
        "acs_owner_share", "acs_new_rate", "giniIndex", "urban_share"]
    assert fine_columns(["a"], None) == ["a"]
