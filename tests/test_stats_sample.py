"""stats_sample.sample_area: sums of counts kept, weighted means of rates kept, the rows are cells of the area."""
import numpy as np
import pytest

h3 = pytest.importorskip("h3")

from transitlos.web import stats_sample  # noqa: E402


def _area(n=2700, seed=1):
    rng = np.random.default_rng(seed)
    cells = list(h3.grid_disk(h3.latlng_to_cell(40.0, -3.7, 9), 30))[:n]
    n = len(cells)
    pop = rng.gamma(2.0, 200.0, n)
    share = rng.uniform(0, 1, n)
    los = 100 * np.clip(share + rng.normal(0, 0.1, n), 0, 1)
    return {"h3_cell": cells, "population": pop.round(2).tolist(), "area_m2": [1e5] * n, "owner_share": share.round(4).tolist(),
            "level_of_service": los.round(3).tolist(), "level_of_service_literature": (los * 0.5).round(3).tolist(), "equity_curve": {"x": [1]}}


def test_sample_keeps_sums_and_weighted_means():
    a = _area()
    rows, rep = stats_sample.sample_area(a, ["population", "area_m2"], rows=600)
    k = len(rows["h3_cell"])
    assert k < len(a["h3_cell"])
    assert sum(rows["population"]) == pytest.approx(sum(a["population"]), rel=1e-3)
    assert sum(rows["area_m2"]) == pytest.approx(sum(a["area_m2"]), rel=1e-3)
    w0, w1 = np.array(a["population"]), np.array(rows["population"])
    for col in ("owner_share", "level_of_service", "level_of_service_literature"):
        assert (w1 * np.array(rows[col])).sum() / w1.sum() == pytest.approx((w0 * np.array(a[col])).sum() / w0.sum(), abs=0.002 * max(1, np.abs(a[col]).max()))
    assert rows["equity_curve"] == a["equity_curve"]
    assert set(rows["h3_cell"]) <= set(a["h3_cell"]) and rep["error"] < 0.01
    value = dict(zip(a["h3_cell"], a["owner_share"]))
    assert all(value[c] == v for c, v in zip(rows["h3_cell"], rows["owner_share"]))   # a rate is the cell's own


def test_small_area_keeps_every_cell():
    a = _area(500)
    rows, _ = stats_sample.sample_area(a, ["population"])
    assert rows["h3_cell"] == a["h3_cell"] and rows["population"] == pytest.approx(a["population"], rel=1e-4)
