"""The statistics of a map's areas under several scorings and scenarios: the correlations with the census and the density curves of ``stats_payload``, each area and level of service on its own core.

    runs = {("Fit", "base"): level, ("Fit", "dial"): level2}                       # level of service (0-100) of every row of the areas' tables
    out = area_statistics({"metro": gdf, "core": gdf2}, fields, runs, link)         # {("Fit", "base", "metro"): {"correlation", "equity_curve", "potential", ...}}
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from functools import partial
from multiprocessing import get_context
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from .stats_payload import correlation_payload, density_field, equity_curve, own_density

_held: dict = {}


def _hold(tables: dict, fields: list, link: Optional[dict], labels: Optional[Mapping[str, int]] = None) -> None:
    _held.update(tables=tables, fields=fields, link=link, labels=labels)


def one_area(gdf: pd.DataFrame, fields: Sequence[str], link: Optional[dict] = None, labels: Optional[Mapping[str, int]] = None) -> Optional[dict]:
    """The statistics of one table with ``level_of_service``; None when it has no cell with a level.

    Returns:
        ``{"correlation", "equity_curve", "cells", "people", "density_field", "mean_los", "people_by_flag"}``.
    """
    from ...scoring.share_link import share_of
    from ...stats import potential

    gdf = gdf[np.isfinite(gdf["level_of_service"])]
    if not len(gdf):
        return None
    share = partial(share_of, link=link) if link else None
    field, w, level = density_field(gdf), gdf["population"].to_numpy(float), gdf["level_of_service"].to_numpy(float)
    unbuildable = gdf["unbuildable_share"].to_numpy(float) if "unbuildable_share" in gdf.columns else None
    curve, people = equity_curve(gdf, share), None
    fit = potential.fit_potential(gdf[field].to_numpy(float), level, w, share_of_los=share, unbuildable=unbuildable, own_density=own_density(gdf, field)) if field else None
    flags = potential.potential_flags(gdf[field].to_numpy(float), level, fit, unbuildable=unbuildable, own_density=own_density(gdf, field)) if fit else None
    if flags is not None:
        people = {k: float(w[flags == k].sum()) for k in ("more_transit", "more_housing")}
    return {"correlation": correlation_payload(gdf, list(fields), labels), "equity_curve": curve, "cells": int(len(gdf)),
            "people": float(np.nansum(w)), "density_field": field, "mean_los": float(np.average(level, weights=np.where(w > 0, w, 1e-9))), "people_by_flag": people}


def _task(area: str, level: np.ndarray) -> Optional[dict]:
    return one_area(_held["tables"][area].assign(level_of_service=level), _held["fields"], _held["link"], _held["labels"])


def area_statistics(tables: Mapping[str, pd.DataFrame], fields: List[str], runs: Mapping[tuple, np.ndarray], link: Optional[dict] = None, workers: int = 4, labels: Optional[Mapping[str, int]] = None) -> Dict[Tuple, Optional[dict]]:
    """:func:`one_area` of every area under every run.

    Args:
        tables: ``{area: table}`` with ``h3_cell``, ``population``, the density and census columns; its index is the row of the cell in the levels.
        fields: The census columns.
        runs: ``{key: level of service of every row}``.
        link: Relation from level of service to transit share (``scoring.share_link``).
        workers: Processes (1 = this one).
        labels: Resolution label of the columns (``native_resolution.column_labels``).

    Returns:
        ``{(*key, area): statistics}``.
    """
    tables = {a: pd.DataFrame(t.drop(columns=["geometry"], errors="ignore")) for a, t in tables.items()}
    jobs = [(key, a, np.asarray(level)[t.index.to_numpy()]) for key, level in runs.items() for a, t in tables.items()]
    jobs.sort(key=lambda j: -len(j[2]))      # the largest first, so that none is left alone at the end
    if workers <= 1:
        _hold(tables, fields, link, labels)
        done = [_task(a, level) for _, a, level in jobs]
        _held.clear()
    else:
        with ProcessPoolExecutor(min(workers, len(jobs)), mp_context=get_context("spawn"), initializer=_hold, initargs=(tables, fields, link, labels)) as pool:
            done = list(pool.map(_task, *zip(*((a, level) for _, a, level in jobs))))
    out = {(*key, a): r for (key, a, _), r in zip(jobs, done)}
    return {(*key, a): out[(*key, a)] for key in runs for a in tables}
