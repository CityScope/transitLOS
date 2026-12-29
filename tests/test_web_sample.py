import json

import h3
import numpy as np
import pandas as pd

from transitlos.web import sample as S


def _pack(tmp_path, nc=3000, K=4, P=2):
    rng = np.random.default_rng(0)
    ids = np.array(sorted({int(h3.latlng_to_cell(31 + rng.random() * 0.2, 121 + rng.random() * 0.2, 11), 16) for _ in range(nc)}), dtype=np.uint64)
    nc = len(ids)
    ll = np.array([h3.cell_to_latlng(format(int(i), "x"))[::-1] for i in ids], dtype=np.float32)
    pop = rng.poisson(20, nc).astype(np.float32)
    counts = np.column_stack([pop, pop * 0.2]).astype(np.float32)
    ll.tofile(tmp_path / "cell_ll.bin")
    ids.astype("<u8").tofile(tmp_path / "cell_h3.bin")
    counts.tofile(tmp_path / "cell_counts.bin")
    rng.integers(0, 5, (nc, K)).astype(np.int32).tofile(tmp_path / "cell_station.bin")
    rng.integers(0, 900, (nc, K)).astype(np.uint16).tofile(tmp_path / "cell_dist.bin")
    rng.uniform(3, 30, 5 * P).astype(np.float32).tofile(tmp_path / "stop_h.bin")
    (tmp_path / "meta.json").write_text(json.dumps({"nc": nc, "K": K, "P": P, "S": 5, "has_ll": True, "has_ids": True, "count_columns": ["population", "under18"]}))
    return ids, pop


def test_sample_keeps_totals_and_is_small(tmp_path):
    ids, pop = _pack(tmp_path)
    table = pd.DataFrame({"h3_cell": [format(int(h3.cell_to_parent(format(int(i), "x"), 10), 16), "x") for i in ids], "population": pop, "share_x": 0.3})
    table = table.drop_duplicates("h3_cell")
    m = S.write_pack(tmp_path, n=200, table=table, write_table=True)
    assert m["nc"] == 200 and m["sample"] and m["full_nc"] == len(ids)
    c = np.fromfile(tmp_path / "sample" / "cell_counts.bin", dtype=np.float32).reshape(200, 2)
    assert abs(c[:, 0].sum() - pop.sum()) < 1e-3 * pop.sum()
    assert [t["name"] for t in m["table"]] == ["population", "share_x"]
    q = np.fromfile(tmp_path / "sample" / "table.bin", dtype=np.uint16).reshape(200, 2)
    assert q.shape == (200, 2)


def test_sample_returns_all_cells_when_few(tmp_path):
    _pack(tmp_path, nc=50)
    m = S.write_pack(tmp_path, n=10_000)
    assert m["nc"] == m["full_nc"]


def test_h3_parent_matches_library():
    cells = [h3.latlng_to_cell(31.2 + i * 0.01, 121.4 + i * 0.013, 11) for i in range(50)]
    ids = np.array([int(c, 16) for c in cells], dtype=np.uint64)
    for r in (7, 9):
        assert [format(int(p), "x") for p in S.h3_parent(ids, r)] == [h3.cell_to_parent(c, r) for c in cells]
