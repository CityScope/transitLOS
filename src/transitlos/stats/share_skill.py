"""How well a score (curves or a statistical model) predicts the share of commuters on transit, by service class."""
from __future__ import annotations

import numpy as np
import pandas as pd
from pycensus.stats.metrics import binomial_deviance, calibration, deviance_skill, weighted_r2_score

CLASSES = {0: "bus", 1: "tram", 2: "rail"}


def service_class(rail_share_800: np.ndarray, rail_best_headway: np.ndarray, n_items: np.ndarray, rail_min_share: float = 0.05, rail_max_headway: float = 120.0) -> np.ndarray:
    """Service class of a unit: ``rail`` (rail within 800 m for enough people and a frequent line), ``bad`` (other service) or ``none``.

    Args:
        rail_share_800: Share of the unit's people with a rail station within 800 m.
        rail_best_headway: Best rail headway in minutes (NaN if none).
        n_items: Number of service items reaching the unit (0 = no service).
        rail_min_share: Minimum rail share for the rail class.
        rail_max_headway: Maximum headway for the rail class.

    Returns:
        Array of strings "rail", "bad", "none".

    Example:
        >>> service_class(np.array([.5, 0, 0]), np.array([20., np.nan, np.nan]), np.array([5, 3, 0])).tolist()
        ['rail', 'bad', 'none']
    """
    rail = (np.asarray(rail_share_800, float) >= rail_min_share) & (np.asarray(rail_best_headway, float) <= rail_max_headway)
    return np.where(np.asarray(n_items) == 0, "none", np.where(rail, "rail", "bad"))


def class_report(share: np.ndarray, pred: np.ndarray, w: np.ndarray, classes: np.ndarray) -> pd.DataFrame:
    """R2, deviance skill and calibration of predicted transit shares, overall and per class.

    Args:
        share: Observed transit share of commuters.
        pred: Predicted share.
        w: Weights (workers).
        classes: Class label per row (see ``service_class``).

    Returns:
        Rows (class, n, r2, skill, calibration) with ``all`` first.

    Example:
        >>> s = np.array([.1, .2, .3, .4]); class_report(s, s, np.ones(4), np.array(["bad", "bad", "rail", "rail"])).loc[0, "class"]
        'all'
    """
    share, pred, w, classes = (np.asarray(a) for a in (share, pred, w, classes))
    rows = []
    for c in ["all"] + sorted(set(classes.tolist())):
        m = np.ones(len(share), bool) if c == "all" else classes == c
        if m.sum() < 3:
            continue
        rows.append({"class": c, "n": int(m.sum()), "r2": weighted_r2_score(share[m], pred[m], w[m]),
                     "skill": deviance_skill(share[m], pred[m], w[m]), "calibration": calibration(share[m], pred[m], w[m])})
    return pd.DataFrame(rows)


def low_share_report(trips: np.ndarray, n: np.ndarray, pred: np.ndarray, w: np.ndarray, mode_class: np.ndarray, lo: float = 0.005, hi: float = 0.06,
                     min_units: int = 50) -> pd.DataFrame:
    """Precision where transit is small: only units whose PREDICTED share lies in [lo, hi] (selecting on the observed share would bias the calibration).

    Args:
        trips: Transit commuters (count) per unit.
        n: Commuters per unit.
        pred: Predicted share.
        w: Unit weight (e.g. 1 or population); multiplied by ``n`` inside the deviance.
        mode_class: 0 bus-only, 1 bus+tram, 2 rail.
        lo: Lower predicted share.
        hi: Upper predicted share.
        min_units: Smallest group reported.

    Returns:
        Rows (class, units, skill, calibration, logit_mae): skill = 1 - deviance / deviance of the class's pooled rate; calibration = pooled predicted / observed;
        logit_mae = weighted mean |logit(pred) - logit(smoothed observed)|.

    Example:
        >>> rng = np.random.default_rng(0); n = np.full(200, 500.); p = rng.uniform(.01, .05, 200); k = rng.binomial(500, p).astype(float)
        >>> low_share_report(k, n, p, np.ones(200), np.zeros(200)).loc[0, "class"]
        'bus'
    """
    trips, n, pred, w, mode_class = (np.asarray(a, float) for a in (trips, n, pred, w, mode_class))
    ok = n > 0
    share = trips / np.maximum(n, 1)
    rows = []
    for k, name in CLASSES.items():
        m = ok & (mode_class == k) & (pred > lo) & (pred < hi)
        if m.sum() < min_units:
            continue
        ww = w[m] * n[m]
        q = (trips[m] + 0.5) / (n[m] + 1)
        logit = lambda p: np.log(p / (1 - p))
        rows.append({"class": name, "units": int(m.sum()), "skill": deviance_skill(share[m], pred[m], ww), "calibration": calibration(share[m], pred[m], ww),
                     "logit_mae": float((ww / ww.sum() * np.abs(logit(np.clip(pred[m], 1e-4, 1 - 1e-4)) - logit(q))).sum())})
    return pd.DataFrame(rows)


__all__ = ["service_class", "class_report", "low_share_report", "binomial_deviance"]
