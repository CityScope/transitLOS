"""The cap (equilibrium + tolerant extremes + diversity): basic properties and the synthetic 'scoring changed afterwards' study."""
import importlib.util
from pathlib import Path

import numpy as np

from transitlos.access import core
from transitlos.scoring import params as sc

_spec = importlib.util.spec_from_file_location("cap_synthetic", Path(__file__).resolve().parent.parent / "tools" / "cap_synthetic.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)


def test_cap_basic_properties():
    rng = np.random.default_rng(3)
    for _ in range(50):
        mode, h, v, d = S.make_group(rng, 40)
        q = sc.ptlos(d, mode, h, v)
        sel = core.select_items(mode, h, v, d, q, 8, S.AXES)
        assert 1 <= len(sel) <= 8 and len(set(sel)) == len(sel)
        assert sel[0] == int(np.argmax(q))                                   # the equilibrium is always first
        assert (core.select_items(mode, h, v, d, q, 8, S.AXES) == sel).all()  # deterministic


def test_cap_survives_axis_switched_off():
    r = S.run(K=10, n_max=250, n_groups=120, n_params=40, seed=5, quiet=True)
    assert r["scoring cap"].mean() < r["top-10 by default"].mean()
    assert r["scoring cap"].mean() < 0.15                                        # score points (0-100)


def test_nearest_is_always_kept_exactly():
    rng = np.random.default_rng(11)
    for _ in range(100):
        mode, h, v, d = S.make_group(rng, 60)
        q = sc.ptlos(d, mode, h, v)
        for cap in (2, 3, 5):
            sel = core.select_items(mode, h, v, d, q, cap, S.AXES)
            assert int(np.argmin(d)) in set(sel.tolist())


def test_speed_above_one_counts():
    """A speed score above 1 raises the stop score and the value of a cell (cap False)."""
    from transitlos.scoring import params as sp

    C = sp.Curve.from_function
    p = sp.ScoreParams(mrc=(0.5, 0.8, 1.0), p_shape=1.0, agg="product", headway_curve=C(lambda h: 1 / (1 + h / 10), 1.0, 1440.0, 512, "log"), speed_curve=C(lambda v: (v / 30) ** 0.5, 0.0, 200.0, 641),
                       walk_curve=C(lambda u: np.exp(-u), 0.0, 6.0, 601), cap=False)
    one = lambda x: np.array([x])   # noqa: E731
    a, b, c = (float(sp.stop_score(one(2), one(1.0), one(v), p)[0]) for v in (30.0, 45.0, 120.0))
    assert abs(float(sp.speed_score(30.0, p)) - 1) < 1e-3 and float(sp.speed_score(120.0, p)) > 1.9
    assert b / a > 1.2 and c / a > 1.9 and c > 1
    assert float(sp.ptlos(one(100.0), one(2), one(1.0), one(45.0), p)[0]) > 1.2 * float(sp.ptlos(one(100.0), one(2), one(1.0), one(30.0), p)[0])


def test_a_stop_is_never_worth_more_than_the_limit():
    """``stop_top`` holds before the walk, in numpy and in the C core."""
    rng = np.random.default_rng(2)
    n = 500
    mode, h, v, d = rng.integers(0, 3, n), rng.uniform(2, 60, n), rng.uniform(5, 90, n), rng.uniform(0, 1500, n)
    free, top = sc.ScoreParams(), sc.ScoreParams(stop_top=0.4)
    assert np.allclose(sc.stop_score(mode, h, v, top), np.minimum(sc.stop_score(mode, h, v, free), 0.4))
    for p in (free, top):
        assert np.allclose(core.ptlos_array(d, mode, h, v, p), sc.ptlos(d, mode, h, v, p), atol=1e-6)
