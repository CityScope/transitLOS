"""The per-mode priority cap of cells: guaranteed picks, far limit, extras replacing refused far items."""
import numpy as np

from transitlos.access import core


def _run(mode, h, v, d, q, cap=15, **kw):
    cfg = core.Config(max_walk_m=20000.0, far_m=2000.0, **kw)
    return core.select_new_items(mode, h, v, d, q, cap, cfg)


def test_best_and_nearest_of_every_mode_are_kept():
    mode = [0, 0, 1, 1, 2, 2]
    d = [100, 5000, 300, 9000, 800, 15000]
    q = [0.2, 0.3, 0.4, 0.9, 0.5, 0.95]
    got = set(_run(mode, [10] * 6, [20] * 6, d, q, cap=4).tolist())
    assert {1, 3, 5} <= got            # best of each mode (all far here)
    assert {0, 2, 4} & got             # nearest or best-near of each mode comes next


def test_far_limit_and_extras():
    n = 40
    rng = np.random.default_rng(1)
    mode = rng.integers(0, 3, n); d = np.r_[np.full(30, 8000.0), np.full(10, 500.0)]
    q = rng.random(n); h = rng.uniform(5, 60, n); v = rng.uniform(10, 60, n)
    got = _run(mode, h, v, d, q, cap=15)
    assert len(got) <= 15
    assert (d[got] > 2000).sum() <= 6


def test_fewer_when_the_extras_run_out():
    mode = np.zeros(10, dtype=int); d = np.full(10, 9000.0)
    got = _run(mode, np.linspace(5, 60, 10), np.linspace(10, 50, 10), d, np.linspace(0.1, 0.9, 10), cap=15)
    assert (d[got] > 2000).sum() <= 6 and len(got) == 6


def test_no_far_limit_when_reach_is_not_beyond_far_m():
    n = 30
    mode = np.arange(n) % 3; d = np.full(n, 1800.0)
    cfg = core.Config(far_m=2000.0)   # reach 2 km, so nothing is far
    got = core.select_new_items(mode, np.linspace(5, 60, n), np.linspace(10, 50, n), d, np.linspace(0.1, 0.9, n), 15, cfg)
    assert len(got) == 15
    far = core.Config(max_walk_m=20000.0, far_m=1000.0)   # the same items are far here: limited to 6
    got = core.select_new_items(mode, np.linspace(5, 60, n), np.linspace(10, 50, n), d, np.linspace(0.1, 0.9, n), 15, far)
    assert len(got) == 6


def test_far_limit_can_be_deactivated_or_moved():
    n = 30
    mode = np.arange(n) % 3; d = np.full(n, 5000.0)
    args = (mode, np.linspace(5, 60, n), np.linspace(10, 50, n), d, np.linspace(0.1, 0.9, n), 15)
    assert len(core.select_new_items(*args, core.Config.us())) == 6                                            # the US setting: 2 km far distance
    assert len(core.select_new_items(*args, core.Config(max_walk_m=20000.0))) == 15                            # the default: no far distance
    assert len(core.select_new_items(*args, core.Config(max_walk_m=20000.0, far_m=6000.0))) == 15     # moved: they are near
