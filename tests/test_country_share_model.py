"""The scoring and share model of a country: curves, the relation between score and share, and the disks the fit sums over."""
import json

import h3
import numpy as np
import polars as pl
import pytest

from geohierarchy.h3_vector import cell_ids
from transitlos.country import share_model as M
from transitlos.scoring import params as sp

CURVES = {"headway": {"kind": "pieces", "ref": 3.0, "edges": [], "e": [0.6]}, "walk": {"kind": "lomax", "ref": 300.0, "scale": 430.0, "b": 2.2}, "speed": 0.4, "bus": 0.8, "part": 2, "surroundings": 0.3}
BAND = {"headway": [[3, 120], [1, 0.05], [1, 0.2]], "walk": [[0, 2000], [1, 0.01], [1, 0.1]], "speed": [0.4, 0.2, 0.6], "bus": [0.8, 0.7, 0.9]}
SCALES = [["density_1", 9.0, 1.0, 2.0, 10.5], ["density_8", 7.8, 1.2, 1.4, 9.7], ["ageMean", 44.0, 3.0, 31.0, 54.0]]
LINE = {"k": 0.8, "m": 0.25, "y0": 0.2, "level": 0.0, "tilt": 0.0, "near": 0.3, "disk": 8, "b": [0.1, 0.0, 0.2, 0.0, -0.3], "moved_line": [-0.2, 0.8]}
FIT = {"name": "test", "curves": CURVES, "band": BAND, "scales": SCALES, "fit": LINE, "literature": LINE}


@pytest.fixture()
def places(tmp_path):
    """Two towns 60 km apart, 200 cells of res 11 each."""
    cells = np.concatenate([list(h3.grid_disk(h3.latlng_to_cell(lat, -3.7, 11), 8))[:200] for lat in (40.4, 40.95)])
    ids = cell_ids(pl.Series(cells))
    town = np.repeat([0, 1], 200)
    pl.DataFrame({"id": ids, "own": True, "pop": np.ones(400), "ageMean": np.where(town == 0, 44.0, 50.0)}).write_parquet(tmp_path / "cells.parquet")
    return ids, town, np.ones(400), M.modifiers(FIT, tmp_path / "cells.parquet", ids)


def test_curves_fall_and_have_their_unit():
    p = M.params(FIT)
    h, v, d = np.array([3.0, 8, 15, 30, 60]), np.array([10.0, 20, M.V_ONE, 45, 90, 150]), np.array([50.0, 300, 600, 1200])
    H, V, W = sp.headway_score(h, p), sp.speed_score(v, p), sp.walk_decay(d, 1.0, 0, p)
    assert H[0] == pytest.approx(1, abs=0.02) and (np.diff(H) < 0).all()
    assert V[2] == pytest.approx(1, abs=0.01) and (np.diff(V) > 0).all()
    assert W[0] == pytest.approx(1, abs=1e-3) and (np.diff(W) < 0).all()
    q = sp.ScoreParams.from_json(json.dumps(M.preset(FIT)["params"]))
    assert q.mrc[0] < q.mrc[1] < q.mrc[2] == 1


def test_curves_are_those_of_the_fit():
    torch = pytest.importorskip("torch")
    from transitlos.fit import evidence as E

    h, v, d, m = [4.0, 9, 25, 100], [15.0, 40, 60, 30], [60.0, 400, 900, 200], [0, 1, 2, 0]
    T = lambda x, t=torch.float32: torch.as_tensor(x, dtype=t, device=E.DEV)   # noqa: E731
    want = E.Options(T(h), T(v), T(d), T(m, torch.int64), torch.arange(4, device=E.DEV), 4).score(CURVES)
    np.testing.assert_allclose(sp.ptlos(np.array(d), np.array(m), np.array(h), np.array(v), M.params(FIT)), want.cpu().numpy(), rtol=0.015)


def test_only_the_speed_scores_more_than_one():
    fit = {**FIT, "curves": {**CURVES, "scale": 1.3, "top": 0.78}}
    p, d, v = M.params(fit), np.array([0.0, 50, 300]), np.array([5.0, 12, 60, 150, 900])
    assert max(p.mrc) == 1 and p.stop_top == 1
    assert sp.headway_score(np.array([1.0, 3, 10]), p).max() <= 1.001 and sp.walk_decay(d, 1.0, 0, p).max() <= 1.001
    assert sp.speed_score(np.array([M.V_ONE]), p)[0] == pytest.approx(1, abs=0.01)
    assert sp.speed_score(v, p)[3] > 1.5 and sp.speed_score(v, p)[4] == sp.speed_score(v, p)[3]
    assert sp.ptlos(np.zeros(5), np.full(5, 2), np.full(5, 3.0), v, p).max() <= 1.001
    for x, w in ((15.0, 100.0), (30.0, 400.0)):      # the scale multiplies what a stop is worth, not its parts
        a, b = (sp.ptlos(np.array([w]), np.array([0]), np.array([20.0]), np.array([x]), M.params(f))[0] for f in (fit, FIT))
        assert a == pytest.approx(1.3 * b, rel=0.02)


def test_the_band_of_the_map_holds_the_curves():
    p, b = M.params(FIT), M.preset({**FIT, "curves": {**CURVES, "scale": 1.1}})["band"]
    x, lo, hi = np.array(b["speed"])
    y = sp.speed_score(np.maximum(x, 1.0), M.params({**FIT, "curves": {**CURVES, "scale": 1.1}}))
    assert (lo <= y + 0.02).all() and (y <= hi + 0.02).all() and b["mode"][0][0] < p.mrc[0] < b["mode"][1][0]


def test_the_share_rises_in_a_line_and_the_places_around_count(places):
    ids, town, pop, hexagons = places
    low, high = np.full(400, 0.2), np.where(town == 0, 0.4, 0.2)
    a, b = (M.share(FIT, "fit", ids, s, pop, *hexagons) for s in (low, high))
    assert ((a > 0) & (a < 1)).all() and (b[town == 0] > a[town == 0]).all()
    assert np.allclose(b[town == 1], a[town == 1])      # the other town is out of reach
    assert np.allclose(M.share(FIT, "fit", ids, np.zeros(400), pop, *hexagons), 0)      # nothing without service
    plain = {**FIT, "fit": {**LINE, "near": 0.0, "b": [0.0] * 5, "moved_line": [0.0, 0.0]}}
    np.testing.assert_allclose(M.share(plain, "fit", ids, high, pop, *hexagons), 0.8 * high)


def test_controls_never_go_further_than_the_survey(places):
    c8, X = places[3]
    assert (np.diff(c8.astype(float)) > 0).all() and X.shape == (len(c8), 5)
    low, high = ((SCALES[2][k] - 44) / 3 for k in (3, 4))
    assert X[:, 4].min() >= low and X[:, 4].max() <= high and X[:, 4].max() == pytest.approx(2.0)


def test_disks_are_those_of_h3(tmp_path):
    c8 = sorted({h3.cell_to_parent(c, 8) for c in h3.grid_disk(h3.latlng_to_cell(40.4, -3.7, 11), 60)})
    c11 = [h3.cell_to_center_child(c, 11) for c in c8]
    pl.DataFrame({"id": cell_ids(pl.Series(c11)), "place": "a", "unit": 0}).write_parquet(tmp_path / "cells.parquet")
    M.write_disks(tmp_path, (-3.7, 40.4), (1, 8))
    ids = np.sort(cell_ids(pl.Series(c8)))
    names = [h3.int_to_str(int(i)) for i in ids]
    order = np.load(tmp_path / f"order_{len(ids)}.npy")
    x = np.random.default_rng(0).random(len(ids))
    run = np.concatenate([[0], np.cumsum(x[order])])
    for k in (1, 8):
        first, last = np.load(tmp_path / f"disk_{k}_{len(ids)}.npy")
        got = (run[last] - run[first]).sum(1)
        want = [sum(x[i] for i in map(names.index, set(h3.grid_disk(n, k)) & set(names))) for n in names]
        assert np.allclose(got, want)


def test_a_place_without_service_has_no_use_whatever_its_density():
    from transitlos.scoring.share_link import DOWN, UP, limited

    level = np.array([0.0, 0.02, 0.11, 0.5])
    up, down = limited(np.full(4, 3.0), level, 0.22), limited(np.full(4, -3.0), level, 0.22)
    assert up[0] == 0 and 0 < up[1] < up[2] and up[2] == up[3] == UP and (down == -DOWN).all()
    assert limited(np.array([0.1]), np.array([0.3]), 0.22)[0] == pytest.approx(0.1)


def test_one_stop_of_two_feeds_is_grouped():
    """Rows of one stop id close by are one stop; the same id far away is another."""
    ids, lat = ["a", "a", "a", "b"], np.array([36.0, 36.0001, 37.0, 36.0])
    assert M.same_stops(ids, lat, np.zeros(4)) == [[0, 1]]
