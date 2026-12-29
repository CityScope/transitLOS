"""The scale of the level of service (mean level = mean share / 0.9) changes no transit share."""
import numpy as np
import pytest

from transitlos.country import share_model


def test_rescaled_relation_gives_the_same_shares():
    pytest.importorskip("torch")
    from transitlos.fit import national

    m = {"k": 1.1, "m": 0.2, "y0": 0.22, "level": 0.01, "tilt": -0.1, "near": 0.5, "disk": 8, "moved_line": [-0.3, 1.2], "b": [0.1]}
    k = m["k"] / national.TOP
    new = national.rescaled(m, k)
    assert new["k"] == pytest.approx(national.TOP)
    own, near, moved = np.array([0.1, 0.2, 0.4]), np.array([0.15, 0.2, 0.3]), np.array([0.2, 0.0, -0.4])
    (add, odds, times), (add2, odds2, times2) = share_model.around(m, moved, own, near), share_model.around(new, moved, own * k, near * k)
    np.testing.assert_allclose(m["k"] * (own + add), new["k"] * (own * k + add2))
    np.testing.assert_allclose(odds, odds2)
    np.testing.assert_allclose(times, times2)


CURVES = {"headway": {"kind": "pieces", "ref": 3.0, "edges": [], "e": [0.5]}, "walk": {"kind": "exp", "ref": 114.8, "scale": 900.0}, "speed": 0.31, "bus": 0.77}


@pytest.mark.parametrize("scale", [1.0, 1.04, 1.3])
def test_scale_goes_to_speed_and_then_to_the_modes(scale):
    from transitlos.scoring import params as sp

    one, two = (share_model.params({"curves": {**CURVES, "scale": s}}) for s in (1.0, scale))
    mode, h, v = np.array([0, 1, 2]), np.array([5.0, 10.0, 30.0]), np.array([12.0, 25.0, 60.0])
    np.testing.assert_allclose(sp.stop_score(mode, h, v, two), scale * np.asarray(sp.stop_score(mode, h, v, one)), rtol=1e-3)
    ref = share_model.specs({"curves": {**CURVES, "scale": scale}})["speed"]["ref"]
    assert 25 <= ref <= 30 and (two.mrc[2] == 1 or ref == 25)
    assert max(two.headway_curve.y) <= 1 and max(two.walk_curve.y) <= 1
