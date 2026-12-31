"""Straight jumps in route shapes."""
import numpy as np
import shapely
from shapely.geometry import LineString

from transitlos.map.shape_gaps import repaired


def _road(n=60, bend=0.004):
    """A bent road of some 5 km."""
    x = np.linspace(-2.7, -2.64, n)
    return LineString(np.column_stack([x, 42.85 + bend * np.sin(np.linspace(0, np.pi, n))]))


def test_a_jump_takes_the_way_of_another_shape():
    whole = _road()
    xy = shapely.get_coordinates(whole)
    jump = LineString(np.vstack([xy[:15], xy[45:]]))
    a, b = repaired([jump, whole])
    assert shapely.hausdorff_distance(a, whole) < 0.0003 and b.equals(whole)


def test_a_jump_without_another_way_is_cut_only_on_roads_and_only_when_long():
    xy = shapely.get_coordinates(_road(120, 0.0))
    long = LineString(np.vstack([xy[:20], xy[100:]]))       # 3.3 km
    short = LineString(np.vstack([xy[:20], xy[60:]]))       # 1.6 km
    assert len(repaired([long])) == 2 and len(repaired([long], road=False)) == 1
    assert repaired([short])[0].equals(short)
