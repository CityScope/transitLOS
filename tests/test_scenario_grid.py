import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import polars as pl
import pytest

from transitlos.country import scenario_grid as sg

K = 6
SETTINGS = sg.settings()


def test_between():
    assert sg.between((15, 30, 45), 30) == [(1, 1.0)]
    assert sg.between((15, 30, 45), 5) == [(0, pytest.approx(1 / 3))]
    assert sg.between((15, 30, 45), 99) == [(2, 1.0)]
    assert [i for i, _ in sg.between((15, 30, 45), 40)] == [1, 2]


@pytest.fixture
def grid(tmp_path):
    """Two sections of one area and one of another; a goal of a class brings ``value`` / 10 points to it and half to the next class."""
    pairs = [("a", 0), ("a", 1), ("b", 1), ("c", 4)]
    pop = np.array([10.0, 30, 60, 50])
    goals = np.zeros((len(SETTINGS), 4, 2), np.float32)
    fleet = np.zeros((len(SETTINGS), 3, 3), np.float32)
    for i, (_, c, v) in enumerate(SETTINGS):
        for j, (_, k) in enumerate(pairs):
            goals[i, j] = pop[j] * v * (0.1 if k == c else 0.05 if k == c + 1 else 0) * np.array([1, 0.1])
        fleet[i, 2 if c == 4 else 0, 0] = v
    headways = np.stack([np.stack([pop * (-np.log(x)), pop * (-0.1 * np.log(x))], 1) for x in sg.HEADWAYS]).astype(np.float32)
    np.savez(tmp_path / "grid.npz", section=np.array([p[0] for p in pairs]), cls=np.array([p[1] for p in pairs]), pop=pop, goals=goals, headways=headways, sections=np.array(["a", "b", "c"]), fleet=fleet)
    key = pd.DataFrame({"place": ["m", "m", "n"]}, index=["a", "b", "c"])
    sg.write(tmp_path, tmp_path, key, np.array([[60.0, 0, 0], [40, 0, 0], [10, 0, 0]]), {"place": ["n", "m", "none"]})
    return tmp_path / "stats_chunks" / "scenario_grid" / "place.bin.gz"


def test_goals_of_two_classes_do_not_add_up(grid):
    table = np.load(grid.parents[2] / "grid.npz")["goals"][:, :, 0]
    both = sg.combined(table, "goal", [30, 30, 0, 0, 0])
    np.testing.assert_allclose(both / [10, 30, 60, 50], [3, 3, 3, 0], rtol=1e-5)
    np.testing.assert_allclose(sg.combined(table, "goal", [30, 0, 0, 0, 0]) / [10, 30, 60, 50], [3, 1.5, 1.5, 0], rtol=1e-5)


def test_page_reads_the_grid(grid):
    """The page's own copy (national_grid.js) in a JavaScript engine."""
    engine = pytest.importorskip("quickjs")
    import base64
    import gzip
    from pathlib import Path

    js = Path(sg.__file__).parents[1] / "web" / "frontend" / "national_grid.js"
    c = engine.Context()
    c.eval("var window = globalThis; function TextDecoder() { this.decode = (a) => String.fromCharCode(...a); }")
    c.eval("window.__urbanClasses = [0,0,0,0,0].map(() => ({goal: 15, share: 3})); let hx = 0.5, gl = [15,15,15,15,15], sh = [3,3,3,3,3];"
           "window.__goals = {headway: () => hx, goals: () => gl, shares: () => sh};")
    c.eval(js.read_text(encoding="utf-8"))
    c.eval("const raw = " + json.dumps(list(gzip.decompress(grid.read_bytes()))) + "; const g = __natGrid.parse(new Uint8Array(raw).buffer); const today = [[10,0,0],[100,0,0],null];")
    ask = lambda: json.loads(c.eval("(() => { const r = __natGrid.change(g, today); return JSON.stringify(r, (k, v) => v instanceof Float64Array ? [...v] : v); })()"))      # noqa: E731
    assert c.eval("__natGrid.custom()") is False and ask() == {"dial": None, "goal": None, "share": None}
    c.eval("hx = 0.25; gl = [15,45,15,15,30]")
    r = ask()
    np.testing.assert_allclose(r["dial"]["dlos"], [np.log(2), np.log(2), 0], atol=0.02)
    np.testing.assert_allclose(r["dial"]["veh"][0], [20, 0, 0])
    np.testing.assert_allclose(r["goal"]["dlos"], [1.5, 0.9 * 3, 0], atol=0.03)      # class 1 is 90 % of the people of "m"
    np.testing.assert_allclose(r["goal"]["veh"][0], [15, 0, 0], atol=0.02)
    assert r["goal"]["veh"][2] is None and r["share"] is None


def test_solve(tmp_path):
    """One line, two sections: the sums over people and the vehicles by the people the line serves."""
    pl.DataFrame({"line": [0, 0], "section": ["a", "b"], "part": [0.25, 0.75], "mode": [1, 1]}).write_parquet(tmp_path / "line_sections.parquet")
    n = SimpleNamespace(section=np.array(["a", "b", None], object), lived=np.array([True, False, True, True]), cls=np.array([4, 5, 4, 0]), pop=np.array([10.0, 0, 30, 5]), vehicles=np.array([8.0]), price=np.array([1.0]),
                        faster=lambda x: np.array([x]), level=lambda f: np.full(4, 1 / f[0]), change=lambda s: (s, s / 10), goal=lambda kind, w: np.asarray(w).sum(),
                        net=SimpleNamespace(search=lambda goal, price: (np.array([0.5]), np.full(4, goal), 1)))
    sg.solve(n, tmp_path)
    g = np.load(tmp_path / "grid.npz")
    assert g["section"].tolist() == ["a", "b"] and g["cls"].tolist() == [4, 4]
    np.testing.assert_allclose(g["headways"][2, :, 0], [20, 60])
    np.testing.assert_allclose(g["goals"][1, :, 1], [40, 120])
    np.testing.assert_allclose(g["fleet"][0], [[0, 2, 0], [0, 6, 0]])
