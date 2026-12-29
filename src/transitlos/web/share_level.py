"""Which level of geography the observed transit share of a place comes from, for the card of a hexagon or census area (``frontend/mapcards.js``): ``share_level.json``.

``{"default": level of most of the surveyed area, "other": {level: [hexagons]}}``; the hexagons are whole ones of any resolution up to :data:`RES` (compacted), told apart by the level most of their cells have.
"""
from __future__ import annotations

from typing import Union

import json
from pathlib import Path

import pandas as pd

RES = 9
#: what the sources call their areas -> the text on the page
NAMES = {"municipality": "Municipality", "district": "District", "neighbourhood": "Neighborhood", "survey_zone": "Survey zone", "macrozone": "Survey zone"}
FILE = "share_level.json"


def write(folder: Union[str, Path], cells: pd.DataFrame | None = None, default: str | None = None) -> dict:
    """Writes the file.

    Args:
        folder: The data folder of the page.
        cells: ``h3_cell`` (finer than :data:`RES`) and ``level`` (a key of :data:`NAMES`; empty without an observed share). None for a place with one source.
        default: The text for the whole place, without ``cells``.
    """
    import h3

    other = {}
    if cells is not None:
        c = cells[cells["level"].isin(list(NAMES))]
        t = pd.DataFrame({"h": [h3.cell_to_parent(x, RES) for x in c["h3_cell"]], "level": c["level"].map(NAMES).to_numpy()})
        t = t.groupby(["h", "level"]).size().reset_index(name="n").sort_values("n").drop_duplicates("h", keep="last")
        default = t["level"].value_counts().index[0]
        other = {k: sorted(h3.compact_cells(list(g["h"]))) for k, g in t[t["level"] != default].groupby("level")}
    out = {"default": default, "other": other}
    (Path(folder) / FILE).write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    return out
