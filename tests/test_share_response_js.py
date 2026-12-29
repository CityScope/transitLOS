"""share_response.js: the slope inside places, its range, and what is too uncertain to show."""
import json
from pathlib import Path

import numpy as np
import pytest

quickjs = pytest.importorskip("quickjs")
JS = Path(__file__).parents[1] / "src" / "transitlos" / "web" / "frontend" / "share_response.js"


def slope(x, y, w, place):
    c = quickjs.Context()
    c.eval(JS.read_text(encoding="utf-8"))
    return json.loads(c.eval(f"JSON.stringify((() => {{ const r = ShareResponse.slope({json.dumps(list(x))}, {json.dumps(list(y))}, {json.dumps(list(w))}, {json.dumps(list(place))}); return {{...r, known: ShareResponse.known(r)}}; }})())"))


def test_places_with_their_own_level_do_not_change_the_slope():
    rng = np.random.default_rng(1)
    x, g = rng.uniform(0, 60, 200), np.repeat([0, 1], 100)
    y = 0.006 * x + 0.3 * g + rng.normal(0, 0.03, 200)
    r = slope(x, y, np.ones(200), [str(k) for k in g])
    assert abs(r["value"] - 6) < 3 * r["half"] and 0 < r["half"] < 1 and r["known"] and sorted(r["places"]) == ["0", "1"]


def test_neither_a_large_place_nor_odd_areas_decide():
    rng = np.random.default_rng(2)
    n = [900, 40, 40, 40, 40, 40, 40, 40]
    g = np.repeat(np.arange(8), n)
    x = rng.uniform(0, 60, len(g))
    y = np.where(g == 0, 0.012, 0.004) * x + rng.normal(0, 0.02, len(g))
    assert slope(x, y, np.ones(len(g)), [str(k) for k in g])["value"] < 6.1        # by areas it would be above 9
    z, k = y[g == 1].copy(), g == 1
    z[:3] += 1.5
    assert abs(slope(x[k], z, np.ones(40), ["a"] * 40)["value"] - 4) < 1


def test_few_or_flat_areas_have_no_value():
    assert not slope([1, 2, 3], [0.1, 0.2, 0.3], [1, 1, 1], ["a"] * 3)["known"]
    assert slope([5] * 20, np.linspace(0, 1, 20), [1] * 20, ["a"] * 20)["value"] is None
