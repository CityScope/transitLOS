import numpy as np

from transitlos.stats import local_potential as lp


def _cells(n=4000, seed=0):
    rng = np.random.default_rng(seed)
    lon, lat = rng.uniform(0, 0.3, n), rng.uniform(0, 0.3, n)
    pred = rng.uniform(10, 60, n)
    return lon, lat, pred


def test_trend_recovers_a_shift_and_a_steeper_east():
    lon, lat, pred = _cells()
    u, v = (lon - lon.mean()) / lon.std(), (lat - lat.mean()) / lat.std()
    y = pred + 5 * u + (1 + 0.4 * u) * 0 + 0.3 * u * (pred - pred.mean()) + np.random.default_rng(1).normal(0, 1, len(pred))
    t = lp.fit_trend(pred, y, lon, lat)
    assert t is not None and len(t["c"]) == 6
    adj = lp.apply_trend(t, pred, lon, lat)
    assert np.mean((adj - y) ** 2) < 0.5 * np.mean((pred - y) ** 2)


def test_no_gain_when_the_curve_is_already_right():
    lon, lat, pred = _cells()
    y = pred + np.random.default_rng(2).normal(0, 1, len(pred))
    blocks = (np.floor(lon * 20) * 100 + np.floor(lat * 20)).astype(int)
    g = lp.heldout_gain(pred, y, lon, lat, None, blocks)
    assert g is not None and g["gain"] < lp.MIN_GAIN


def test_gain_where_the_curve_drifts_over_the_map():
    lon, lat, pred = _cells()
    y = pred + 8 * (lon - lon.mean()) / lon.std() + np.random.default_rng(3).normal(0, 1, len(pred))
    blocks = (np.floor(lon * 20) * 100 + np.floor(lat * 20)).astype(int)
    assert lp.heldout_gain(pred, y, lon, lat, None, blocks)["gain"] > lp.MIN_GAIN
