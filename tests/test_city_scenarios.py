import numpy as np
import pytest
from test_headway_core import greedy

from transitlos.access import city_net as CN
from transitlos.scenarios import city as SC
from transitlos.scoring import params as sp

T, S, L, K, N = 57600.0, 14, 7, 4, 300
FIT = sp.ScoreParams(mrc=(0.5, 0.7, 1.0), plateau_m=0.0, t0_base=(6.5, 7.0, 10.0), k=0.0, agg="product", headway_curve=sp.Curve.from_function(lambda h: 1 / (1 + (h / 15) ** 1.5), 1.0, 1440.0, 512, "log"),
                     speed_curve=sp.Curve.from_function(lambda v: (v / 30) ** 0.6, 0.0, 200.0, 641), out_transform={"kind": "log1p", "eps": 0.2, "ref": float(np.log1p(5))}, cap=False)
LITERATURE = sp.ScoreParams(k=2.5, plateau_m=200.0, t0_base=(6.6, 14.5, 9.4), agg="nested", cap=True)


def city(seed: int) -> CN.CityNet:
    rng = np.random.default_rng(seed)
    routes = [{"id": f"g{r % 2}:{r}", "mode": int(rng.integers(0, 3)), "st": np.sort(rng.choice(S, 5, replace=False)).tolist()} for r in range(L)]
    head, speed, deps = rng.uniform(8, 60, L), rng.uniform(9, 60, L), {}
    for s in range(S - 1):      # the departures of the last station are unknown
        rows = [(t, d, routes[r]["mode"], speed[r] / 3.6 * m, m, r, r % 2) for r in range(L) if s in routes[r]["st"] for d in (0, 1)
                for t in np.unique(np.round(np.arange(rng.uniform(0, 900), T, head[r] * 60))) for m in [float(np.round(rng.uniform(300, 900)))]]
        if rows:
            deps[s] = dict(zip(("t", "sec", "rank", "dist", "tm", "route", "grp"), np.array(rows).T))
    P = 6
    md, n = np.full((S, P), -1), rng.integers(0, 3, S)      # what the map shows today: not exactly what the departures give
    hh, vv = rng.uniform(5, 60, (S, P)), rng.uniform(8, 60, (S, P))
    for s in range(S):
        md[s, :n[s]] = rng.integers(0, 3, n[s])
    return CN.CityNet(CN.Profiles(md, hh, vv, n), rng.integers(-1, S, (N, K)).ravel(), rng.integers(0, 1800, (N, K)).astype(np.uint16).ravel(), K, rng.uniform(0, 50, N), None, routes, deps, T, sp.DEFAULT)


@pytest.mark.parametrize("params", [FIT, LITERATURE], ids=["fit", "literature"])
@pytest.mark.parametrize("seed", range(3))
def test_levels_as_shown_are_those_of_the_editor(seed, params):
    net, rng = city(seed), np.random.default_rng(seed)
    shown = net.compiled(params, as_shown=True)
    np.testing.assert_allclose(100 * shown.cells(shown.base), net.cell_scores(params), atol=1e-4)
    for factor in (np.full(L, 0.5), rng.choice([0.4, 1.0, 1.6], L)):
        np.testing.assert_allclose(100 * shown.cells(shown.values(factor)), net.cell_scores(params, net.with_factors(factor)), atol=1e-3)
    with pytest.raises(ValueError):
        shown.search(np.ones(N), np.ones(L))


@pytest.mark.parametrize("params", [FIT, LITERATURE], ids=["fit", "literature"])
@pytest.mark.parametrize("seed", range(3))
def test_the_search_works_with_every_scoring(seed, params):
    net, rng = city(seed), np.random.default_rng(seed)
    fast, price = net.compiled(params), rng.uniform(1e6, 1e8, L)
    level = lambda f: fast.cells(fast.values(f)).astype(float)   # noqa: E731
    goal = np.where(np.arange(N) % 3 > 0, np.percentile(level(np.ones(L)), 80), 0.0)
    slow, count = greedy(price, goal, level)
    factor, reached, steps = fast.search(goal, price)
    np.testing.assert_allclose(factor, slow)
    np.testing.assert_allclose(reached, level(slow), atol=1e-6)
    assert steps == count > 0


def test_scenarios_by_area():
    net = city(2)
    routes = [{"idx": r, "id": str(r), "mode": net.routes[r]["mode"], "length": 1e4, "v": 20.0, "h": 20.0} for r in range(L)]
    whole, half = np.ones(N, bool), np.arange(N) < N // 2
    out = SC.scenarios(net, routes, FIT, np.zeros(N, np.uint8), "ES", {"all": whole, "half": half}, {"slope": 0.4, "base": 0.02}, np.zeros(N), {"half": (net.pop * half, 2 * net.pop[half].sum())})
    assert set(out) == {"base", "dial_x0.5", "goal_classes", "share_classes"}
    assert out["base"]["cost_usd"] == 0 and out["goal_classes"]["cost_usd"] > 0
    for name in ("dial_x0.5", "goal_classes"):      # the whole area has every vehicle, a part of it no more
        a = out[name]["areas"]
        np.testing.assert_allclose(a["all"]["vehicles"], out[name]["vehicles"])
        assert 0 < sum(a["half"]["vehicles"]) < sum(a["all"]["vehicles"])
    price = {"all": {"construction": {"price": 9.0}}, "bus": {"vehicle_capital": {"price": 6.0}}}
    money = SC.money_by_area({"all": price, "half": {"all": {"construction": {"price": 2.0}}, "bus": {"vehicle_capital": {"price": 1.0}}}}, out)
    per = [m["modes"][0][0] / m["today"][0] for m in money.values()]
    assert per[0] == pytest.approx(per[1], rel=1e-3) and money["half"]["build"] == 2.0
    today = net.cell_scores(FIT)
    assert out["base"]["areas"]["all"]["los"] == pytest.approx(np.average(today, weights=net.pop), abs=1e-3)
    assert out["base"]["areas"]["half"]["los"] == pytest.approx(np.average(today[half], weights=net.pop[half]) / 2, abs=1e-3)
    assert out["goal_classes"]["areas"]["all"]["los_change"] > 0 < out["goal_classes"]["areas"]["all"]["share_change"]
