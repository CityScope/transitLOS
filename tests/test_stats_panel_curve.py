"""The "Density & potential" tab flags a cell the way the map's more-housing / more-transit overlay does (the tab's JS is run on its own)."""
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")
JS = Path(__file__).resolve().parents[1] / "src" / "transitlos" / "map" / "js" / "stats_potential.js"


def test_cells_are_flagged_by_the_density_curve():
    code = JS.read_text()
    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"chromium is not available: {e}")
        pg = browser.new_page()
        out = pg.evaluate("""(code) => {
          const f = new Function(code + 'return __potCells;');
          const lx = [Math.log(100), Math.log(1000), Math.log(10000)];
          const c = {field: 'd', x: lx, y: [10, 40, 80], qx: [0], qy: [-10], bx: [0, 50, 100], by: [lx[0], lx[1], lx[2]], bqx: [0], bqy: [-0.5]};
          // dense (5000/km2) with no service; sparse (200/km2) with good service; right on the curve
          const data = {d: [5000, 200, 1000], level_of_service: [5, 60, 40], population: [10, 20, 30]};
          return f()(data, c);
        }""", code)
        browser.close()
    assert out["flag"] == [1, 2, 0]          # more transit, more housing, other


def test_the_numbers_of_the_rule_are_those_of_the_build():
    import re

    from transitlos.map.build import stats_payload
    from transitlos.stats import potential

    js = JS.read_text()
    assert [float(v) for v in re.search(r"worst: ([\d.]+), gap: ([\d.]+), peers: (\d+)", js).groups()] == [potential.WORST, potential.MIN_GAP, potential.PEERS]
    for field, own in stats_payload.OWN_DENSITY.items():
        assert f"{field}: {list(own)!r}" in js


def test_both_tabs_parse():
    base = JS.parent
    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"chromium is not available: {e}")
        pg = browser.new_page()
        for name in ("stats_potential.js", "stats_correlation.js"):
            assert pg.evaluate("(code) => { new Function(code); return true; }", (base / name).read_text())
        browser.close()


def test_curves_fitted_in_the_page_are_those_of_the_build():
    """A scoring without curves of its own (Custom) gets them in the page: as good as the build's fit, never with a negative R2."""
    import numpy as np

    from transitlos.stats import potential

    rng = np.random.default_rng(3)
    n = 3000
    x = rng.normal(7.5, 1.2, n)
    d, pop, ub = np.exp(x), rng.gamma(2.0, 200.0, n), rng.uniform(0, 0.8, n)
    shapes = {"rising": 5 + 60 / (1 + np.exp(-(x - 8) / 0.6)) + rng.normal(0, 8, n), "flat": rng.uniform(1, 9, n), "falling": np.clip(60 - 5 * x + rng.normal(0, 4, n), 0.1, 100)}
    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"chromium is not available: {e}")
        pg = browser.new_page()
        for name, y in shapes.items():
            y = np.where(rng.uniform(size=n) < 0.1, 0.0, np.clip(y, 0.1, 100))   # a tenth without service: not part of the fit
            fit = potential.fit_potential(d, y, pop, unbuildable=ub)
            c = pg.evaluate("([code, data]) => new Function(code + 'return __potCurve;')()(data, {field: 'd'})", [JS.read_text(), {
                "d": d.tolist(), "level_of_service": y.tolist(), "population": pop.tolist(), "unbuildable_share": ub.tolist()}])
            assert c["r2"] >= 0, name
            if name == "rising":
                gx = np.linspace(np.quantile(x, 0.02), np.quantile(x, 0.98), 40)
                assert np.abs(np.interp(gx, c["x"], c["y"]) - potential._eval(fit["forward"], gx)).max() < 0.5
                assert np.abs(np.array(c["qy"]) - fit["forward"]["peer_limit"]).max() < 0.7 and np.abs(np.array(c["bqy"]) - fit["backward"]["peer_limit"]).max() < 0.05
                own = d * rng.uniform(0.3, 1.5, n)
                flags = pg.evaluate("""([code, data]) => { const r = new Function(code + 'return [__potCurve, __potCells];')(), q = r[1](data, r[0](data, {field: 'population_per_km2_buffer_1km'})), f = Array(data.pop_density.length).fill(0);
                    q.row.forEach((i, k) => { f[i] = q.flag[k]; }); return f; }""", [JS.read_text(), {"population_per_km2_buffer_1km": d.tolist(), "pop_density": own.tolist(), "level_of_service": y.tolist(),
                                    "population": pop.tolist(), "unbuildable_share": ub.tolist()}])
                two = potential.fit_potential(d, y, pop, unbuildable=ub, own_density=own)
                here = potential.potential_flags(d, y, two, unbuildable=ub, own_density=own)
                here = np.where(here == "more_transit", 1, np.where(here == "more_housing", 2, 0))
                assert (np.array(flags) == here).mean() > 0.985 and (here == 1).sum() > 20 and (here == 2).sum() > 20
        browser.close()
