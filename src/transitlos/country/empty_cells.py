"""The cells of a map that no table has: nobody lives or works there. They have an id and a level of service, are drawn, and count in no mean, statistic or fit.

    write_shown(spec, code, limit)          # scoring/shown_cells.parquet, with the walking step
    score(spec, code, level)                # scoring/empty_cells.parquet, with the scores of a fit
    rows(spec, code, 9, have)               # what the hexagon tiles add
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Iterable, Optional

import numpy as np
import pandas as pd

from geohierarchy.h3_vector import cell_ids, cell_text

from ..access.land_cells import _inside, polygon_cells
from .spec import CountrySpec

if TYPE_CHECKING:
    from ..access.land_cells import LandCells

RES = 11
BLOCK = 200_000      # cells scored at once


def write_shown(spec: CountrySpec, code: str, limit: LandCells) -> int:
    """Writes the cells to show whose centre lies in the unit.

    Args:
        spec: The country.
        code: The unit.
        limit: Its land cells, with the stations.

    Returns:
        Their number.
    """
    own = polygon_cells([spec.polygons().loc[code, "geometry"]], RES)
    cells = limit.shown[_inside(limit.shown, own)]
    pd.DataFrame({"cell": cells}).to_parquet(spec.unit(code) / "scoring" / "shown_cells.parquet")
    return len(cells)


def score(spec: CountrySpec, code: str, level: Optional[Callable] = None) -> int:
    """Writes the level of service of the shown cells that the unit's table lacks; 0 where no station is within reach.

    Args:
        spec: The country.
        code: The unit.
        level: ``f(ids) -> 0..100`` of a fit; None: the literature score.

    Returns:
        Their number; 0 for a unit without ``shown_cells.parquet``.
    """
    d = spec.unit(code) / "scoring"
    if not (d / "shown_cells.parquet").is_file():
        return 0
    have = np.unique(cell_ids(pd.read_parquet(spec.downloads(code) / f"h3_res{RES}.parquet", columns=["h3_cell"])["h3_cell"]))
    cells = pd.read_parquet(d / "shown_cells.parquet")["cell"].to_numpy(np.uint64)
    cells = cells[~_inside(cells, have)]
    lit = pd.read_parquet(d / "scores_default.parquet", columns=["h3", "los"]).drop_duplicates("h3")
    known = pd.Series(lit["los"].to_numpy(np.float32), index=cell_ids(lit["h3"]))
    literature = known.reindex(cells).fillna(0.0).to_numpy(np.float32)
    los = literature
    if level is not None:
        los = np.zeros(len(cells), np.float32)
        at = np.flatnonzero(np.isin(cells, known.index.to_numpy()))
        for k in range(0, len(at), BLOCK):
            los[at[k:k + BLOCK]] = level(cell_text(cells[at[k:k + BLOCK]]))
    pd.DataFrame({"cell": cells, "level_of_service": los, "level_of_service_literature": literature}).to_parquet(d / "empty_cells.parquet")
    return len(cells)


def rows(spec: CountrySpec, code: str, res: int, have: Iterable[str]) -> pd.DataFrame:
    """``h3_cell`` and the levels of service of the empty cells of a unit at a resolution: the mean of the empty ones inside a coarser cell.

    Args:
        spec: The country.
        code: The unit.
        res: H3 resolution.
        have: Ids of the cells its table has.
    """
    from ..map.empty_cells import SCORES, at_resolution

    f = spec.unit(code) / "scoring" / "empty_cells.parquet"
    if not f.is_file():
        return pd.DataFrame(columns=["h3_cell", *SCORES])
    return at_resolution(pd.read_parquet(f), res, list(have), polygon_cells([spec.polygons().loc[code, "geometry"]], res))
