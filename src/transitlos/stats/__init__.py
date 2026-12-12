"""Statistics for transit level-of-service studies, built on ``pycensus.stats``.

Modules:
    share_skill: held-out skill, calibration and error of predicted transit shares by service class (bus-only, tram, rail), also where transit is small.
    potential: development potential of a cell from the curves between density and level of service (transit potential, housing potential, more-transit / more-housing flags).
    stability: are fitted score curves the same from different starts, places and data sizes (curve distance, spread, gain of fitting alone).
    service_features: per-cell and per-unit summaries of the stop list (stations, trips per hour, best headway within walking distances).

Needs ``pip install "pycensus[stats]"``; ``service_features`` also needs ``duckdb``.
"""
from . import share_skill, stability, service_features  # noqa: F401
