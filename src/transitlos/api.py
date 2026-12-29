"""Consolidated public surface for transitLOS.

Re-exports every user-facing function so callers can do
`from transitlos import api` (or `import transitlos`) and get everything
from one place, instead of having to know which submodule each function
lives in.
"""

from __future__ import annotations

from transitlos.stats.equity import equity_statistics
from transitlos.access.h3_resample import level_of_service_to_h3
from transitlos.access.level_of_service import compute_level_of_service
from transitlos.access.street_network import prepare_street_network
from transitlos.access.population import cross_with_population
from transitlos.scoring.stop_scores import compute_stop_scores
from transitlos.transit.stops import download_and_prepare_stops

__all__ = [
    "download_and_prepare_stops",
    "compute_stop_scores",
    "prepare_street_network",
    "compute_level_of_service",
    "cross_with_population",
    "level_of_service_to_h3",
    "equity_statistics",
]
