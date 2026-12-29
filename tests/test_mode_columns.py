import numpy as np
import pandas as pd

from transitlos.web import mode_columns as M


def test_page_columns_of_a_table_with_every_share():
    t = pd.DataFrame({"transit_commute_share": [0.2, 0.1], "motorized_commute_share": [0.3, 0.4], "active_commute_share": [0.5, 0.5], "walk_commute_share": [0.4, np.nan], "transit_over_motorized_share": [0.4, 0.2],
                      "transit_over_motorized_share_source": ["a", "b"], "population": [1, 2]})
    p = M.page_columns(t)
    assert set(p.columns) == {"transit_share", "transit_share_source", "walk_share", "active_share", "population"}
    assert p["transit_share"].tolist() == [0.4, 0.2]
    assert np.isnan(p["active_share"][0]) and p["active_share"][1] == 0.5      # only where walking is not known
    pd.testing.assert_frame_equal(M.page_columns(p), p)


def test_page_columns_works_the_share_out():
    t = pd.DataFrame({"transit_commute_share": [0.2, 0.0], "motorized_commute_share": [0.3, 0.0], "transit_share": [0.2, 0.0], "walk_commute_share": [0.5, 1.0], "active_commute_share": [0.5, 1.0]})
    p = M.page_columns(t)
    assert abs(p["transit_share"][0] - 0.4) < 1e-6 and np.isnan(p["transit_share"][1])
    assert "active_share" not in p and p["walk_share"].tolist() == [0.5, 1.0]


def test_put_units_weighs_by_people_and_motorized_trips():
    table = pd.DataFrame({"h3_cell": ["x", "y", "z"], "transit_commute_share": [9.0, 9.0, 9.0], "bike_commute_share": [0.1, 0.1, 0.1]})
    units = {"share_tc": np.array([0.5, 0.1]), "walk_share": np.array([0.5, 0.0]), "active_share": np.array([0.5, 0.0]), "motorized_part": np.array([0.5, 1.0])}
    out = M.put_units(table, np.array([0, 0, 1, -1]), np.array([0, 1, 1, 0]), np.array([100.0, 100.0, 5.0, 5.0]), units)
    assert "transit_commute_share" not in out and "bike_commute_share" in out
    np.testing.assert_allclose(out["transit_over_motorized_share"], [(50 * 0.5 + 100 * 0.1) / 150, 0.1, np.nan], rtol=1e-5)
    np.testing.assert_allclose(out["walk_commute_share"], [0.25, 0.0, np.nan], atol=1e-6)


def test_a_finer_cell_takes_its_parents_values():
    import h3

    c = h3.latlng_to_cell(40.4, -3.7, 10)
    row, k = M.from_parents([*h3.cell_to_children(c, 11), h3.latlng_to_cell(41, 2, 11)], np.array([int(c, 16)], np.uint64), 10)
    assert len(row) == 7 and set(k) == {0}
