"""Are fitted score curves the same from different random starts, in different places and with different amounts of data?"""
from __future__ import annotations

import numpy as np
import pandas as pd

CurveSet = dict[str, dict[str, float]]


def curve_vector(curves: CurveSet, anchors: dict[str, str]) -> np.ndarray:
    """All curves as one vector of log values, each normalised at its anchor point (so only the shape counts, not the scale).

    Args:
        curves: Curve name -> {x as text: value}, e.g. ``{"headway": {"5": .9, "10": .7}, "speed": {...}}``.
        anchors: Curve name -> x (text) where its value is the reference, e.g. ``{"headway": "10", "speed": "20"}``.

    Returns:
        1-D array (all points of all curves, in the order of ``curves``).

    Example:
        >>> curve_vector({"h": {"5": 2.0, "10": 1.0}}, {"h": "10"}).round(3).tolist()
        [0.693, 0.0]
    """
    return np.concatenate([np.log(np.array(list(c.values()), float)) - np.log(c[anchors[k]]) for k, c in curves.items()])


def curve_distance(a: np.ndarray, b: np.ndarray) -> float:
    """Root-mean-square difference of two curve vectors (log units; 0.1 = about 10 % apart on average).

    Args:
        a: Curve vector.
        b: Curve vector.

    Returns:
        Distance.
    """
    return float(np.sqrt(np.mean((np.asarray(a) - np.asarray(b)) ** 2)))


def start_spread(losses: np.ndarray, vectors: np.ndarray, tol: float = 0.001) -> dict:
    """Spread of the fits that start from different random initial values.

    Args:
        losses: Final loss of every start.
        vectors: Curve vector of every start (starts x points).
        tol: Starts within this relative loss of the best count as equally good.

    Returns:
        dict starts, near_best, loss_range (relative), max_distance (all starts), max_distance_near_best (equally good starts: > 0 = the curves are not identified).

    Example:
        >>> start_spread(np.array([1.0, 1.0]), np.array([[0., 1.], [0., 1.]]))["max_distance_near_best"]
        0.0
    """
    L = np.asarray(losses, float)
    V = np.asarray(vectors, float)
    ok = L <= L.min() * (1 + tol)

    def widest(M: np.ndarray) -> float:
        return max((curve_distance(M[i], M[j]) for i in range(len(M)) for j in range(i)), default=0.0)

    return {"starts": len(L), "near_best": int(ok.sum()), "loss_range": float((L.max() - L.min()) / abs(L.min())), "max_distance": widest(V), "max_distance_near_best": widest(V[ok])}


def place_summary(places: pd.DataFrame, size: str = "n_units", distance: str = "distance_to_national", gain: str = "gain_fit_alone", own_spread: str = "own_spread",
                  bins: tuple[float, ...] = (0, 20000, np.inf)) -> pd.DataFrame:
    """Stability by data size: do small places give unstable curves?

    Args:
        places: One row per place (region, state, metro, random group) with its size, curve distance to the national fit, gain from fitting alone and spread between its own starts.
        size: Column with the number of units (e.g. block groups).
        distance: Column with the distance of the place's best curves to the national curves.
        gain: Column with the relative loss gain of fitting the place alone (national loss on the place's data vs local loss).
        own_spread: Column with the spread between the place's own near-best starts.
        bins: Size bin edges.

    Returns:
        Per size bin: places, median and 90th percentile distance, median gain, median own spread; plus the Spearman correlation of size with gain in ``attrs["size_gain_spearman"]``.
    """
    b = pd.cut(places[size], list(bins), right=False)
    out = places.groupby(b, observed=True).agg(places=(size, "size"), median_distance=(distance, "median"), p90_distance=(distance, lambda x: float(np.quantile(x, .9))),
                                                 median_gain=(gain, "median"), median_own_spread=(own_spread, "median"))
    out.attrs["size_gain_spearman"] = float(places[[size, gain]].corr(method="spearman").iloc[0, 1])
    return out
