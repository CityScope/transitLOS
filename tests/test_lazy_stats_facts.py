"""lazy_stats: what the page would otherwise read whole columns for is stored with the split columns, also in a file split before."""
import json
import re

import numpy as np
from transitlos.map import lazy_stats as L


def _area(n=500):
    rng = np.random.default_rng(0)
    a, w = rng.random(n), rng.integers(0, 50, n).astype(float)
    b = (3 * a + 1).tolist()
    b[3] = None   # a missing value does not hide that the columns are the same
    d = {"h3_cell": ["c"] * n, "population": w.tolist(), "x": a.tolist(), "x_again": b, "y": rng.random(n).tolist(),
         "elec_national_2023_party_a_share": [0.5] * n, "elec_national_2023_party_b_votes": [2.0] * n}
    d["correlation"] = {"variables": [{"name": k} for k in ("x", "x_again", "y", "not_there")]}
    return d


def _reg(p):
    t = p.read_text()
    return json.JSONDecoder().raw_decode(t[re.search(r'__statsLazy\["core"\] = ', t).end():])[0]


def test_facts():
    d = _area()
    f = L._facts(d)
    assert f["same"] == {"x": ["x_again"], "x_again": ["x"]}
    assert f["sum"] == {"elec_national_2023_party_a_share": round(0.5 * sum(d["population"]), 3), "elec_national_2023_party_b_votes": 1000.0}


def test_split_file_gets_its_facts(tmp_path):
    res = tmp_path / "results"
    res.mkdir()
    p = res / "stats_core.js"
    p.write_text('window.__statsData = window.__statsData || {}; window.__statsData["core"] = ' + json.dumps(_area()) + ";\n")
    L.run_dir(res)
    new = p.read_text()
    reg = _reg(p)
    old = {k: v for k, v in reg.items() if k != "facts"}
    p.write_text(new.replace(json.dumps(reg), json.dumps(old)))
    L.run_dir(res)
    assert p.read_text() == new
    L.run_dir(res)
    assert p.read_text() == new
