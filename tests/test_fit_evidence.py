"""The fit of the curves: the neighbourhood table, the errors neighbours share, and curves, bases and surroundings that recover known ones."""
import sys
import types

import numpy as np
import pandas as pd
import pytest

from transitlos.fit import cities_data as D


def _city(n, rng, share=None):
    """``n`` neighbourhoods of two units with five cells each, one bus or rail option per cell."""
    units = pd.DataFrame({"share": rng.uniform(0.1, 0.5, 2 * n), "n": 400.0, "w": 1.0, "lon": rng.uniform(0, 0.3, 2 * n), "lat": rng.uniform(40, 40.3, 2 * n), "use": True, "log_density_1km": rng.normal(8, 1, 2 * n)})
    nc = 10 * n
    items = {"cell_unit": np.repeat(np.arange(2 * n), 5), "cell_pop": rng.uniform(10, 50, nc).astype(np.float32), "it_cell": np.arange(nc), "it_mode": rng.integers(0, 2, nc) * 2,
             "it_h": np.repeat(rng.choice([4.0, 8, 12, 20, 40], 2 * n), 5), "it_v": rng.uniform(12, 40, nc), "it_d": np.repeat(rng.uniform(50, 900, 2 * n), 5)}
    return units, items, pd.Series(np.repeat(np.arange(n), 2))


def test_part_joins_units_and_keeps_only_used_ones():
    u, it, a = _city(3, np.random.default_rng(0))
    u.loc[5, "use"] = False
    t, cu, cp, items = D.part(u, it, a)
    assert len(t) == 3 and len(cu) == 25 and len(items[0]) == 25
    assert t["share"][0] == pytest.approx(u["share"][:2].mean()) and t["n"][2] == 400
    assert np.isnan(t["log_income"]).all()                     # a control the city does not have


def test_write_draws_the_cells_of_a_large_neighbourhood_with_its_people(tmp_path, light):
    n = 1000
    u = pd.DataFrame({"share": [0.2], "n": [100.0], "w": [1.0], "lon": [0.0], "lat": [40.0], "use": [True]})
    it = {"cell_unit": np.zeros(n, int), "cell_pop": np.arange(1.0, n + 1), "it_cell": np.arange(n), "it_mode": np.zeros(n, int), "it_h": np.full(n, 10.0), "it_v": np.full(n, 20.0), "it_d": np.arange(n, dtype=float)}
    D.write({"x": D.part(u, it)}, tmp_path)
    z = np.load(tmp_path / "areas.npz")
    assert len(z["unit"]) <= D.MAX_CELLS and z["pop"].sum() == pytest.approx(n * (n + 1) / 2, rel=1e-4)
    assert np.average(z["d"][np.argsort(z["cell"])], weights=z["pop"]) == pytest.approx(np.average(np.arange(n), weights=np.arange(1, n + 1)), rel=0.02)


@pytest.fixture
def light(monkeypatch):
    """The interpreter of the fits has no geographic packages: a simple score stands for that of the literature."""
    core = types.ModuleType("core")
    core.ptlos_array = lambda d, m, h, v, p: np.exp(-np.asarray(d) / 500) / np.asarray(h)
    monkeypatch.setitem(sys.modules, "transitlos.access.core", core)


def test_the_ids_of_the_units_are_kept():
    u, it, _ = _city(2, np.random.default_rng(0))
    assert D.part(u, it, np.array(["b", "a", "b", "c"], object))[0]["id"].tolist() == ["b", "a", "c"]


@pytest.fixture
def town(tmp_path, light):
    """Two invented cities of many neighbourhoods and their grid of candidate curves."""
    torch = pytest.importorskip("torch")
    from transitlos.fit import cities as C, evidence as E

    rng = np.random.default_rng(1)
    D.write({"a": D.part(*_city(160, rng)), "b": D.part(*_city(140, rng))}, tmp_path)
    a = C.Areas(tmp_path)
    with torch.no_grad():
        yield a, E.Grid(a.options, a.parts)


TRUE = {"headway": {"kind": "pieces", "ref": 3.0, "edges": [], "e": [0.6]}, "walk": {"kind": "exp", "ref": 114.8, "scale": 600.0}, "speed": 0.35, "bus": 0.6, "part": 0, "surroundings": 0.0}


def _shares(a, base, noise=0.01, seed=0):
    """The areas' shares: a base for city b, none for a, and independent errors."""
    us = a.rel.mean(a.options.score(TRUE)).cpu().numpy()
    y = np.zeros(a.nu)
    for k, b in enumerate((0.0, base)):
        i = a.city == k
        y[i] = 0.3 * (b + (1 - b) * us[i] / us[i].mean())
    return y + np.random.default_rng(seed).normal(0, noise, a.nu)


def test_known_curves_and_bases_are_found_again(town):
    from transitlos.fit import evidence as E

    a, grid = town
    a.y = _shares(a, 0.4)
    r = E.estimate(grid, a.groups(np.ones(a.nu, bool)))
    h, w = r["points"]["headway"], r["points"]["walk"]
    assert h["15"][0] == pytest.approx(5 ** -0.6, abs=0.08) and h["15"][1] <= h["15"][0] <= h["15"][2]
    assert w["500"][0] == pytest.approx(np.exp(-385.2 / 600), abs=0.1)
    assert r["points"]["speed"][0] == pytest.approx(0.35, abs=0.15) and r["points"]["bus"][0] == pytest.approx(0.6, abs=0.12)
    assert r["tests"]["with_base"] == ["b"] and r["tests"]["base"]["b"]["base"] == pytest.approx(0.4, abs=0.1)
    x, lo, hi = np.array(r["band"]["walk"])
    assert (lo <= hi).all() and lo[0] == hi[0] == 1 and (np.diff(hi) <= 0).all()


def test_no_base_is_allowed_where_it_must_not_be(town):
    from transitlos.fit import evidence as E

    a, grid = town
    a.y = _shares(a, 0.4)
    r = E.estimate(grid, a.groups(np.ones(a.nu, bool)), parts=(), base="never")
    assert r["tests"]["with_base"] == [] and r["curves"]["surroundings"] == 0 and "b" in r["tests"]["base"]


def test_the_reach_of_the_surroundings_is_found(town):
    from transitlos.fit import evidence as E

    a, grid = town
    p = grid.reduce(a.options.score(TRUE)).cpu().numpy()
    x = p[0] + 1.0 * p[2]
    a.y = 0.3 * x / x.mean() + np.random.default_rng(0).normal(0, 0.004, a.nu)
    r = E.estimate(grid, a.groups(np.ones(a.nu, bool)))
    assert r["curves"]["part"] == 2 and 0.6 < r["curves"]["surroundings"] < 1.6


def test_errors_shared_by_neighbours_are_seen():
    pytest.importorskip("torch")
    from transitlos.fit import spatial as Q

    rng = np.random.default_rng(3)
    lon, lat = rng.uniform(0, 0.4, 250), rng.uniform(40, 40.3, 250)
    d = Q.distance_matrix(lon, lat)
    x = rng.uniform(0.1, 1, 250)
    shared = np.linalg.cholesky(0.05 ** 2 * np.exp(-d / 5) + 1e-9 * np.eye(250)) @ rng.normal(size=250)
    y = 0.3 * x + 0.1 + shared + rng.normal(0, 0.01, 250)
    g = Q.Group(y, d, np.full(250, 500.0), True).fit(x)
    c = g.covariance(g.t).cpu().numpy()
    assert c[0, 0] > 4 * np.diag(c - np.diag(np.diag(c)))[0] and 0.02 < np.sqrt(np.median(np.diag(c))) < 0.12
    near, far = c[(d > 0) & (d < 2)].mean(), c[d > 25].mean()
    assert near > 3 * far
    slope, base = g.line(x)
    assert slope == pytest.approx(0.3, abs=0.03) and base == pytest.approx(0.1, abs=0.07)
    L = g.log_likelihood(np.array([x, x ** 3, rng.permutation(x)])).cpu().numpy()
    assert L.argmax() == 0
    f = np.linspace(0, 0.8, 9)
    best = g.bases(x[None], f).cpu().numpy()[0].argmax()
    assert f[best] == pytest.approx(base / np.average(y), abs=0.11)


def test_every_place_has_a_mode_factor_and_curves_around_the_common_ones():
    torch = pytest.importorskip("torch")
    from transitlos.fit import evidence as E

    like = lambda h: -0.5 * ((np.log(E.HALF_H)[None, :, None] - np.log(h)) / 0.1) ** 2 + np.zeros((len(E.BUSES), 1, len(E.HALF_W)))   # noqa: E731
    L = [torch.as_tensor(like(h), dtype=torch.float64, device=E.DEV)[None, None, None] for h in (6.0, 9.0, 14.0)]
    w, _ = E.weights(L, E.BUSES)
    more, _ = E.weights(L, E.BUSES, another=True)
    m, s = zip(*((np.exp(p @ np.log(E.HALF_H)), np.sqrt(p @ np.log(E.HALF_H) ** 2 - (p @ np.log(E.HALF_H)) ** 2)) for p in (w.sum((0, 1, 2, 3, 5)), more.sum((0, 1, 2, 3, 5)))))
    assert w.sum() == pytest.approx(1) and more.sum() == pytest.approx(1)
    assert m[0] == pytest.approx(9.1, rel=0.15) and s[1] > s[0]          # one more place may be further off than the common curve is uncertain


def test_average_curves_become_simple_ones():
    pytest.importorskip("torch")
    from transitlos.fit import evidence as E

    x = np.arange(0, 2501.0)
    s = E.as_spec("walk", x, np.exp(-np.maximum(x - 114.8, 0) / 700))
    assert s["kind"] == "exp" and s["scale"] == pytest.approx(700, rel=0.05)
    s = E.as_spec("walk", x, (np.maximum(x, 300) / 300) ** -1.8)
    assert s["kind"] == "lomax" and s["ref"] == 300
    h = np.geomspace(1, 240, 300)
    assert E.as_spec("headway", h, (np.maximum(h, 3) / 3) ** -0.6)["e"][0] == pytest.approx(0.6, abs=0.03)


def test_invented_curves_are_diverse_and_the_ways_of_fitting_are_compared(town):
    from transitlos.fit import evidence as E, invented as I
    from transitlos.scoring import curve_specs

    many = I.truths(200, 5, ("a", "b"))
    at = np.array([[curve_specs.values("headway", c["headway"], 15.0), curve_specs.values("walk", c["walk"], 1000.0), c["speed"], c["bus"]] for c in many], float)
    assert (at.min(0) < (0.2, 0.05, 0.1, 0.25)).all() and (at.max(0) > (0.8, 0.7, 1.0, 0.9)).all()
    assert 0.3 < np.mean([c["part"] > 0 for c in many]) < 0.7 and 0.3 < np.mean([c["base"]["a"] > 0 for c in many]) < 0.7
    a, grid = town
    a.y = _shares(a, 0.0)
    groups = a.groups(np.ones(a.nu, bool))
    E.estimate(grid, groups)
    rows = I.compare(grid, groups, truths=2)
    assert {r["way"] for r in rows} == set(I.WAYS)
    good = {r["quantity"]: r for r in rows if r["way"] == "average of all curves"}
    assert good["headway 15"]["error"] < 0.25 and 0 <= good["base"]["right"] <= 1 and "headway 15" in I.text(rows)


def test_cities_from_the_table_to_what_their_pages_need(tmp_path, light, monkeypatch):
    torch = pytest.importorskip("torch")
    import json

    from transitlos.fit import cities as C

    rng = np.random.default_rng(1)
    parts = {"a": D.part(*_city(60, rng)), "b": D.part(*_city(50, rng)), "few": D.part(*_city(6, rng))}
    D.write(parts, tmp_path)
    r = C.run(tmp_path, tmp_path / "fit.json", tmp_path / "models.json")
    m = json.loads((tmp_path / "models.json").read_text())
    assert set(m) == {"a", "b", "few"} and len(m["few"]["ids"]) == 6 and m["few"]["r2"]["Fit"]["los"] is None and m["few"]["base"]["Fit"] == 0
    assert len(r["folds"]) == C.FOLDS and set(r["tests"]["base"]) == {"a", "b"} and set(m["a"]["moved"]["Fit"]) == {"density", "census"}
    a = C.Areas(tmp_path)
    with torch.no_grad():
        s = a.options.score(r["curves"])
        mu, state = a.rel({}, s, None, C.T(a.y, torch.float64), a.people, a.bases(r["base"]["Fit"]))
        more, _ = a.rel({}, 1.2 * s, state=state)
    for k in range(3):
        i = a.c == k
        want = (C.T(a.y, torch.float64) * a.people)[i].sum() / a.people[i].sum()
        assert float((mu * a.people)[i].sum() / a.people[i].sum()) == pytest.approx(float(want), abs=0.01)
    assert float((more - mu).mean()) > 0.005


def test_a_band_also_holds_the_error_with_invented_curves():
    pytest.importorskip("torch")
    from transitlos.fit import invented as I

    rows = [{"way": "average of all curves", "quantity": q, "bias": 0.0, "error": 0.1, "covered": 0.5} for q in [*(f"headway {x}" for x in I.SHOWN["headway"]), *(f"walk {x}" for x in I.SHOWN["walk"]), "bus"]]
    table = "1 invented sets of curves\n" + I.text(rows)
    assert I.errors_of(table)["headway 15"] == 0.1
    fit = {"curves": {"headway": {"kind": "pieces", "ref": 3.0, "edges": [], "e": [0.6]}, "walk": {"kind": "exp", "ref": 100.0, "scale": 600.0}},
           "band": {"headway": [[3.0, 15.0], [1.0, 0.3], [1.0, 0.5]], "walk": [[0.0, 1000.0], [1.0, 0.0], [1.0, 0.9]], "bus": [0.6, 0.55, 0.9], "speed": [0.3, 0.2, 0.4]}}
    b = I.widened(fit, table)["band"]
    v = 5 ** -0.6
    assert b["headway"][1:] == [[1.0, pytest.approx(v - 0.1645, abs=1e-3)], [1.0, pytest.approx(v + 0.1645, abs=1e-3)]]
    assert b["walk"][1:] == [[1.0, 0.0], [1.0, 0.9]] and b["bus"] == [0.6, pytest.approx(0.436, abs=1e-3), 0.9]
    assert b["speed"] == [0.3, 0.2, 0.4] and I.widened(I.widened(fit, table), table)["band"] == b
