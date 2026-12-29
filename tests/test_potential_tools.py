import numpy as np

from transitlos.stats import potential


def _cells(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    lnd = rng.normal(7, 1.2, n)
    los = np.clip(10 + 12 * (lnd - 7) + rng.normal(0, 6, n), 0, 100)
    return lnd, los, rng


def test_sample_dots_is_bounded_and_weights_back():
    lnd, los, rng = _cells()
    pop = np.full(len(lnd), 100.0)
    keep, w = potential.sample_dots(lnd, los, pop, np.zeros(len(lnd), int), rng.integers(0, 20, len(lnd)), np.arange(len(lnd)), rng, max_dots=500)
    assert len(keep) <= 500 and abs(w.sum() - pop.sum()) / pop.sum() < 0.05


def test_compare_curves_prefers_a_good_fit():
    lnd, los, _ = _cells()
    out = potential.compare_curves(lnd, los, np.ones(len(lnd)), None, "forward")
    assert out["log"]["r2"] > 0.4 and 0.9 < out["log"]["cover2_const"] <= 1
