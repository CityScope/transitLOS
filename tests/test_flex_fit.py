"""Smoke and property tests of transitlos.flex.fit on synthetic data (torch needed; skipped otherwise)."""
import numpy as np
import pytest

torch = pytest.importorskip("torch")
from transitlos.flex import fit as tf  # noqa: E402


synth = tf.make_synthetic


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


def test_tail_curve_keeps_a_floor_and_is_one_at_reference():
    import torch

    from transitlos.flex.fit.curves import Family

    fam = Family("headway", "tail", 3.0, 2.0)
    raw = torch.tensor(fam.init(10.0))
    v = torch.exp(fam.log(torch.tensor([3.0, 10.0, 60.0, 600.0]), raw))
    assert abs(float(v[0]) - 1.0) < 1e-6 and v[1] > v[2] > v[3] and float(v[3]) > 0.05   # monotone, flat floor not zero


def test_level_ridge_and_bad_focus_fit_and_stability():
    from transitlos.flex import fit as tf

    d = tf.make_synthetic()
    spec = tf.ModelSpec(headway="tail", level_ridge=0.01, bad_focus=1.0)
    out = tf.stability(d, spec, starts=3, steps=120)
    assert len(out["loss"]) == 3 and out["distance"].shape == (3, 3) and out["max_distance"] >= 0
