"""The browser's map editor (web/frontend/edit.js) keeps the same services per station as the scoring core."""
import json
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import transitlos
from transitlos.access import core
from transitlos.scoring import params as sc
from transitlos.transit import retime

FRONT = Path(transitlos.__file__).parent / "web" / "frontend"


def _node():
    n = shutil.which("node")
    if n:
        return n
    try:
        import nodejs_wheel
    except ImportError:
        pytest.skip("no node")
    return str(Path(nodejs_wheel.__file__).parent / "bin" / "node")


@pytest.mark.parametrize("cap,rule", [(4, "MERGE_NATION"), (12, "MERGE_NATION"), (60, "MERGE_CITY")])
def test_selected_profiles_are_those_of_the_build(tmp_path, cap, rule):
    """A country's pages are built with the scoring core, the city pages with ``transit.retime`` (every close service is kept there, so a change of headway is not lost in a merge)."""
    r = np.random.default_rng(3)
    sizes = r.integers(1, 60, 150)
    off = np.r_[0, np.cumsum(sizes)].astype(np.int32)
    n = int(off[-1])
    mode, h, v = r.integers(0, 3, n).astype(np.int32), np.exp(r.uniform(0.7, 5.5, n)).astype(np.float32), r.uniform(5, 110, n).astype(np.float32)
    cand = [[{"mode": int(mode[i]), "h": float(h[i]), "v": float(v[i])} for i in range(a, b)] for a, b in zip(off[:-1], off[1:])]
    if rule == "MERGE_NATION":
        idx, _, _ = core.select_profiles(off, mode, h, v, replace(core.Config(), P=cap), sc.DEFAULT)
        want = [sorted([int(mode[i]), round(float(h[i]), 3), round(float(v[i]), 3)] for i in row if i >= 0) for row in idx]
    else:
        score = lambda m, h, v: sc.stop_score(np.array([m]), np.array([h]), np.array([v]), sc.DEFAULT)[0]   # noqa: E731
        want = [sorted([p["mode"], round(p["h"], 3), round(p["v"], 3)] for p in retime.select_profiles(c, cap, score)) for c in cand]
    (tmp_path / "in.json").write_text(json.dumps({"cand": cand, "params": json.loads(sc.DEFAULT.to_json())}))
    (tmp_path / "t.js").write_text(f"""
const fs = require('fs'); globalThis.window = globalThis;
const run = (f) => (0, eval)(fs.readFileSync(f, 'utf8')); run({json.dumps(str(FRONT / 'score.js'))}); run({json.dumps(str(FRONT / 'edit.js'))});
const j = JSON.parse(fs.readFileSync({json.dumps(str(tmp_path / 'in.json'))})), S = Scoring.prepare(j.params);
const q = (m, h, v) => {{ const o = new Float64Array(1); Scoring.stopScores(S, Int8Array.of(m), Float32Array.of(h), Float32Array.of(v), 1, o); return o[0]; }};
console.log(JSON.stringify(j.cand.map((c) => ScoreEdit.selectProfiles(c, {cap}, q, ScoreEdit.{rule}).map((p) => [p.mode, p.h, p.v]))));
""")
    got = json.loads(subprocess.run([_node(), str(tmp_path / "t.js")], capture_output=True, text=True, check=True).stdout)
    got = [sorted([a, round(b, 3), round(c, 3)] for a, b, c in row) for row in got]
    assert sum(a != b for a, b in zip(got, want)) == 0
