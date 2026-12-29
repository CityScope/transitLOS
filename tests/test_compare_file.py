"""What a place offers for a comparison with another one, and the region a metropolitan area is named with."""
import json

from transitlos.map.ranking_tab import _metro_rows
from transitlos.web import page_data


def test_names_that_are_not_worldwide_are_marked(tmp_path):
    areas = {"metro": {"h3_cell": ["a", "b"], "population": [1, 2.123456], "level_of_service": [3, 4], "own": [1, 1], "elec_state_x_share": [1, 2], "acs_x_rate": [1, 2], "population_per_km2_buffer_3km": [5, 6]}}
    keep = {"population", "elec_state_x_share", "acs_x_rate", "population_per_km2_buffer_3km"}
    files = page_data.compare_file(tmp_path_with(tmp_path, "one"), areas, keep, {"one": "US", "two": "US", "three": "DE"})
    d = json.loads(files[0].read_text())
    assert files[0].name == "compare_metro.json" and "own" not in d and d["population"][1] == 2.123
    assert d["same_country"] == ["two"]
    assert d["not_worldwide"] == {"acs_x_rate": "country", "elec_state_x_share": "local"}


def tmp_path_with(root, name):
    (root / name / "results").mkdir(parents=True)
    return root / name


def test_metropolitan_area_is_named_with_the_state_of_most_people(tmp_path):
    f = tmp_path / "metro.json"
    f.write_text(json.dumps({"areas": {"M": "Metro"}, "muni": {"1": "M", "2": "M", "3": "M"}}))
    part = [{"id": i, "state": s, "w_population": w, "mean_population": 10.0, "median_population": 10.0} for i, s, w in (("1", "A", 10), ("2", "B", 90), ("3", "A", 30))]
    row = _metro_rows(part, ["population"], str(f))[0]
    assert row["state"] == "B" and row["states"] == ["A", "B"] and row["w_population"] == 130
