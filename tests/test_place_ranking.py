"""The Ranking tab's table for the city science places: one row per place and area, the published and the predicted transit share, the offer, the investment inputs."""
import gzip
import json

import numpy as np

from transitlos.map.place_ranking import build_place_ranking, place_ranking_script


def _place(root, key, base_los, share, custom=None):
    rng = np.random.default_rng(len(key))
    n = 400
    los = np.clip(base_los + rng.normal(0, 10, n), 0, 100)
    area = {"level_of_service": los.tolist(), "population": rng.integers(50, 500, n).tolist(), "urbanization_smod": rng.choice([30, 23, 22, 21, 13, 12], n).tolist(),
            "workplaceJobs": rng.integers(0, 300, n).tolist(), "car_share": rng.random(n).tolist(), "total_area_m2": rng.integers(1, 9, n).tolist()}
    d = root / key
    (d / "results").mkdir(parents=True)
    (d / "scoring").mkdir()
    (d / "results" / "stats_data.json").write_text(json.dumps({"metro": area, "core": area}))
    (d / "results" / "modal_split.json").write_text(json.dumps({"metro": {"transit_share": share}}))
    cost = {"construction": {"real": 2e5, "price": 1e5, "income": 1e6}, "vehicle_capital": {"real": 20, "price": 10, "income": 100}}
    nc = {"year_factor": 300.0, "areas": {"metro": {"all": dict(offer=3e7, **cost)}}}
    if custom:
        nc["scenarios"] = {"custom": {"metro": custom}}
    (d / "results" / "network_costs.json").write_text(json.dumps(nc))
    (d / "scoring" / "share_link.json").write_text(json.dumps({"score_to_share": [0.05 + 0.4 * i / 100 for i in range(101)], "share_to_score": [0.0] + [min(1.0, k / 50) for k in range(1, 101)]}))


def test_rows(tmp_path):
    _place(tmp_path, "aaa", 60, 0.2)
    _place(tmp_path, "bbb", 30, 0.1, custom={"real": 5.0, "price": 4.0, "income": 40.0})
    out = tmp_path / "rank"
    build_place_ranking(str(out), [{"key": "aaa", "label": "A City"}, {"key": "bbb", "label": "B City"}], str(tmp_path), weight_cols=["workplaceJobs"], columns=["car_share", "total_area_m2"])
    t = json.loads((out / "ranking.json").read_text())
    assert set(t["levels"]) == {"metro", "core"} and [r["id"] for r in t["levels"]["metro"]] == ["aaa", "bbb"]   # each place once per area
    a, b = t["levels"]["metro"]
    assert a["mean_population"] > b["mean_population"] and a["transit_share"] == 0.2 and "transit_share" not in t["levels"]["core"][0]
    assert 0.05 < b["pred_share"] < a["pred_share"] < 0.45          # the better service predicts the larger share
    assert a["vkm"] == 3e7 / 300 and a["cap"] == 1e5 and a["mf"]["real"] == 2e6 and len(a["W"]) == 100 and len(a["sts"]) == 101
    assert "custom" not in a and b["custom"]["real"] == 5.0          # the user's scenario only where one was saved
    assert t["weights"] == ["population", "unweighted", "workplaceJobs"]
    cols = json.loads((out / "ranking_cols" / "columns.json").read_text())
    assert cols["columns"] == ["car_share", "total_area_m2"] and cols["relative"][0] and not cols["relative"][1]
    vals = json.loads(gzip.open(out / "ranking_cols" / "metro" / "1.json.gz", "rt").read())
    assert len(vals) == 2 and all(v is not None for v in vals)


def test_script_has_places_config():
    js = place_ranking_script("ranking")
    assert '"level0": "metro"' in js and "Public transport share goal" in js and "UN metro area" in js
