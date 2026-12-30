"""The other forms of the score: a stop with a limit, and the service around within two distances."""
import numpy as np
import pytest

torch = pytest.importorskip("torch")

from transitlos.fit import evidence as E  # noqa: E402


def _options(cap=float("inf")):
    t = lambda x, d=torch.float32: torch.tensor(x, dtype=d, device=E.DEV)   # noqa: E731
    return E.Options(t([3.0, 30.0]), t([60.0, 15.0]), t([50.0, 50.0]), t([2, 0], torch.int64), t([0, 1], torch.int64), 2, cap)


CURVES = {"headway": {"kind": "pieces", "ref": 3.0, "edges": [], "e": [0.6]}, "walk": {"kind": "exp", "ref": 114.8, "scale": 600.0}, "speed": 1.0, "bus": 0.5}


def test_a_stop_is_worth_no_more_than_the_limit():
    free, capped = (_options(c).score(CURVES).cpu().numpy() for c in (float("inf"), 1.0))
    assert free[0] == pytest.approx(2, rel=1e-3) and capped[0] == pytest.approx(1, rel=1e-3) and capped[1] == pytest.approx(free[1])


def test_the_limit_holds_in_the_table_of_candidates():
    t = [E.Grid(_options(c), lambda s: s[None]).table(1.0, (1.0,)).cpu().numpy() for c in (float("inf"), 1.0)]
    assert t[0].max() == pytest.approx(2, rel=1e-3) and t[1].max() == pytest.approx(1, rel=1e-3)
    assert np.allclose(np.minimum(t[0][..., 1], 1), t[1][..., 1])


def test_two_distances_add_up():
    t = np.arange(12.0).reshape(3, 4)
    assert E.with_two(t, ((1, 0.5), (2, 2.0)), slice(None)) == pytest.approx(t[0] + 0.5 * t[1] + 2 * t[2])
