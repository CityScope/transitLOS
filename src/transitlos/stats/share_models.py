"""Statistical models as a benchmark for the score curves: predict the transit share of commuters from stop-list summaries and census controls on whole held-out metros.

Not imported by ``transitlos.scoring`` (needs numpy, pandas, lightgbm and ``pycensus.stats``); import it explicitly:
``from transitlos.scoring import share_models``.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from pycensus.stats.metrics import weighted_r2_score

PARAMS = dict(objective="cross_entropy", n_estimators=500, learning_rate=0.05, num_leaves=31, min_child_samples=100, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
              verbose=-1, n_jobs=8)


def heldout_share_predictions(X: pd.DataFrame, share: np.ndarray, w: np.ndarray, groups: np.ndarray, folds: int = 5, params: dict | None = None,
                              random_split: bool = False) -> np.ndarray:
    """Boosted predictions of the transit share (cross-entropy loss, weights = workers) for rows whose whole metro was left out.

    Args:
        X: Features (stop-list summaries, density, income, ...); categorical columns allowed.
        share: Observed transit share of commuters in [0, 1].
        w: Weights (workers).
        groups: Metro per row.
        folds: Number of folds.
        params: LightGBM parameters (default ``PARAMS``).
        random_split: Split rows at random instead of by metro (shows what a metro effect could add inside known metros).

    Returns:
        Array of held-out predicted shares.
    """
    import lightgbm as lgb
    from sklearn.model_selection import GroupKFold, KFold
    share, w = np.asarray(share, float), np.asarray(w, float)
    gi = pd.factorize(np.asarray(groups))[0]
    it = KFold(folds, shuffle=True, random_state=0).split(X) if random_split else GroupKFold(folds).split(X, share, gi)
    pred = np.zeros(len(share))
    for tr, te in it:
        pred[te] = lgb.LGBMRegressor(**(params or PARAMS)).fit(X.iloc[tr], share[tr], sample_weight=w[tr]).predict(X.iloc[te])
    return pred


def block_ablation(X: pd.DataFrame, share: np.ndarray, w: np.ndarray, groups: np.ndarray, blocks: dict[str, list[str]], params: dict | None = None) -> pd.DataFrame:
    """What each block of inputs adds: refit without it and compare the held-out R2.

    Args:
        X: All features.
        share: Observed share.
        w: Weights.
        groups: Metro per row.
        blocks: Block name -> its columns (e.g. ``{"service": [...], "density": [...], "income": [...]}``).
        params: LightGBM parameters.

    Returns:
        Rows (dropped, r2, r2_loss) with the full model's R2 in ``attrs["r2_full"]``.
    """
    share, w = np.asarray(share, float), np.asarray(w, float)
    full = weighted_r2_score(share, heldout_share_predictions(X, share, w, groups, params=params), w)
    rows = []
    for b, cols in blocks.items():
        r2 = weighted_r2_score(share, heldout_share_predictions(X.drop(columns=cols), share, w, groups, params=params), w)
        rows.append({"dropped": b, "r2": r2, "r2_loss": full - r2})
    out = pd.DataFrame(rows).sort_values("r2_loss", ascending=False).reset_index(drop=True)
    out.attrs["r2_full"] = full
    return out
