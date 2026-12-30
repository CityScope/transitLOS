"""transitLOS: transit level-of-service accessibility scoring.

Ties street-network accessibility (`UrbanAccessAnalyzer`), transit stops
(`pyGTFSHandler`), and population/census data (`pycensus`/`geohierarchy`)
together into a single transit level-of-service accessibility score. The scoring formulas are in
`transitlos.scoring`; `transitlos.api` is the consolidated public surface re-exported below.
"""

from __future__ import annotations
from typing import Any

import importlib
import os

if "TRANSITLOS_DEVICE" in os.environ:   # one switch for the array work of the dependencies too
    os.environ.setdefault("GEOHIERARCHY_DEVICE", os.environ["TRANSITLOS_DEVICE"])

_API = ("level_of_service_to_h3", "compute_level_of_service", "compute_stop_scores", "cross_with_population", "download_and_prepare_stops",
        "equity_statistics", "prepare_street_network")


def __getattr__(name: str) -> Any:
    """The API is imported on first use, so that light submodules (`transitlos.fit`: torch only) import without the geo stack."""
    if name in _API:
        return getattr(importlib.import_module(".api", __name__), name)
    raise AttributeError(name)


__all__ = [
    "download_and_prepare_stops",
    "compute_stop_scores",
    "prepare_street_network",
    "compute_level_of_service",
    "cross_with_population",
    "level_of_service_to_h3",
    "equity_statistics",
]
