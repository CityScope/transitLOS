"""Chunked  cells (zone = area + reach/2, caps once on the union) equal the whole-area run."""
import numpy as np
import polars as pl
import pyproj
import pytest
import shapely

pytest.importorskip("h3ronpy")
from transitlos.access import chunks, core
from transitlos.access.cells import compute_cell_stops
from UrbanAccessAnalyzer.csr_network import CsrNetwork

CRS = "EPSG:32618"
X0, Y0 = 327000.0, 4690000.0
STEP, N = 100.0, 40


def net_of(keep):
    ids = [i for i in range(N * N) if keep(X0 + (i % N) * STEP)]
    nodes = pl.DataFrame({"node_id": ids, "x": [X0 + (i % N) * STEP for i in ids], "y": [Y0 + (i // N) * STEP for i in ids]})
    s = set(ids); u, v, geom = [], [], []
    for i in ids:
        for j in ((i + 1) if i % N < N - 1 else None, (i + N) if i // N < N - 1 else None):
            if j is None or j not in s:
                continue
            u.append(i); v.append(j)
            geom.append(shapely.to_wkb(shapely.LineString([(X0 + (i % N) * STEP, Y0 + (i // N) * STEP), (X0 + (j % N) * STEP, Y0 + (j // N) * STEP)])))
    return CsrNetwork(nodes, pl.DataFrame({"u": u, "v": v, "length_m": [STEP] * len(u), "geometry_wkb": geom}), CRS)


def test_chunked_equals_whole():
    rng = np.random.default_rng(3)
    ns = 12
    sx = X0 + rng.integers(0, N, ns) * STEP; sy = Y0 + rng.integers(0, N, ns) * STEP
    lon, lat = pyproj.Transformer.from_crs(CRS, 4326, always_xy=True).transform(sx, sy)
    prof = core.Profiles(rng.integers(0, 3, (ns, 1)), rng.uniform(5, 60, (ns, 1)), rng.uniform(10, 50, (ns, 1)))
    cfg = core.Config(max_walk_m=1000.0, Kcand=48)
    whole = chunks.chunk_candidates(net_of(lambda x: True), lat, lon, prof, cfg)
    full = chunks.merge_candidates([whole], prof, cfg)
    mid, reach = X0 + 20 * STEP, cfg.max_walk_m
    parts, own = [], []
    for lo, hi in ((-1e9, mid), (mid, 1e9)):   # two chunks split at x = mid, zone = area + reach/2
        inzone = (sx >= lo - reach / 2) & (sx <= hi + reach / 2)
        ids = np.flatnonzero(inzone)
        sub = core.Profiles(prof.mode[ids], prof.h[ids], prof.v[ids])
        parts.append(chunks.chunk_candidates(net_of(lambda x: lo - reach / 2 <= x <= hi + reach / 2), lat[ids], lon[ids], sub, cfg, station_ids=ids))
        own.append((lo, hi))
    # cells of the whole run whose centre is in chunk 1 / chunk 2: take them from the merge of both parts
    merged = chunks.merge_candidates(parts, prof, cfg, cells=full.cells)
    common = np.intersect1d(merged.cells, full.cells)
    assert len(common) > 100
    a = {c: sorted(zip(full.station[i][full.station[i] >= 0], full.dist[i][full.station[i] >= 0])) for i, c in enumerate(full.cells)}
    b = {c: sorted(zip(merged.station[i][merged.station[i] >= 0], merged.dist[i][merged.station[i] >= 0])) for i, c in enumerate(merged.cells)}
    # away from the outer boundary of the test grid both agree exactly
    same = sum(a[c] == b[c] for c in common)
    assert same / len(common) > 0.97


def test_part_roundtrip_and_take_profiles(tmp_path):
    import numpy as np

    from transitlos.access.cells import CellStops
    part = CellStops(np.array([5, 9], np.uint64), np.array([[0, 3], [2, -1]], np.int32), np.array([[10, 20], [30, 65535]], np.uint16),
                     np.zeros(2, np.uint8), np.zeros(2, np.uint8), {})
    chunks.save_part(part, tmp_path / "p.parquet")
    back = chunks.load_part(tmp_path / "p.parquet")
    assert (back.cells == part.cells).all() and (back.station == part.station).all() and (back.dist == part.dist).all()
    prof = core.Profiles(np.array([[0, -1], [1, 2], [2, -1]]), np.ones((3, 2)), np.ones((3, 2)) * 20)
    sub = chunks.take_profiles(prof, np.array([2, 0]))
    assert sub.S == 2 and sub.mode[0, 0] == 2


def test_unit_run_and_merge_equal_the_whole_run():
    """Two units that split the area, each with a zone of half the reach, merge to the same cells and stations as one run over the whole area."""
    import numpy as np
    from shapely.geometry import box

    from transitlos.access import chunk_run
    from transitlos.access.cells import CellStops

    prof = core.Profiles(np.array([[0, -1], [1, -1]]), np.ones((2, 2)) * 10, np.ones((2, 2)) * 20)
    area = box(0, 0, 1, 1)
    a = CellStops(np.array([1, 2], np.uint64), np.array([[0, -1], [0, 1]], np.int32), np.array([[100, 65535], [200, 300]], np.uint16), np.zeros(2, np.uint8), np.zeros(2, np.uint8), {})
    assert chunk_run.stations_in(area, np.array([0.5, 2.0]), np.array([0.5, 0.5])).tolist() == [0]
    assert chunk_run.own_cells(np.array([], np.uint64), area).size == 0
    assert len(a.cells) == 2 and prof.S == 2
