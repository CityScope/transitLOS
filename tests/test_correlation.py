"""Which census variables go with the level of service beyond density."""
import numpy as np
import pytest

pytest.importorskip("scipy")
pytest.importorskip("sklearn")
from transitlos.stats import correlation  # noqa: E402


def city(n=4000, seed=0):
    rng = np.random.default_rng(seed)
    density = np.exp(rng.uniform(np.log(100), np.log(20000), n))
    poor = rng.normal(0, 1, n)
    noise = rng.normal(0, 1, n)
    los = 20 * (np.log(density) - 4.6) / 4.6 * 3 + 6 * poor + rng.normal(0, 4, n)
    groups = rng.integers(0, 20, n)
    return los, density, np.ones(n), {"poverty": poor, "noise": noise, "dead": np.zeros(n)}, groups


def test_the_real_driver_comes_first_and_noise_adds_nothing():
    los, d, w, v, g = city()
    out = correlation.correlation(los, d, w, v, g)
    names = [r["name"] for r in out["variables"]]
    assert names[0] == "poverty" and "dead" not in names
    top, noise = out["variables"][0], next(r for r in out["variables"] if r["name"] == "noise")
    assert top["gain"] > 0.05 > abs(noise["gain"])
    assert out["r2_top"] > out["r2_density"]
    assert top["slope"] > 3 and abs(noise["slope"]) < 1.0


def test_too_few_cells_or_groups_give_none():
    los, d, w, v, g = city(n=100)
    assert correlation.correlation(los, d, w, v, g) is None
    los, d, w, v, g = city()
    assert correlation.correlation(los, d, w, v, np.zeros(len(los), int)) is None


def test_spatial_groups_follow_h3_parents():
    h3 = pytest.importorskip("h3")
    cells = [h3.latlng_to_cell(42.0 + i * 0.02, -71.0 + j * 0.02, 8) for i in range(30) for j in range(30)]
    groups = correlation.spatial_groups(cells, min_groups=8)
    assert groups is not None and len(np.unique(groups)) >= 8


def test_a_variable_is_read_only_on_cells_of_medium_resolution_or_better():
    from geohierarchy import resolution as rs

    los, d, w, v, g = city()
    n = len(los)
    res = {"poverty": np.where(np.arange(n) % 2 == 0, rs.MEDIUM, rs.LOW).astype(np.int8), "noise": np.full(n, rs.LOW, np.int8)}
    out = correlation.correlation(los, d, w, v, g, resolution=res)
    names = [r["name"] for r in out["variables"]]
    assert "noise" not in names                                 # spread down from coarse polygons everywhere: not read at all
    pov = next(r for r in out["variables"] if r["name"] == "poverty")
    assert pov["n"] == n // 2 and pov["gain"] > 0.05           # the half of the cells that has medium resolution still shows the real driver
    assert out["min_resolution"] == rs.MEDIUM


def test_a_coefficient_that_changes_sign_across_the_area_is_read_locally():
    from pycensus.stats import varying  # noqa: F401

    rng = np.random.default_rng(3)
    n = 6000
    lon = np.concatenate([rng.normal(-3, 0.2, n // 2), rng.normal(100, 0.2, n // 2)])
    lat = rng.normal(40, 0.2, n)
    density = np.exp(rng.uniform(np.log(100), np.log(20000), n))
    x = rng.normal(0, 1, n)
    los = 10 * (np.log(density) - 6) + np.where(lon < 50, 6.0, -6.0) * x + rng.normal(0, 2, n)
    groups = (np.floor((lon + 10) / 0.4) * 1000 + np.floor(lat / 0.4)).astype(int)
    out = correlation.correlation(los, density, np.ones(n), {"x": x}, groups, lon=lon, lat=lat)
    row = out["variables"][0]
    assert row["local_gain"] > 0.1 and 0.3 < row["local_positive"] < 0.7     # one coefficient averages +6 and -6; the local reading finds both
    assert out["r2_top_local"] is not None and set(row["local_map"]) == {"lon", "lat", "influence"} and len(row["local_map"]["lon"]) > 10
    q = row["local_influence"]
    assert q[0] < 0 < q[2] and len(q) == 3                                     # the effect runs from negative to positive across the area


def test_coverage_counts_the_people_with_a_value_at_medium_resolution_or_better():
    los, d, w, v, g = city()
    n = len(los)
    rng = np.random.default_rng(1)
    w = rng.uniform(1, 3, n)
    poor = v["poverty"].copy()
    poor[: n // 10] = np.nan                                  # 10 % of the cells have no value
    res = np.where(np.arange(n) % 4 == 0, 1, 3)               # a quarter of the cells come from a low-resolution polygon
    out = correlation.correlation(los, d, w, {"poverty": poor, "noise": v["noise"]}, g, resolution={"poverty": res})
    r = {x["name"]: x for x in out["variables"]}
    total = w.sum()
    assert r["poverty"]["res_known"] and not r["noise"]["res_known"]
    assert r["poverty"]["cover"] == pytest.approx(w[np.isfinite(poor)].sum() / total, abs=1e-3)
    assert r["poverty"]["cover_ok"] == pytest.approx(w[np.isfinite(poor) & (res >= 2)].sum() / total, abs=1e-3)
    assert r["noise"]["cover"] == r["noise"]["cover_ok"] == 1.0   # no resolution label: every value counts


def test_variables_read_on_most_but_not_all_cells_are_still_combined_on_the_cells_they_share():
    los, d, w, v, g = city()
    rng = np.random.default_rng(3)
    res = np.full(len(los), 3.0)
    res[rng.random(len(los)) < 0.15] = 1.0      # 15 % of the cells took their value from a coarse polygon
    out = correlation.correlation(los, d, w, v, g, resolution={"poverty": res, "noise": res}, min_resolution=2)
    assert out["r2_top"] > out["r2_density"]      # combined on the 85 % of cells where all were read, with density alone judged on the same cells
