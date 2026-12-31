"""Straight jumps in the shapes of a route: where the feed left out the points of a stretch, the line cuts across blocks and fields."""
from __future__ import annotations

from typing import List, Optional, Sequence

import numpy as np
import shapely
from shapely.geometry import LineString
from shapely.ops import substring

JUMP_M = 1000.0     # a piece between two points this long may be a jump
BROKEN_M = 3000.0   # a road is never this long without a bend: a jump, whatever the other shapes say
NEAR_M = 60.0       # another shape of the route passes both ends of the jump this close
DETOUR = 2.5        # its way between them is at most this many times the jump


def _way(a: np.ndarray, b: np.ndarray, others: Sequence[LineString]) -> Optional[np.ndarray]:
    """The shortest way from ``a`` to ``b`` along one of the other shapes, without such a jump itself."""
    p, q, straight = shapely.Point(a), shapely.Point(b), float(np.hypot(*(b - a)))
    best = None
    for line in others:
        if line.distance(p) > NEAR_M or line.distance(q) > NEAR_M:
            continue
        way = substring(line, line.project(p), line.project(q))
        if way.geom_type != "LineString" or not 0.9 * straight <= way.length <= DETOUR * straight:
            continue
        xy = shapely.get_coordinates(way)
        if np.hypot(*np.diff(xy, axis=0).T).max() <= JUMP_M and (best is None or way.length < best.length):
            best = way
    return None if best is None else shapely.get_coordinates(best)


def repaired(lines: Sequence[LineString], road: bool = True) -> List[LineString]:
    """The shapes of one route (WGS84) without their jumps.

    A jump takes the way of another shape of the route between the same points. One without such a way is cut out when it is
    longer than ``BROKEN_M`` on a road; a shorter one can be a straight road and stays.

    Args:
        lines: Shapes of the route.
        road: The route runs on roads: rails and ferries can be straight for long.
    """
    if not lines:
        return []
    k = np.array([111320 * np.cos(np.radians(shapely.get_coordinates(lines[0])[0, 1])), 110950.0])
    metres = [shapely.transform(line, lambda c: c * k) for line in lines]
    out: List[LineString] = []
    for i, line in enumerate(metres):
        xy = shapely.get_coordinates(line)
        step = np.hypot(*np.diff(xy, axis=0).T)
        jumps = np.flatnonzero(step > JUMP_M)
        if not len(jumps):
            out.append(lines[i])
            continue
        others, parts, start = [m for j, m in enumerate(metres) if j != i], [], 0
        run: List[np.ndarray] = []
        for j in jumps:
            run.append(xy[start:j + 1])
            start = j + 1
            way = _way(xy[j], xy[j + 1], others)
            if way is not None:
                run.append(way)
            elif road and step[j] > BROKEN_M:
                parts.append(np.vstack(run))
                run = []
        run.append(xy[start:])
        parts.append(np.vstack(run))
        out += [LineString(p / k) for p in parts if len(p) > 1]
    return out
