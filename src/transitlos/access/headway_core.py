"""The level of service of a city's or a country's cells with other headways, and the search of the cheapest headways that reach a goal, in compiled code (``headway_core.c``).

    net = HeadwayNet(departures, window_s, params, stations, metres=metres, line_stations=line_stations)
    level = net.cells(net.values(factor))                          # 0-1 of every cell with the headway of line r multiplied by factor[r]
    factor, level, steps = net.search(goal, price)

The one search of the scenarios, for cities and countries. It measures a station like ``transit.retime`` (the options of its re-timed departures) and the best option counts. ``most_options`` measures with the
options a map keeps of a station instead (``retime.select_profiles``), to show a result; the search never does.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    from ..scoring import params as sp

import ctypes as C
import weakref
from pathlib import Path
from typing import Mapping, Optional, Sequence

import numpy as np

from .c_build import shared_library
from .core import Config, _p, sp_array

HERE = Path(__file__).resolve().parent
_lib = C.CDLL(str(shared_library(HERE / "headway_core.c", "_search_core_headway.so", [HERE / "search_core.c"])))
_lib.goal_search.restype = C.c_int64
_lib.net_new.restype = C.c_void_p
DEPARTURES = (("t", np.float32), ("route", np.uint16), ("sec", np.uint8), ("rank", np.uint8), ("part", np.uint8), ("dist", np.float32), ("tm", np.float32))


def _limits() -> np.ndarray:
    """The limits of ``retime.select_profiles`` (``retime.CFG``) as ``search_core.c`` takes them."""
    from ..transit.retime import CFG

    return Config(tau_band=CFG["tau"], gamma=CFG["gamma"], delta=CFG["delta"], dom_tau_h=CFG["domH"], tol_h_abs=0.0, dom_tau_v=CFG["domV"], tol_v_abs=0.0, h_max=CFG["hMax"], v_min=CFG["vMin"],
                  s_min=CFG["sMin"], new_rules=0).array()


def ragged(lists: Sequence) -> tuple:
    """``(offsets, values)`` of a list of lists of numbers."""
    return np.r_[0, np.cumsum([len(x) for x in lists])].astype(np.int64), np.concatenate([np.asarray(x, np.int32) for x in lists]).astype(np.int32) if len(lists) else np.zeros(0, np.int32)


def _cells_of(at: np.ndarray, cell: np.ndarray, stations: Sequence[int]) -> np.ndarray:
    return np.unique(np.concatenate([cell[at[s]:at[s + 1]] for s in stations])) if len(stations) else np.zeros(0, np.int32)


class HeadwayNet:
    """Stations with their departures, and cells with their stations.

    Args:
        departures: ``off`` (start of every station) and the columns ``t`` (s after the window start), ``route`` (line), ``sec`` (direction), ``rank`` (0 bus, 1 tram, 2 rail), ``part`` (feed group),
            ``dist`` (m) and ``tm`` (s), sorted by station, line, direction and time.
        window: Length of the window (s).
        params: The scoring.
        stations: ``(cells, K)`` station numbers, -1 = none.
        line_stations: Stations of every line.
        walk: ``(cells, K)`` factor of the walk to each station, when it depends on neither the station nor its mode; else ``metres``.
        metres: ``(cells, K)`` metres to each station: the scoring's own walk.
        clip: Lowest and highest speed of every mode (default: as measured).
        most_options: Options kept of a station (``retime.select_profiles``), chosen with the scoring ``chosen_by``; 0 = all.
        chosen_by: See ``most_options``.
        profiles: ``(mode, headway, speed)``, each ``(stations, P)`` with mode -1 = none: what the stations offer as long as no line of theirs changes (default: from their departures).
    """

    def __init__(self, departures: Mapping[str, np.ndarray], window: float, params: sp.ScoreParams, stations: np.ndarray, line_stations: Sequence, walk: Optional[np.ndarray] = None, metres: Optional[np.ndarray] = None,
                 clip: Optional[Sequence[tuple]] = None, most_options: int = 0, chosen_by: Optional[sp.ScoreParams] = None, profiles: Optional[tuple] = None) -> None:
        if (walk is None) == (metres is None):
            raise ValueError("give either the factor or the metres of the walks")
        if len(line_stations) > 65535 or (len(departures["part"]) and np.max(departures["part"]) > 255):
            raise ValueError("at most 65,535 lines and 256 feed groups")
        o = params.out_transform or {}
        if o and o.get("kind") != "log1p":
            raise ValueError("the output scale must be log1p or none")
        self.thinned = most_options > 0
        self.params, self.lines, self.K = params, len(line_stations), stations.shape[1]
        self.off = np.ascontiguousarray(departures["off"], np.int64)
        self.S, served = len(self.off) - 1, np.diff(self.off) > 0
        self.line_stations = [x[served[x]] for x in (np.unique(np.asarray(x, int)) for x in line_stations)]      # each once, and only those whose departures are known
        self.st = np.ascontiguousarray(stations if walk is None else np.where(walk > 0, stations, -1), np.int32)
        self.modes = 1 if walk is not None or (params.k == 0 and len(set(params.t0_base)) == 1) else 3    # values of a station: its best one, or that of every mode
        clip = clip or [(0.0, np.inf)] * 3
        optional = lambda x, kind: None if x is None else np.ascontiguousarray(x, kind)   # noqa: E731
        self._held = [np.ascontiguousarray(departures[k], t) for k, t in DEPARTURES] + [sp_array(params), *(np.array([c[i] for c in clip], float) for i in (0, 1)), optional(walk, np.float32),
                                                                                       optional(metres, np.uint16), sp_array(chosen_by or params), _limits()]
        dep, (sp, lo, hi, w, m, by, cfg) = self._held[:7], self._held[7:]
        self.net = C.c_void_p(_lib.net_new(self.S, self.lines, len(self.st), self.K, _p(self.off), *map(_p, dep), C.c_double(window), _p(sp), _p(lo), _p(hi), _p(self.st), None if w is None else _p(w),
                                           None if m is None else _p(m), C.c_double(o.get("eps", 0.0)), C.c_double(o.get("ref", 1.0)), int(params.cap), self.modes, most_options, _p(by), _p(cfg)))
        weakref.finalize(self, _lib.net_free, self.net)
        self.base = None if profiles is None else self.of_profiles(*profiles)

    def of_profiles(self, mode: np.ndarray, headway: np.ndarray, speed: np.ndarray) -> np.ndarray:
        """Values of the stations (``values``) with these options."""
        from ..scoring.params import stop_score

        score = np.where(mode >= 0, stop_score(np.maximum(mode, 0), headway, speed, self.params), 0.0)
        return np.stack([np.where((mode == m) | (self.modes == 1), score, 0.0).max(axis=1, initial=0.0) for m in range(self.modes)], axis=1)

    def values(self, factor: np.ndarray) -> np.ndarray:
        """``(stations, 1 or 3)``: best stop score of every station (of each mode)."""
        factor = np.ascontiguousarray(factor, float)
        if self.base is None:
            out, on = np.zeros((self.S, self.modes)), None
        else:
            out, on = self.base.copy(), np.zeros(self.S, np.uint8)
            for r in np.flatnonzero(np.abs(factor - 1) > 1e-12):
                on[self.line_stations[r]] = 1
        _lib.station_values(self.net, _p(factor), None if on is None else _p(on), _p(out))
        return out

    def cells(self, values: np.ndarray) -> np.ndarray:
        """Level of service (0-1) of every cell."""
        out = np.zeros(len(self.st), np.float32)
        _lib.cell_values(self.net, _p(np.ascontiguousarray(values, float)), _p(out))
        return out

    def search(self, goal: np.ndarray, price: np.ndarray, most: Optional[float] = None, step: Optional[float] = None, max_steps: int = 10_000_000) -> tuple:
        """``(factor, level, steps)``: the cheapest increases of frequency that bring the cells to their goals: step by step, the line that brings them nearest per cost runs more often.

        Args:
            goal: Level (0-1) every cell should reach, 0 = none.
            price: Cost of the vehicles every line runs with today (0 = its headway stays).
            most: Largest increase of a frequency (default: ``scenarios.headway.MAX_FREQ_X``).
            step: Increase of a frequency in one step (default: ``scenarios.headway.STEP_X``).
            max_steps: Limit of the steps.
        """
        from ..scenarios.headway import MAX_FREQ_X, STEP_X

        if self.thinned:
            raise ValueError("the search measures every option of a station")

        ro, rs = ragged(self.line_stations)
        cell, k = np.nonzero((self.st >= 0) & (np.asarray(goal) > 0)[:, None])      # the cells of every station, then of every line; only those with a goal
        st = self.st[cell, k]
        at, cell = np.r_[0, np.cumsum(np.bincount(st, minlength=self.S))], cell[np.argsort(st, kind="stable")].astype(np.int32)
        co, rc = ragged([_cells_of(at, cell, x) for x in self.line_stations])
        factor = np.ones(self.lines)
        values = self.values(factor)
        level = self.cells(values)
        steps = _lib.goal_search(self.net, _p(ro), _p(rs), _p(co), _p(rc), _p(np.ascontiguousarray(price, float)), _p(np.ascontiguousarray(goal, np.float32)), C.c_double(most or MAX_FREQ_X),
                                 C.c_double(step or STEP_X), C.c_int64(max_steps), _p(factor), _p(values), _p(level))
        return factor, self.cells(values), int(steps)      # every cell, also those without a goal
