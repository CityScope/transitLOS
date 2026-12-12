import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn"); pytest.importorskip("scipy")
from transitlos.stats import service_features, share_skill, stability


def test_stability_distance_and_spread():
    a = stability.curve_vector({"h": {"5": 2.0, "10": 1.0, "20": 0.5}}, {"h": "10"})
    assert stability.curve_distance(a, a) == 0
    s = stability.start_spread(np.array([1.0, 1.0005, 1.2]), np.array([a, a * 1.01, a * 2]))
    assert s["near_best"] == 2 and s["max_distance"] > s["max_distance_near_best"] > 0


def test_place_summary_size_bins():
    p = pd.DataFrame({"n_units": [5000, 8000, 30000, 40000], "distance_to_national": [2., 1.5, .2, .1], "gain_fit_alone": [.04, .03, .01, .005], "own_spread": [1., .5, .01, .01]})
    t = stability.place_summary(p)
    assert t.median_distance.iloc[0] > t.median_distance.iloc[1] and t.attrs["size_gain_spearman"] < -0.5


def test_class_reports():
    rng = np.random.default_rng(0); n = np.full(400, 500.); p = rng.uniform(.01, .05, 400); k = rng.binomial(500, p).astype(float)
    r = share_skill.low_share_report(k, n, p, np.ones(400), np.zeros(400))
    assert 0.8 < r.calibration.iloc[0] < 1.2
    c = share_skill.class_report(k / n, p, n, np.where(p > .03, "rail", "bad"))
    assert set(c["class"]) == {"all", "rail", "bad"}


def test_service_features_roundtrip(tmp_path):
    pytest.importorskip("duckdb")
    items = pd.DataFrame({"cell": [1, 1, 2], "station": ["a", "b", "a"], "mode": [0, 2, 0], "headway_min": [10., 5., 20.], "speed_kmh": [15., 40., 15.], "walk_m": [300., 600., 700.]})
    items.to_parquet(tmp_path / "items.parquet")
    pd.DataFrame({"cell": [1, 2], "bg_geoid": ["x", "x"], "share": [.5, .5]}).to_parquet(tmp_path / "cu.parquet")
    u = service_features.unit_features(service_features.cell_features(str(tmp_path / "items.parquet")), str(tmp_path / "cu.parquet"))
    assert u.loc[0, "bus_st800"] == pytest.approx(1.0) and u.loc[0, "rail_best_headway"] == pytest.approx(5.0)


def test_share_models_ablation():
    pytest.importorskip("lightgbm")
    from transitlos.scoring import share_models
    rng = np.random.default_rng(0); n = 1500; g = rng.integers(0, 15, n); a = rng.normal(size=n)
    X = pd.DataFrame({"service": a, "noise": rng.normal(size=n)}); share = 1 / (1 + np.exp(-(a - 2))) + 0.0
    ab = share_models.block_ablation(X, share, np.full(n, 100.), g, {"service": ["service"], "noise": ["noise"]}, params=dict(share_models.PARAMS, n_estimators=60, n_jobs=2))
    assert ab.iloc[0].dropped == "service" and ab.attrs["r2_full"] > 0.8
