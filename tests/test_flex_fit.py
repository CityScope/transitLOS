"""Smoke and property tests of transitlos.flex.fit on synthetic data (torch needed; skipped otherwise)."""
import numpy as np
import pytest

torch = pytest.importorskip("torch")
from transitlos.flex import fit as tf  # noqa: E402


def synth(n_unit=300, cells=6, seed=0, groups=2):
    rng = np.random.default_rng(seed)
    parts = []
    for g in range(groups):
        nc = n_unit * cells
        cu = np.repeat(np.arange(n_unit), cells)
        pop = rng.uniform(20, 200, nc)
        has = rng.random(nc) < 0.7
        ic = np.nonzero(has)[0]
        mode = rng.integers(0, 3, len(ic))
        h = rng.uniform(3, 40, len(ic))
        v = rng.uniform(8, 40, len(ic))
        dd = rng.uniform(115, 1200, len(ic))
        d = tf.FitData(ic, mode, h, v, dd, cu, pop, np.zeros(n_unit), np.ones(n_unit), np.ones(n_unit), np.zeros(n_unit, int), rng.integers(0, 5, n_unit),
                       np.zeros((n_unit, 0)), [f"g{g}"], [])
        m = tf.ScoreModel(tf.ModelSpec(), 1, 0)
        with torch.no_grad():
            m.th_h.copy_(torch.tensor([np.log(8.0), 0.5]))
            m.alpha.fill_(-2.5)
            t = d.tensors("cpu")
            mu = torch.sigmoid(m.eta(t)).numpy()
        n = rng.integers(200, 800, n_unit)
        d.n = n.astype(float)
        d.y = rng.binomial(n, mu).astype(float)
        d.weight = n.astype(float)
        parts.append(d)
    return tf.FitData.concat(parts)


def test_fit_improves_over_null_and_modes_ordered():
    d = synth()
    res = tf.cv(d, tf.ModelSpec(), steps=300, starts=1)
    assert res.r2_mean > 0.05
    t = d.tensors("cpu")
    w = tf.group_weights(t, d.weight)
    m, _ = tf.fit_sequence(t, w, None, 0, tf.ModelSpec(), starts=1, steps=300)
    mf = torch.exp(m.lm())
    assert mf[0] <= mf[1] + 1e-6 <= mf[2] + 2e-6


def test_predict_intervals_contain_mean():
    d = synth(n_unit=150, groups=1)
    t = d.tensors("cpu")
    w = tf.group_weights(t, d.weight)
    m, _ = tf.fit_sequence(t, w, None, 0, tf.ModelSpec(), starts=1, steps=300)
    pr = tf.Predictor(m, d, np.zeros((d.n_unit, 0)))
    out = pr.predict(d, np.zeros((d.n_unit, 0)), n_draws=50)
    assert np.all(out["lo"] <= out["mean"] + 1e-9) and np.all(out["mean"] <= out["hi"] + 1e-9)
    better = pr.predict(tf.scale_service(d, headway=0.5), np.zeros((d.n_unit, 0)), n_draws=50)
    assert better["mean"].mean() >= out["mean"].mean() - 1e-9


def test_compare_specs_runs():
    d = synth(n_unit=120, groups=2)
    r = tf.compare_specs(d, {"a": tf.ModelSpec(), "b": tf.ModelSpec(headway="power")}, steps=150, starts=1, folds=3)
    assert {row["name"] for row in r["table"]} == {"a", "b"}
