"""Who a line serves, to share its vehicles and costs over the areas it runs through: a line of several municipalities, or of any other areas, costs each of them the part of the people it serves who live
there, so the parts of all areas add up to the line.

    share = line_shares(stations_of_cells, stations_of_lines, people, area_of_cells, n_areas)      # sparse matrix, lines x areas
    vehicles_by_area = share.T @ vehicles_of_lines
"""
from __future__ import annotations

from typing import Sequence

import numpy as np
from scipy import sparse

CHUNK = 500      # lines at a time


def line_shares(stations: np.ndarray, lines: Sequence, people: np.ndarray, area: np.ndarray, n_areas: int) -> sparse.csr_matrix:
    """The part of the people of every line who live in every area.

    Args:
        stations: Stations in reach of every cell, ``(cells, K)``, -1 = none.
        lines: The stations of every line.
        people: People of every cell.
        area: Area of every cell, -1 = none (its people count in the line, so the areas add up to less than 1).
        n_areas: Number of areas.

    Returns:
        ``(lines, areas)``. A line without people in reach is shared by its cells; one without cells has no part anywhere.
    """
    stations, area, people = np.asarray(stations), np.asarray(area, np.int64), np.asarray(people, float)
    cells, own = len(stations), [np.asarray(x, np.int64) for x in lines]
    n = int(max(stations.max(initial=-1), max((x.max(initial=-1) for x in own), default=-1))) + 1
    c, k = np.nonzero(stations >= 0)
    near = sparse.csr_matrix((np.ones(len(c), np.int32), (stations[c, k], c)), shape=(n, cells))
    inside = np.flatnonzero(area >= 0)
    member = sparse.csr_matrix((np.ones(len(inside)), (inside, area[inside])), shape=(cells, n_areas))
    out = []
    for i in range(0, len(own), CHUNK):
        some = own[i:i + CHUNK]
        served = (sparse.csr_matrix((np.ones(sum(map(len, some)), np.int32), (np.repeat(np.arange(len(some)), [len(x) for x in some]), np.concatenate(some))), shape=(len(some), n)) @ near).astype(float)
        served.data = people[served.indices]      # each cell once, however many stations of the line it reaches
        empty = np.asarray(served.sum(1)).ravel() <= 0
        served.data[np.repeat(empty, np.diff(served.indptr))] = 1.0
        total = np.asarray(served.sum(1)).ravel()
        part = sparse.diags(1.0 / np.where(total > 0, total, 1.0)) @ (served @ member)
        part.eliminate_zeros()
        out.append(part)
    return sparse.vstack(out, "csr") if out else sparse.csr_matrix((0, n_areas))


def overlapping(masks: np.ndarray) -> tuple:
    """``(area of every cell, matrix)`` of areas that overlap (``masks``: areas x cells): the cells in the same set of areas are one area, and ``shares @ matrix`` are the shares of the areas given."""
    sets, code = np.unique(np.asarray(masks, bool), axis=1, return_inverse=True)
    return code.ravel(), sets.T.astype(float)
