import json
import numpy as np

from transitlos.web import rank_pack


def test_pack_layout(tmp_path):
    import h3

    cells = [h3.latlng_to_cell(42.5 + i * 0.001, 1.5, 11) for i in range(5)]
    cst = np.array([[0, 1], [0, 1], [1, -1], [0, -1], [1, 0]], np.int32)
    cdist = np.full((5, 2), 100, np.uint16)
    pop = np.array([10, 0, 5, 7, 3], np.float32)
    md = np.zeros((2, 3), np.int8); hh = np.full((2, 3), 10, np.float32); vv = np.full((2, 3), 20, np.float32); npr = np.array([3, 3], np.int32)
    out = tmp_path / "p.bin"
    hdr = rank_pack.write(out, cells, cst, cdist, pop, md, hh, vv, npr, tmp_path / "no_mask.geojson")
    assert hdr["n"] == 4 and hdr["K"] == 2 and hdr["S"] == 2 and hdr["P"] == 3 and hdr["G"] >= 1   # the empty cell is left out
    raw = out.read_bytes(); n = int(np.frombuffer(raw[:4], np.uint32)[0])
    assert json.loads(raw[4:4 + n])["n"] == 4
