"""Which hexagons count, and how far from a street (transitlos.access.land_cells)."""
import h3
import numpy as np
import shapely

from transitlos.access.land_cells import BUILT_M, OPEN_M, LandCells, covered_cells, polygon_cells


def ids(cells):
    return np.array(sorted(int(c, 16) for c in cells), np.uint64)


def test_built_open_and_water():
    middle = h3.latlng_to_cell(40.4, -3.7, 11)
    lon, lat = h3.cell_to_latlng(middle)[::-1]
    lake = shapely.Point(lon, lat).buffer(0.003)
    around = ids(h3.grid_disk(middle, 15))
    centre, most = polygon_cells([lake], 11), covered_cells([lake], around, 11)
    part = {c: shapely.Polygon([p[::-1] for p in h3.cell_to_boundary(f"{int(c):x}")]) for c in around}
    part = {c: g.intersection(lake).area / g.area for c, g in part.items()}
    assert {c for c, s in part.items() if s > 0.75} <= set(most) <= {c for c, s in part.items() if s > 0.65}      # 49 parts: a few hundredths of error
    shore = np.setdiff1d(centre, most)[:2]                 # its centre in the water, less than 70 % of it
    land = ids([h3.latlng_to_cell(40.45, -3.7, 11), h3.latlng_to_cell(40.46, -3.7, 11)])
    limit = LandCells(built=np.r_[shore[:1], ids([middle]), land[:1]], water_centre=centre, water_most=most)
    assert limit(np.r_[ids([middle]), shore, land]).tolist() == [-1.0, BUILT_M, -1.0, BUILT_M, OPEN_M]


def test_what_is_near_a_building_is_shown_and_reaches_farther():
    middle = h3.latlng_to_cell(40.4, -3.7, 11)
    ring = ids(h3.grid_ring(middle, 1))
    wet, dry = ring[:1], ring[1:2]
    limit = LandCells(built=ids([middle]), water_centre=wet, water_most=[], near=np.r_[wet, dry])
    assert limit.shown.tolist() == sorted([*ids([middle]).tolist(), *dry.tolist()])
    assert limit(np.r_[wet, dry, ring[2:3]]).tolist() == [-1.0, BUILT_M, OPEN_M]
