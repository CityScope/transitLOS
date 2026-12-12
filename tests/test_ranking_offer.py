"""The US / Spain ranking table carries the vehicle-km of each state, county and place (the offer)."""
import gzip
import json

import numpy as np

from transitlos.map.ranking_tab import build_ranking_table


def test_rows_carry_vehicle_km(tmp_path):
    n = 40
    rng = np.random.default_rng(0)
    dens = rng.uniform(0, 5000, n).round(0).tolist()
    chunk = {"urbanization_smod": rng.choice([13, 21, 22, 23, 30], n).tolist(), "h3_cell": [f"c{i}" for i in range(n)], "level_of_service": rng.uniform(0, 100, n).round(1).tolist(), "population": rng.uniform(1, 50, n).tolist(),
             "county": [i % 2 for i in range(n)], "place": [i % 3 for i in range(n)]}
    with gzip.open(tmp_path / "aa.json.gz", "wt") as f:
        json.dump(chunk, f)
    index = {"states": [{"key": "aa", "name": "A State", "vkm": 900,
                         "counties": [{"id": "01001", "name": "One", "vkm": 600, "cap": 50.0, "veh": 5.0}, {"id": "01002", "name": "Two", "vkm": 0}],
                         "places": [{"id": "p1", "name": "P1", "vkm": 100}, {"id": "p2", "name": "P2"}, {"id": "p3", "name": "P3", "vkm": 5}]}]}
    (tmp_path / "index.json").write_text(json.dumps(index))
    out = json.load(open(build_ranking_table(str(tmp_path))))
    by = lambda lvl: {r["name"]: r.get("vkm") for r in out["levels"][lvl]} if "levels" in out else {r["name"]: r.get("vkm") for r in out[lvl]}
    assert by("state")["A State"] == 900
    assert by("county")["One"] == 600 and by("county")["Two"] is None     # a unit without service has no offer
    assert by("place")["P1"] == 100 and by("place")["P2"] is None


def test_units_with_a_network_carry_cost_and_class_histograms(tmp_path):
    test_rows_carry_vehicle_km(tmp_path)
    out = json.load(open(tmp_path / "ranking.json"))
    one = next(r for r in out["levels"]["county"] if r["name"] == "One")
    assert one["cap"] == 50.0 and one["veh"] == 5.0
    assert len(one["W"]) == 100 and len(one["S"]) == 100 and sum(one["W"]) > 0
    two = next(r for r in out["levels"]["county"] if r["name"] == "Two")
    assert "W" not in two                                          # no network: no investment to measure


def test_ranking_script_parses():
    import pytest

    pw = pytest.importorskip("playwright.sync_api")
    from transitlos.map import ranking_tab

    code = ranking_tab.RANKING_JS.replace("__RCFG__", "{}")
    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"chromium is not available: {e}")
        assert browser.new_page().evaluate("(c) => { new Function(c); return true; }", code)
        browser.close()
