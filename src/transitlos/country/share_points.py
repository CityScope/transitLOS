"""The areas with a real transit share behind a country's fit, as the dots of the graph "transit share by level of service" (``web/frontend/share_curves.js``): ``<web folder>/share_points.json``."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..scoring import share_groups
from .spec import CountrySpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union

FILE = "share_points.json"


def write(spec: CountrySpec, out_dir: Union[str, Path], areas: pd.DataFrame, scorings: dict, unit_label: str) -> int:
    """Writes the dots; returns how many.

    Args:
        spec: The country.
        out_dir: Folder of the map.
        areas: One row per survey area of the fit: ``unit`` (processing unit), ``share`` (0-1), ``people``, ``weight`` (in the fit), ``converted`` (True: not a survey of all trips but converted from commuting), ``smod``
            (settlement code, ``share_groups.main_class``), what it has of ``share_groups.COLUMNS`` (means of its people), one column per scoring with its mean level of service (0-100), and optionally ``where``: ``[text, lon, lat]`` (``web/area_names.py``) for the card of the dot, and ``fine``
            (False: a whole town or city, which says nothing about its census variables).
        scorings: ``{scoring of the page: column of areas}``.
        unit_label: What a processing unit is called ("Province").
    """
    a = areas[np.isfinite(areas["share"]) & (areas["people"] > 0)].reset_index(drop=True)
    names = spec.polygons()["name"]
    units = sorted(a["unit"].astype(str).unique(), key=lambda u: str(names.get(u, u)))
    by = [{"key": "unit", "name": unit_label, "names": [str(names.get(u, u)) for u in units], "of": a["unit"].astype(str).map({u: i for i, u in enumerate(units)}).tolist()},
          *share_groups.groupings(a[[c for c in share_groups.COLUMNS if c in a and c != share_groups.SMOD]], a["smod"], a["unit"].astype(str), fine=a["fine"] if "fine" in a else None)]
    out = {"areas": {"share": a["share"].round(3).tolist(), "people": a["people"].round().astype(int).tolist(), "weight": (a["weight"] / a["weight"].mean()).round(2).tolist(), "converted": a["converted"].astype(int).tolist(),
                     "los": {name: a[c].clip(upper=100).round(1).tolist() for name, c in scorings.items()}}, "by": by, "without": sorted(str(n) for u, n in names.items() if str(u) not in units)}      # places without a survey: named only when searched
    if "where" in a:
        out["areas"]["where"] = a["where"].tolist()
    f = Path(out_dir) / spec.web / FILE
    f.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(a)
