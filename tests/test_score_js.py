"""score.js (the browser's scoring) gives the numbers of scoring.py, also with the curves rebuilt from named parameters and scores above 1. Needs the `quickjs` package."""
import json
from pathlib import Path

import numpy as np
import pytest

quickjs = pytest.importorskip("quickjs")

from transitlos.scoring import curve_specs as C  # noqa: E402
from transitlos.scoring import params as S  # noqa: E402

JS = Path(__file__).resolve().parents[1] / "src" / "transitlos" / "web" / "frontend" / "score.js"
SPECS = {"headway": {"kind": "pieces", "ref": 5.5, "edges": [15.0, 40.0], "e": [1.2, 0.7, 0.13]}, "speed": {"kind": "power", "ref": 28.7, "b": 0.3, "top": 100.0},
         "walk": {"kind": "exp", "ref": 114.8, "scale": 738.0}}


def params(specs, top=None, scale=1.0):
    p = C.with_specs(S.ScoreParams(stop_top=top, scale=scale, mrc=(0.5, 0.66, 1.0), agg="product", cap=False, plateau_m=0.0, k=0.0, t0_base=(7.0, 9.0, 10.0)), specs)
    return p


def test_stop_scores_of_the_browser_equal_the_python_ones_for_edited_specs():
    ctx = quickjs.Context()
    ctx.eval("var window=this;\n" + JS.read_text())
    rng = np.random.default_rng(0)
    n = 300
    mode, h, v = rng.integers(0, 3, n), rng.uniform(2, 90, n).astype(np.float32), rng.uniform(0, 70, n).astype(np.float32)
    for specs, top, scale in ((SPECS, None, 1.0), (SPECS, None, 1.3), ({**SPECS, "walk": {"kind": "lomax", "ref": 114.8, "scale": 300.0, "b": 2.0}, "headway": {**SPECS["headway"], "e": [0.5, 0.7, 0.2]}}, None, 1.0), (SPECS, 0.7, 1.3)):
        p = params(specs, top, scale)
        j = json.loads(p.to_json())
        ctx.eval(f"var S=Scoring.prepare({json.dumps(j)});var o=new Float64Array({n});Scoring.stopScores(S,Int8Array.from({mode.tolist()}),Float32Array.from({h.tolist()}),Float32Array.from({v.tolist()}),{n},o);")
        out = np.array(json.loads(ctx.eval("JSON.stringify(Array.from(o))")))
        assert np.abs(out - S.stop_score(mode, h.astype(float), v.astype(float), p)).max() < 1e-4
        assert out.max() > 1.0 if top is None else out.max() == pytest.approx(top)


def test_slow_services_score_as_5_km_per_h_with_every_curve():
    ctx = quickjs.Context()
    ctx.eval("var window=this;\n" + JS.read_text())
    for p in (S.DEFAULT, params(SPECS)):
        want = S.speed_score([5.0], p)[0]
        assert want > 0 and np.allclose(S.speed_score([0.0, 1.0, 4.9], p), want, atol=5e-3)
        ctx.eval(f"var S=Scoring.prepare({p.to_json()});")
        assert [ctx.eval(f"Scoring.stopParts(S,0,10,{v}).speed") for v in (0, 3, 5)] == pytest.approx([want] * 3, abs=1e-4)
