"""Street-network columns of the hexagon tables of a country's units: length, junctions, dead ends and connectivity per cell (OpenStreetMap, ``pygeofeatures.transport.streets``) and their densities
in a circle around it (``<column>_per_km2_buffer_<radius>``)."""
from __future__ import annotations

from typing import Iterable, Optional, Sequence

import pandas as pd

from .spec import CountrySpec

RADII = (500.0, 1000.0, 3000.0, 5000.0)
BUFFERED = ("street_length_m", "street_intersections")


def add_columns(grid: pd.DataFrame, streets: pd.DataFrame, radii: Sequence[float] = RADII) -> pd.DataFrame:
    """``grid`` (``h3_cell`` ...) with the street columns written anew.

    Args:
        grid: Cells.
        streets: Table of ``pygeofeatures.transport.streets.worldwide.osm.loader.load``.
        radii: Radii (m) of the densities.
    """
    from pygeofeatures.transport.streets.worldwide.osm import loader

    from ..access import neighbourhood as nb

    g = grid.drop(columns=[c for c in grid.columns if c.startswith("street_")])
    cells = list(g["h3_cell"])
    st = loader.to_cells(streets, cells)
    for c in st.columns:
        g[c] = st[c].to_numpy()
    for c in BUFFERED:
        for r, v in zip(radii, nb.density_within_multi(cells, g[c].to_numpy(float), radii)):
            g[nb.buffer_column(c, r)] = v
    return g


def write(spec: CountrySpec, streets: pd.DataFrame, codes: Optional[Iterable[str]] = None) -> None:
    """:func:`add_columns` on ``results/core/h3_grid.parquet`` of the units (None: all that have one)."""
    wanted = set(codes or ())
    for f in sorted((spec.root / spec.units_folder).glob("*/results/core/h3_grid.parquet")):
        code = f.parents[2].name
        if wanted and code not in wanted:
            continue
        g = add_columns(pd.read_parquet(f), streets)
        g.to_parquet(f.with_suffix(".part"))
        f.with_suffix(".part").rename(f)
        print(code, len(g), "cells", flush=True)
