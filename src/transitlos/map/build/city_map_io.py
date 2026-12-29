"""Writing the city popup and freeing memory after the tiles are built."""
from __future__ import annotations
import ctypes
import gc
import os
from typing import Dict
import geopandas as gpd
import numpy as np
import pandas as pd
from .fields import (
    _stats_count_fields,
    _stats_field_candidates,
)


def _trim_malloc() -> None:
    """`gc.collect()` + glibc `malloc_trim(0)`.

    Real 2026-08-26 Boston OOM fix, part 2: freeing a shape's
    `GeoHierarchy` data (`gc.collect()`, including the one already inside
    `HierarchyMap.build(free_level_data=True)`) drops the Python-level
    references, but glibc's allocator does not generally hand freed heap
    memory back to the OS on its own -- fragmented arenas from millions of
    small Polars/numpy/shapely allocations stay resident as RSS regardless.
    Confirmed live: after switching `build_city_map` to build+free each
    shape (hexagons/circles/census/streets) one at a time instead of all
    at once, Boston's RSS climb became smoother/more gradual but still
    monotonically climbed to the same ~14-15GB peak and got OOM-killed --
    i.e. `gc.collect()` alone was freeing Python objects without actually
    shrinking the process's memory footprint. `ctypes.CDLL(None).malloc_trim(0)`
    (glibc-only; a no-op ImportError/AttributeError anywhere else, e.g. a
    non-glibc libc, is swallowed) asks the allocator to release contiguous
    free pages back to the OS, which is exactly what's needed between
    shapes here. Safe to call unconditionally -- it never frees live data,
    only unused arena pages.
    """
    gc.collect()
    try:
        libc = ctypes.CDLL(None)
        libc.malloc_trim(0)
    except (OSError, AttributeError):
        pass


def write_city_popup9(out_html_abs: str, cells9: gpd.GeoDataFrame, stats_by_area: Dict[str, gpd.GeoDataFrame]) -> str:
    """`results/popup9/` of a city map (transitlos.map.popup_cells): the populated res-9 cells with the stats panel's columns, and per
    analysis area (urban area, metro area, municipality, city core: a res-9 cell belongs to an area when its res-8 parent does) the
    quantile tables of the popup's percentiles. The cells also go to `results/map_inputs_checkpoint/popup9_cells.parquet` for the
    all-cities table of the combined map (`world_quantiles9.json`).

    Args:
        out_html_abs: Absolute path of the city's ``map.html``.
        cells9: Res-9 cells with the map's columns.
        stats_by_area: ``{area: GeoDataFrame}`` of the stats panel.

    Returns:
        The ``popup9`` folder.
    """
    import h3 as _h3

    from ..popup_cells import write_popup_cells

    finest = next(iter(stats_by_area.values()))
    fields = list(dict.fromkeys(["level_of_service", "population"] + _stats_field_candidates(finest) + _stats_count_fields(_stats_field_candidates(finest))))
    df = pd.DataFrame(cells9.drop(columns="geometry", errors="ignore"))
    pop = pd.to_numeric(df["population"], errors="coerce").fillna(0) if "population" in df.columns else pd.Series(1.0, index=df.index)
    df = df[pop > 0].reset_index(drop=True)
    cols = [f for f in fields if f in df.columns and pd.api.types.is_numeric_dtype(df[f])]
    ids = df["h3_cell"].astype(str).to_numpy()
    par8 = pd.Series([_h3.cell_to_parent(c, 8) for c in ids], dtype=object)
    scopes = {}
    for area, g in stats_by_area.items():
        if "h3_cell" not in g.columns:
            continue
        member = par8.isin(set(g["h3_cell"].astype(str))).to_numpy()   # hashed: np.isin compares text ids pair by pair
        scopes[area] = np.where(member, "all", None).astype(object)
    results_dir = os.path.join(os.path.dirname(out_html_abs), "results")
    import shutil

    shutil.rmtree(os.path.join(results_dir, "popup9"), ignore_errors=True)
    out = write_popup_cells(df[["h3_cell"] + cols], results_dir, scopes, wide=tuple(scopes), cols=cols)
    ck = os.path.join(results_dir, "map_inputs_checkpoint")
    os.makedirs(ck, exist_ok=True)
    df[cols].astype("float32").to_parquet(os.path.join(ck, "popup9_cells.parquet"))
    return out
