import numpy as np
import pytest

from transitlos.access.headway_core import HeadwayNet
from transitlos.scenarios import headway as hw
from transitlos.scoring import params as sp
from transitlos.transit import retime

T = 57600.0
CLIP = ((5, 60), (5, 50), (10, 200))
P = sp.ScoreParams(mrc=(0.5, 0.8, 1.0), plateau_m=0.0, k=0.0, p_shape=1.0, agg="product", headway_curve=sp.Curve.from_function(lambda h: 1 / (1 + (h / 15) ** 1.5), 1.0, 1440.0, 512, "log"),
                   speed_curve=sp.Curve.from_function(lambda v: (v / 30) ** 0.6, 0.0, 200.0, 641), out_transform={"kind": "log1p", "eps": 0.02, "ref": float(np.log1p(50))}, cap=False)


def network(seed=0, stations=12, lines=6):
    rng = np.random.default_rng(seed)
    of = [np.sort(rng.choice(stations, 5, replace=False)) for _ in range(lines)]
    mode, head, speed = rng.integers(0, 3, lines), rng.uniform(8, 70, lines), rng.uniform(8, 70, lines)
    rows = []
    for s in range(stations):
        for r in range(lines):
            if s in of[r]:
                for d in (0, 1):
                    for t in np.unique(np.round(np.arange(rng.uniform(0, 600), T, head[r] * 60) + rng.uniform(0, 200))):
                        tm = rng.uniform(300, 900)
                        rows.append((s, r, d, min(t, T), mode[r], r % 2, speed[r] / 3.6 * tm, tm if rng.random() > 0.05 else np.nan))
    a = np.array(sorted(rows, key=lambda x: x[:4]))
    dep = {"off": np.searchsorted(a[:, 0], np.arange(stations + 1)), "t": a[:, 3], "route": a[:, 1], "sec": a[:, 2], "rank": a[:, 4], "part": a[:, 5], "dist": a[:, 6], "tm": a[:, 7]}
    cells = rng.integers(-1, stations, (200, 4))
    walk = rng.uniform(0.05, 1, (200, 4)).astype(np.float32)
    return dep, of, HeadwayNet(dep, T, P, cells, of, walk=walk, clip=CLIP), np.where(cells >= 0, cells, -1), walk


def greedy(price, goal, level, most=hw.MAX_FREQ_X, step=hw.STEP_X):
    """The rule of the search, written plainly: the line that brought the cells nearest their goals per cost when it was last tried is tried again, and runs more often if it is still the best."""
    factor, steps, goal = np.ones(len(price)), 0, goal.astype(np.float32).astype(float)
    short = lambda f: np.maximum(0, goal - level(f))[goal > 0].sum()   # noqa: E731

    def gain(r):
        f = factor.copy()
        f[r] = max(1 / most, factor[r] / step)
        return (short(factor) - short(f)) / max(price[r] * (1 / f[r] - 1 / factor[r]), 1) if factor[r] > 1 / most + 1e-9 else 0, f

    last = {r: gain(r)[0] for r in range(len(price))}
    while last := {r: g for r, g in last.items() if g > 1e-20}:
        r = max(last, key=last.get)
        g, f = gain(r)
        if g > 0 and g >= max((x for k, x in last.items() if k != r), default=0) * (1 - 1e-9):
            factor, steps = f, steps + 1
            g = gain(r)[0]
        last[r] = g
    return factor, steps


def slow_values(dep, factor):
    out = []
    for s in range(len(dep["off"]) - 1):
        k = slice(dep["off"][s], dep["off"][s + 1])
        d = {"t": dep["t"][k], "sec": dep["sec"][k], "rank": dep["rank"][k], "dist": dep["dist"][k].astype(np.float32).astype(float), "tm": dep["tm"][k].astype(np.float32).astype(float), "route": dep["route"][k].astype(int), "grp": dep["part"][k]}
        c = retime.candidates(retime.retimed(d, dict(enumerate(factor)), T), T) if len(d["t"]) else []
        out.append(max((float(sp.stop_score(x["mode"], x["h"], np.clip(x["v"], *CLIP[x["mode"]]), P)) for x in c), default=0.0))
    return np.array(out)


@pytest.mark.parametrize("seed", range(4))
def test_stations_are_measured_as_in_the_map_editor(seed):
    dep, _, net, _, _ = network(seed)
    for factor in (np.ones(6), np.full(6, 0.5), np.random.default_rng(seed).choice([0.4, 1.0, 1.7], 6)):
        np.testing.assert_allclose(net.values(factor)[:, 0], slow_values(dep, factor), rtol=1e-5)


@pytest.mark.parametrize("seed", range(3))
def test_search_takes_the_best_line_step_by_step(seed):
    dep, of, net, cells, walk = network(seed)
    goal, rng = np.where(np.arange(200) % 3 > 0, 0.55, 0.0), np.random.default_rng(seed)
    price = rng.uniform(1e6, 1e8, 6)
    slow, count = greedy(price, goal, lambda f: net.cells(net.values(f)).astype(float))
    factor, s, steps = net.search(goal, price)
    np.testing.assert_allclose(factor, slow, rtol=1e-9)
    np.testing.assert_allclose(s, net.cells(net.values(slow)), atol=1e-6)
    assert steps == count > 0


def test_the_scale_multiplies_what_a_stop_is_worth():
    from transitlos.access.core import ptlos_array

    rng = np.random.default_rng(3)
    d, m, h, v = rng.uniform(0, 900, 200), rng.integers(0, 3, 200), rng.uniform(3, 90, 200), rng.uniform(6, 50, 200)
    q = P.with_(scale=1.3, cap=False, stop_top=1.0)
    want = sp.ptlos(d, m, h, v, q)
    np.testing.assert_allclose(ptlos_array(d, m, h, v, q), want, rtol=1e-3)
    low = want < 0.4
    np.testing.assert_allclose(want[low], 1.3 * sp.ptlos(d, m, h, v, P.with_(cap=False))[low], rtol=1e-6)
