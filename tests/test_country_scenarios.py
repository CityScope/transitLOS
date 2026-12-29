import gzip
import json

import numpy as np

from transitlos.country import scenarios as sc
from transitlos.scoring.share_link import share_of

CURVE = {"slope": 0.77, "base": 0.0}


def test_share_goal_moves_the_line_through_the_cell():
    level, share = np.array([0.0, 0.2, 0.5, 0.8]), np.array([0.01, 0.03, 0.15, 0.4])
    goal = sc.share_goal(level, share, np.full(4, 0.2), CURVE)
    assert goal[3] == 0                                     # already there
    assert (goal[:3] > level[:3]).all() and (goal <= 1).all()
    logit = lambda x: np.log(x / (1 - x))                   # noqa: E731
    lift = logit(share[2]) - logit(share_of(50.0, CURVE))
    np.testing.assert_allclose(share_of(100 * goal[2:3], CURVE, np.array([lift])), 0.2, atol=2e-3)


def test_fleet_uses_the_usual_speed_when_the_line_has_none():
    lines = [{"mode": 0, "km": 10, "th": 20, "tv": 20}, {"mode": 0, "km": 10, "th": 20, "tv": None}, {"mode": 2, "km": 10, "th": None, "tv": 40}, {"mode": 2, "km": 0, "th": 10, "tv": 40}]
    v = sc.fleet(lines)
    np.testing.assert_allclose(v, [2 * 10 / 20 * 60 * 1.15 / 20, 2 * 10 / 15 * 60 * 1.15 / 20, 0, 0])


def test_departures_are_read_by_station(tmp_path):
    r = tmp_path / "routes"
    r.mkdir()
    (tmp_path / "stop_lonlat.bin.gz").write_bytes(gzip.compress(np.zeros(6, np.float32).tobytes()))
    (r / "routes.json.gz").write_bytes(gzip.compress(json.dumps({"window": [0, 100], "routes": [{"st": [0, 2]}], "tiles": {"a": {"n": 2, "s": [2], "o": [0, 2]}, "b": {"n": 1, "s": [0], "o": [0, 1]}}}).encode()))
    for key, t in (("a", [5, 9]), ("b", [7])):
        n = len(t)
        raw = b"".join(np.asarray(x, k).tobytes() for x, k in ((np.ones(n), np.float32), (np.ones(n), np.float32), (t, np.uint16), (np.zeros(n), np.uint16), (np.zeros(n), np.uint8), (np.zeros(n), np.uint8), (np.zeros(n), np.uint8)))
        (r / f"dep_{key}.bin.gz").write_bytes(gzip.compress(raw))
    _, d, window = sc.lines_of(tmp_path)
    assert window == 100 and d["off"].tolist() == [0, 1, 1, 3] and d["t"].tolist() == [7, 5, 9]
