"""The Python cell scores equal the page's own code (``frontend/score.js`` in node) for a random pack, for the Fit-like and the log1p-transformed scorings."""
import json
import os
import shutil
from pathlib import Path

import numpy as np
import pytest

from transitlos.web import bake, cellscore

NODE = os.environ.get("NODE") or shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node not available")

def _params():
    from transitlos.scoring import params as S

    base = S.ScoreParams(mrc=(0.5, 0.66, 1.0), agg="product", cap=False, plateau_m=0.0, k=0.0, t0_base=(7.0, 9.0, 10.0))
    log = S.ScoreParams(mrc=(0.5, 0.66, 1.0), agg="product", cap=True, plateau_m=100.0, k=0.3, t0_base=(7.0, 9.0, 10.0), out_transform={"kind": "log1p", "eps": 0.05, "ref": 3.0})
    return [json.loads(base.to_json()), json.loads(log.to_json())]


PARAMS = _params()


def _pack(tmp: Path, n_s=40, n_p=3, n_c=500, k=4) -> Path:
    rng = np.random.default_rng(1)
    (tmp / "meta.json").write_text(json.dumps({"S": n_s, "P": n_p, "nc": n_c, "K": k}))
    rng.integers(0, 3, n_s * n_p).astype(np.int8).tofile(tmp / "stop_mode.bin")
    rng.uniform(3, 60, n_s * n_p).astype(np.float32).tofile(tmp / "stop_h.bin")
    rng.uniform(8, 50, n_s * n_p).astype(np.float32).tofile(tmp / "stop_v.bin")
    rng.integers(1, n_p + 1, n_s).astype(np.int32).tofile(tmp / "stop_np.bin")
    st = rng.integers(-1, n_s, (n_c, k)).astype(np.int32)
    st.tofile(tmp / "cell_station.bin")
    rng.integers(20, 1500, (n_c, k)).astype(np.uint16).tofile(tmp / "cell_dist.bin")
    return tmp


@pytest.mark.parametrize("params", PARAMS)
def test_python_cell_scores_equal_the_browser_code(tmp_path, params):
    web = _pack(tmp_path)
    ref = bake.node_scores(web, {**params}, NODE)
    out = cellscore.cell_scores(web, {**params})
    assert np.abs(ref.astype(float) - out.astype(float)).max() < 1e-3
