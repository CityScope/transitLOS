"""The saved literature scores written again from the saved stations of the cells."""
import json

import numpy as np
import pandas as pd
import pytest

from transitlos.access import rescore as R
from transitlos.scoring import params as sp


def test_cells_and_stops_follow_the_parameters(tmp_path):
    pd.DataFrame({"lat": [0.0, 0.0], "lon": [0.0, 0.1], "mode_0": [0, 2], "h_0": [4.0, 10.0], "v_0": [0.0, 30.0], "mode_1": [-1, -1], "h_1": 0.0, "v_1": 0.0}).to_parquet(tmp_path / "stop_profiles.parquet")
    pd.DataFrame({"h3": ["a", "b"], "stop_0": np.array([0, 1], np.int32), "dist_0": np.array([0, 500], np.uint16), "stop_1": np.array([-1, 0], np.int32), "dist_1": np.array([65535, 900], np.uint16)}).to_parquet(tmp_path / "cell_stops.parquet")
    old, prof = sp.DEFAULT.with_(h_sat=5.0), R.city_profiles(tmp_path)
    R.cell_scores(tmp_path, prof, old).to_parquet(tmp_path / "scores_default.parquet")
    (tmp_path / "params.json").write_text(json.dumps({"score": json.loads(old.to_json()), "resolution": 11}))
    assert R.cells(tmp_path, prof) < 0
    los = pd.read_parquet(tmp_path / "scores_default.parquet")["los"].to_numpy()
    want = [100 * sp.ptlos(0.0, 0, 4.0, 5.0), 100 * sp.ptlos(500.0, 2, 10.0, 30.0)]          # a service at 0 km/h counts as one at 5
    assert los == pytest.approx(np.ravel(want), rel=1e-4)
    p = json.loads((tmp_path / "params.json").read_text())
    assert p["score"]["h_sat"] == 3.0 and p["resolution"] == 11
    f = tmp_path / "stops.parquet"
    pd.DataFrame({"scoring_mode": ["rail", None], "headway_minutes": [10.0, np.nan], "avg_speed_kmh": [30.0, np.nan], **{c: [0.5, np.nan] for c in R.SCORES}, "name": ["x", "y"]}).to_parquet(f)
    assert R.stops(f) == 1
    t = pd.read_parquet(f)
    assert t["stop_score"][0] == pytest.approx(float(sp.stop_score(2, 10.0, 30.0))) and t["stop_score"].isna()[1] and list(t["name"]) == ["x", "y"]
