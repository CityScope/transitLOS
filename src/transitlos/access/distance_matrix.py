"""The ``distance_matrix`` that ``AccessibilityAnalyzer.run`` expects, built from transitlos' decay ``D(t; stop_score)``.

It replaces ``default_distance_matrix``, whose own falloff would count the walk decay twice. ``D`` depends on the mode
(``t0_base``), so one call serves one ``mode``: run a mixed stop table once per mode and keep the best score per edge
(:mod:`.level_of_service`). The highest ``stop_score`` present only picks the distance columns (its curve reaches
farthest, so no stop's ``D = 0.05`` falls beyond them); each stop is still evaluated with its own score.

Discretisation, to run as few isochrones as possible:

* levels are rounded up onto ``0.0, 0.1, ..., 1.0`` (``ceil_to_grid``), in the matrix and on the final edges;
* distances are where ``walk_decay`` reaches the middle of each grid band (0.05, 0.15, ..., 0.95);
* stop scores that give the same rounded output at every distance share one row (``bucket_map``).

Row order does not matter: ``UrbanAccessAnalyzer`` processes the best level first and keeps the best per node.
"""

from __future__ import annotations

import math
from typing import Sequence

import numpy as np
import polars as pl

from transitlos.scoring.accessibility_score import accessibility_score
from transitlos.scoring.defaults import REGIONS
from transitlos.scoring.walk_access import walk_time_for_decay
from transitlos.scoring._warnings import warn_if_unvalidated_region

#: Output grid this project discretizes every level_of_service onto.
OUTPUT_GRID_STEP = 0.1


def ceil_to_grid(value: float, step: float = OUTPUT_GRID_STEP) -> float:
    """Ceiling-round a scalar level_of_service onto the `{0, step, 2*step, ..., 1.0}` grid.

    E.g. `ceil_to_grid(0.91) == 1.0`, `ceil_to_grid(0.0) == 0.0`,
    `ceil_to_grid(0.30) == 0.3` (exact multiples are not pushed to the next
    tier -- the small epsilon subtraction guards against float error like
    `0.3 / 0.1 == 2.9999999999999996` incorrectly ceiling-ing to 0.4).

    Args:
        value: The raw level_of_service, expected in `[0, 1]` (any
            floating-point overshoot just above 1.0 is clipped to the
            grid's max).
        step: Grid spacing. Defaults to `OUTPUT_GRID_STEP` (0.1).

    Returns:
        A float on the grid, clipped to `[0.0, 1.0]`.
    """
    return float(min(1.0, max(0.0, math.ceil(value / step - 1e-9) * step)))


def ceil_to_grid_array(values: np.ndarray, step: float = OUTPUT_GRID_STEP) -> np.ndarray:
    """Vectorized `ceil_to_grid`, for a final safety-net pass over a whole level_of_service column.

    Args:
        values: Scores.
        step: Grid step.

    Returns:
        Scores rounded up to the grid, clipped to [0, 1].
    """
    arr = np.asarray(values, dtype=float)
    out = np.ceil(arr / step - 1e-9) * step
    return np.clip(out, 0.0, 1.0).round(6)


def _target_grid_midpoints() -> list[float]:
    """10 target D(t)-equivalent access-score values: midpoints of each 0.1-wide output tier."""
    return [round(0.05 + OUTPUT_GRID_STEP * i, 2) for i in range(10)]


def _distance_steps(
    reference_score: float, mode: str, region: str, max_distance_m: float | None
) -> tuple[list[float], list[float]]:
    """Walk times (min) and distances (m) of the matrix columns, ascending."""
    params = REGIONS[region]
    t_plateau = params.t_plateau_distance_m / params.walking_speed_mps / 60.0
    times_min = sorted({t_plateau} | {
        walk_time_for_decay(target, reference_score, mode, region=region)
        for target in _target_grid_midpoints()
    })
    # 6 decimals: coarser rounding could move a cell across a grid boundary.
    distance_steps_m = [round(t * params.walking_speed_mps * 60.0, 6) for t in times_min]

    if max_distance_m is not None:
        kept = [(t_m, d_m) for t_m, d_m in zip(times_min, distance_steps_m) if d_m <= max_distance_m]
        times_min = [t_m for t_m, _ in kept]
        distance_steps_m = [d_m for _, d_m in kept]
        if not distance_steps_m or distance_steps_m[-1] < max_distance_m:
            times_min.append(max_distance_m / params.walking_speed_mps / 60.0)
            distance_steps_m.append(round(float(max_distance_m), 6))
    return times_min, distance_steps_m


def _score_buckets(
    scores: np.ndarray, times_min: list[float], distance_steps_m: list[float], mode: str, region: str
) -> tuple[dict[float, float], list[dict]]:
    """``{score: bucket score}`` and matrix rows; ``scores`` ascending."""
    def signature(s: float) -> tuple[float, ...]:
        return tuple(ceil_to_grid(accessibility_score(s, t_min, mode, region=region)) for t_min in times_min)

    # Each stop is evaluated with its own score; only the distance columns come from the reference score.
    bucket_map: dict[float, float] = {}
    matrix_rows: list[dict] = []
    current_sig: tuple[float, ...] | None = None
    current_group: list[float] = []

    def _flush() -> None:
        if not current_group:
            return
        rep = current_group[-1]  # the bucket's highest score
        row = {"poi_score": float(rep)}
        for d_m, val in zip(distance_steps_m, current_sig):
            row[str(d_m)] = float(val)
        matrix_rows.append(row)
        for cs in current_group:
            bucket_map[float(cs)] = float(rep)

    for s in scores:
        sig = signature(s)
        if sig != current_sig:
            _flush()
            current_sig = sig
            current_group = [s]
        else:
            current_group.append(s)
    _flush()
    return bucket_map, matrix_rows


def build_intelligent_distance_matrix(
    stop_scores: Sequence[float],
    mode: str,
    region: str = "global",
    max_distance_m: float | None = None,
) -> tuple[pl.DataFrame, dict[float, float], list[float]]:
    """Distance matrix and score buckets from the walk decay of one mode.

    The distances are where the decay of the best score crosses the middle of
    each output tier. Scores with the same ceiling values at all of them share
    a bucket.

    Args:
        stop_scores: Stop scores of one mode; only positive ones are used.
        mode: ``"bus"``, ``"rail"`` or ``"tram"``.
        region: Scoring region.
        max_distance_m: Longest walk, added as the last step.

    Returns:
        ``(distance_matrix, bucket_map, distance_steps_m)``: ``poi_score``
        plus one column per distance, ``{score: bucket score}``, and the
        distances in metres.
    """
    warn_if_unvalidated_region(region)
    scores = np.unique(np.asarray(
        [s for s in stop_scores if s is not None and not (isinstance(s, float) and math.isnan(s)) and s > 0],
        dtype=float,
    ))
    if len(scores) == 0:
        return pl.DataFrame({"poi_score": []}), {}, []

    params = REGIONS[region]

    # Columns follow the highest score (longest reach); each score fills its own cells.
    times_min, distance_steps_m = _distance_steps(float(np.max(scores)), mode, region, max_distance_m)
    bucket_map, matrix_rows = _score_buckets(scores, times_min, distance_steps_m, mode, region)

    distance_matrix = pl.DataFrame(matrix_rows) if matrix_rows else pl.DataFrame({"poi_score": []})
    return distance_matrix, bucket_map, distance_steps_m
