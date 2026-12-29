import json
from pathlib import Path

import numpy as np
import pytest

from transitlos.scoring import share_fit as F
from transitlos.scoring import share_link as L


def city(n=60, seed=1, base=0.2):
    """``n`` areas of four cells: the share is a line of the level of service with a base, moved by the density."""
    rng = np.random.default_rng(seed)
    S = np.clip(np.repeat(rng.uniform(0.02, 0.6, n), 4) + rng.normal(0, 0.05, 4 * n), 0, 1)
    unit, z = np.repeat(np.arange(n), 4), rng.normal(0, 1, n)
    us = S.reshape(n, 4).mean(1)
    obs = np.clip(0.05 + 0.6 * us + 0.03 * z, 0.01, 0.9)
    return S, F.CityData(unit, np.ones(4 * n), obs, np.ones(n), F.neighbours(rng.uniform(0, 0.2, n), rng.uniform(40, 40.2, n), 7.0), 0.2, base, {"density": 0.25 * z})


def test_the_line_goes_through_the_means_and_modifiers_leave_it():
    S, c = city()
    los, dens = F.relate(S, c, "los"), F.relate(S, c, "density")
    us = S.reshape(-1, 4).mean(1)
    i, j = c.near
    us = us + 0.2 * np.bincount(i, us[j]) / np.bincount(i)
    for r in (los, dens):
        assert r["pred"].mean() == pytest.approx(c.obs.mean(), abs=1e-6)
        assert np.polyfit(us, r["pred"], 1)[0] * 1.2 == pytest.approx(los["slope"], rel=1e-3)
    assert dens["slope"] == los["slope"] and 0.3 < los["slope"] < 0.8 and los["base"] > 0.01
    assert dens["r2"] > los["r2"] > 0.5


def test_a_place_without_a_base_has_no_share_without_service():
    S, c = city(base=0.0)
    r = F.relate(S, c, "los")
    assert r["base"] == 0 and F.relate(0 * S + 1e-12, c, "los")["base"] == 0
    assert city()[1].base * city()[1].obs.mean() == pytest.approx(F.relate(*city(), "los")["base"])


def test_shifts_give_the_predictions_back():
    S, c = city()
    r = F.relate(S, c, "density")
    p = L.share_of(100 * S, r, F.shifts(S, c, r)[c.unit])
    np.testing.assert_allclose(p.reshape(-1, 4).mean(1), r["pred"], atol=1e-6)


def test_the_relation_is_that_of_the_fit():
    torch = pytest.importorskip("torch")
    from transitlos.fit.relation import Relation

    S, c = city()
    T = lambda x, t=torch.float32: torch.as_tensor(np.asarray(x), dtype=t)   # noqa: E731
    rel = Relation(T(c.unit, torch.int64), T(c.pop), len(c.obs), torch.zeros(len(c.obs), dtype=torch.int64))
    i, j = c.near
    us = S.reshape(-1, 4).mean(1)
    near = np.bincount(i, us[j]) / np.bincount(i)
    mu, _ = rel({"b": T([1.0])}, T(S + c.around * near[c.unit]), T(c.moved["density"])[:, None], T(c.obs, torch.float64), T(c.weight, torch.float64), c.base)
    np.testing.assert_allclose(F.relate(S, c, "density")["pred"], mu.numpy(), atol=1e-4)


def test_the_browser_has_the_same_steps():
    quickjs = pytest.importorskip("quickjs")
    S, c = city()
    root = Path(F.__file__).parents[1] / "web" / "frontend"
    ctx = quickjs.Context()
    ctx.eval("var window=this;\n" + (root / "share.js").read_text())
    i, j = c.near
    d = {"unit": c.unit.tolist(), "pop": c.pop.tolist(), "obs": c.obs.tolist(), "weight": c.weight.tolist(), "near": [np.r_[0, np.cumsum(np.bincount(i))].tolist(), j.tolist()], "around": c.around, "base": c.base,
         "moved": {k: v.tolist() for k, v in c.moved.items()}}
    out = json.loads(ctx.eval(f"var c={json.dumps(d)},S={json.dumps(S.tolist())},r=ScoreShare.relate(S,c,'density'),o=ScoreShare.shifts(S,c,r);JSON.stringify([r.slope,r.base,r.r2,Array.from(r.pred),Array.from(o),Array.from(ScoreShare.shares(S,c,r,o)),ScoreShare.levels(S,c)])"))
    r = F.relate(S, c, "density")
    np.testing.assert_allclose(out[:3], [r["slope"], r["base"], r["r2"]], rtol=1e-9)
    np.testing.assert_allclose(out[3], r["pred"], atol=1e-9)
    np.testing.assert_allclose(out[4], F.shifts(S, c, r), atol=1e-6)
    np.testing.assert_allclose(out[5], r["pred"], atol=1e-6)
    assert out[6]["los"] == pytest.approx(F.relate(S, c, "los")["r2"]) and out[6]["census"] is None


def test_share_and_level_of_service_are_inverse_and_the_scenarios_page_agrees():
    quickjs = pytest.importorskip("quickjs")
    link, off, s = {"slope": 0.9, "base": 0.08}, np.array([-0.5, 0.0, 0.7]), np.array([15.0, 50.0, 95.0])
    p = L.share_of(s, link, off)
    np.testing.assert_allclose(L.score_for_share(p, link, off), s, atol=1e-6)
    assert L.score_for_share(0.01, link) == 0 and L.score_for_share(0.99, link) == 100
    ctx = quickjs.Context()
    ctx.eval("var window=this;\n" + (Path(F.__file__).parents[1] / "web" / "frontend" / "scenarios.js").read_text())
    name = next(n for n in ("FlexScenarios", "ScoreScenarios", "Scenarios") if ctx.eval(f"typeof {n}") == "object")
    for a, o, q in zip(s, off, p):
        got = json.loads(ctx.eval(f"JSON.stringify([{name}.shareAt({a / 100},{json.dumps(link)},{o}),{name}.scoreForShare({q},{json.dumps(link)},{o})])"))
        np.testing.assert_allclose(got, [q, a / 100], atol=1e-6)


def test_match_mean_gives_the_published_share():
    s, w = np.linspace(0, 80, 50), np.ones(50)
    link = L.match_mean(s, w, {"slope": 1.0, "base": 0.02}, 0.3, digits=10)
    assert np.average(L.share_of(s, link), weights=w) == pytest.approx(0.3, abs=1e-6)


def test_match_mean_base_keeps_the_slope_of_another_place():
    s, w = np.linspace(0, 80, 50), np.ones(50)
    link = L.match_mean_base(s, w, {"slope": 0.6, "base": 0.0}, 0.3, digits=10)
    assert link["slope"] == 0.6 and link["base"] == pytest.approx(0.06, abs=1e-6)
    low = L.match_mean_base(s, w, {"slope": 0.6, "base": 0.0}, 0.1, digits=10)      # the slope alone gives more: no negative base
    assert low["base"] == 0 and low["slope"] == pytest.approx(0.25, abs=1e-6)
