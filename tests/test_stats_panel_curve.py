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
          const c = {field: 'd', x: lx, y: [10, 40, 80], sd: 10, bx: [0, 50, 100], by: [lx[0], lx[1], lx[2]], bsd: 0.5};
          // dense (5000/km2) with no service; sparse (200/km2) with good service; right on the curve
          const data = {d: [5000, 200, 1000], level_of_service: [5, 60, 40], population: [10, 20, 30]};
          return f()(data, c);
        }""", code)
        browser.close()
    assert out["flag"] == [1, 2, 0]          # more transit, more housing, other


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
