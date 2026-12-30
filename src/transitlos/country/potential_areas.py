"""The areas of a country's map marked by the development potential (Potential switch) at the zooms where the hexagons are too small to see: worked out here on every hexagon, so the page only reads a few short lists.

An area is marked "more transit" when at least :data:`PART` of its people live in hexagons that lack service for their density, and "more housing" when bringing its hexagons that are sparse for their service to the usual
density adds at least :data:`PART` to its people (``stats/potential.py``). The lists of an area's statistics table (``stats_chunks/<area>.json.gz``: ``equity_areas``) follow the curves of that table, as the hexagons do.
"""
from __future__ import annotations

from typing import Dict, Optional

import h3
import numpy as np
import pandas as pd

from ..map.build.stats_payload import own_density
from ..stats import potential
from ..web.marker_cells import area_of
from .spec import CountrySpec
from .tables import cells, census_frame

PART = 0.10         # also in web/frontend/potflags.js


COARSE = (5, 7, 8)     # the resolutions of the map drawn before the hexagons themselves


def hexagons(spec: CountrySpec, code: str, res: int, columns: list[str]) -> pd.DataFrame:
    """The unit's inhabited hexagons with ``columns`` and the area of each of the first three levels they lie in (``area_0`` ... ``area_2``), with their coarser hexagons."""
    d = cells(spec, code, res)
    d = d[pd.to_numeric(d["population"], errors="coerce") > 0].reset_index(drop=True)
    d = d[["h3_cell", *[c for c in dict.fromkeys(columns) if c in d]]]
    g = census_frame(spec, code, spec.levels[2])[["GEOID", "geometry"]]
    return d.assign(area_0=spec.first_level.get(code, ""), area_1=code, area_2=area_of(d["h3_cell"], g), **{f"h3_{r}": [h3.cell_to_parent(c, r) for c in d["h3_cell"]] for r in COARSE})


def marked(people: np.ndarray, flags: np.ndarray, factor: np.ndarray, area: pd.Series) -> Dict[str, list]:
    """``{"transit": [areas], "housing": [areas]}``; an area with both goes to the larger one."""
    more = np.where(flags == "more_housing", people * (np.nan_to_num(factor) - 1), 0)
    t = pd.DataFrame({"a": area.to_numpy(), "all": people, "transit": np.where(flags == "more_transit", people, 0), "housing": more}).dropna(subset=["a"]).groupby("a").sum()
    t = t[t["all"] > 0]
    x, y = t["transit"] / t["all"], t["housing"] / t["all"]
    return {"transit": sorted(t.index[(x >= PART) & (x >= y)]), "housing": sorted(t.index[(y >= PART) & (y > x)])}


def of_table(table: pd.DataFrame, field: Optional[str], los: str, hexes: pd.DataFrame, levels: list) -> Dict[str, dict]:
    """``{level: marked}`` of the hexagons under the curves of an area's sample ``table``; empty without curves."""
    number = lambda t, c: pd.to_numeric(t[c], errors="coerce").to_numpy(float) if c in t else None   # noqa: E731
    fit = potential.fit_potential(number(table, field), number(table, los), number(table, "population"), unbuildable=number(table, "unbuildable_share"), own_density=own_density(table, field)) if field else None
    if fit is None or not len(hexes):
        return {}
    d, s, w = (number(hexes, c) for c in (field, los, "population"))
    own = own_density(hexes, field)
    flags = potential.potential_flags(d, s, fit, unbuildable=number(hexes, "unbuildable_share"), own_density=own)
    factor = potential.potentials(d, s, fit, own)["housing_factor"]
    out = {level: marked(w, flags, factor, hexes[f"area_{i}"]) for i, level in enumerate(levels[:3])}
    for res in COARSE:
        out[f"h3_{res}"] = marked(w, flags, factor, hexes[f"h3_{res}"])
    return out


def rows_of(table: pd.DataFrame, hexes: pd.DataFrame, levels: list) -> Dict[str, dict]:
    """``{level: {"ids": [areas], "of": [place in the list of every row of the sample, -1: none]}}``: what the page needs to mark the areas under a scoring of its own, from the sampled rows alone."""
    at = hexes.drop_duplicates("h3_cell").set_index("h3_cell")
    res = h3.get_resolution(hexes["h3_cell"].iloc[0])
    cell = [c if h3.get_resolution(c) <= res else h3.cell_to_parent(c, res) for c in table["h3_cell"]]
    out = {}
    for i, level in enumerate(levels[:3]):
        of = pd.Categorical(at[f"area_{i}"].reindex(cell))
        out[level] = {"ids": of.categories.tolist(), "of": of.codes.tolist()}
    return out
