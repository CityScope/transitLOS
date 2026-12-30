"""What runs near the people of a country and what is mapped there: the input of ``transitlos.transit.missing_services``."""
from __future__ import annotations

from typing import Union

from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Iterable, List

import numpy as np
import pandas as pd

from ..transit import missing_services
from .spec import CountrySpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Callable


def _lines(job: tuple) -> pd.DataFrame:
    from pyGTFSHandler.utils.stops_without_trips import read_lines

    from pyGTFSHandler.service_day import services_on

    feed, day = job
    return read_lines(feed, services_on(feed, [pd.Timestamp(day)])[0])


def lines(spec: CountrySpec, workers: int = 8) -> pd.DataFrame:
    """``lat, lon, line`` of every line of the scored feeds on the day each was measured."""
    jobs = sorted(((spec.feeds / f, day) for f, day in spec.feed_days().items()), key=lambda j: -(j[0] / "stop_times.txt").stat().st_size)
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as ex:     # polars hangs in a forked process
        return pd.concat(ex.map(_lines, jobs), ignore_index=True)


def signs(spec: CountrySpec, extracts: Iterable[Path]) -> Callable:
    """``f(cells, n, town)`` -> ``[(reason, units it holds for), ...]``, the signs that services of a unit are missing from the feeds.

    Args:
        spec: The country, scored.
        extracts: Its OpenStreetMap extracts.

    ``cells``: ``id`` (H3 as an integer), ``unit`` (0 .. n - 1), ``pop``, and whether a service runs at least every 90 minutes (``any90``) and a bus at least every hour (``bus60``) within 500 m; ``town``: which units are
    whole towns.
    """
    feeds: List[Path] = sorted(p for p in spec.feeds.iterdir() if (p / "stops.txt").is_file())
    from pygeofeatures.transport.transit_lines import load_bus_lines

    stops, calls = load_bus_lines(extracts)
    running = lines(spec)

    def f(cells: pd.DataFrame, n: int, town: Union[bool, np.ndarray] = True) -> list:
        mean = lambda c: missing_services.people_mean(cells, cells[c].to_numpy(float), n)   # noqa: E731
        return missing_services.service_flags(np.bincount(cells["unit"], cells["pop"], n), mean("any90"), mean("bus60"), *missing_services.without_trips(cells, n, feeds),
                                              missing_services.mapped(cells, n, stops, calls, running), town)

    return f
