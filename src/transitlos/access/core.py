"""ctypes wrapper of `search_core.c` (compiled on first import, recompiled when the C file changes). No numba: the installed NumPy is too new for it."""
from __future__ import annotations

import ctypes as C
from dataclasses import dataclass
from pathlib import Path

from typing import Optional

import numpy as np

from transitlos.access.c_build import shared_library
from transitlos.scoring.params import DEFAULT, ScoreParams

HERE = Path(__file__).resolve().parent
SRC = HERE / "search_core.c"


_lib = C.CDLL(str(shared_library(SRC, "_search_core.so")))



def _p(a: np.ndarray) -> C.c_void_p:
    return a.ctypes.data_as(C.c_void_p)


LONG_REACH_M = 50000.0   # search reach of the stations served by interregional lines in the Spain study


@dataclass(frozen=True)
class Config:
    """Cap / floor hyperparameters (all in one place; saved with the results)."""
    tau_band: float = 0.30     # tolerance band of the extremes, on the normalised 0..1 subset score (tuned on synthetic data: 0.3 beat 0.1-0.7)
    gamma: float = 2.0         # quality exponent of the diversity fill
    delta: float = 0.05        # a candidate closer than this (normalised) to a chosen one is a near-copy: not added
    dom_tau_h: float = 0.10    # dominance tolerance: headway, relative ...
    tol_h_abs: float = 3.0     #   ... or this many minutes, whichever is larger
    dom_tau_v: float = 0.10    # dominance tolerance: speed, relative ...
    tol_v_abs: float = 5.0     #   ... or this many km/h, whichever is larger
    # Optional floors, OFF by default: nothing is dropped for being "bad". Dominance removes what is objectively worse than something kept, and the cap
    # (P, K) keeps a diverse set that prefers good values. Set e.g. h_max=60 to also refuse patterns with a headway above 60 minutes.
    h_max: float = 1e9         # floor: a profile slower than this headway (min) is not stored
    v_min: float = 0.0         #        ... or slower than this speed (km/h)
    s_min: float = 0.0         #        ... or with a default stop score below this
    p_min: float = 0.0         # a station whose default PTLOS at the cell is below this is not stored for the cell
    modes: int = 3             # transit modes (bus, tram, rail); the sizes below scale with it
    P: int = 12                # profiles per station (4 x modes)
    K: int = 15                # stations per cell (5 x modes)
    Kc: int = 24               # labels per node in the search
    Kcand: int = 48            # candidates per cell before the cap
    max_walk_m: float = 2000.0    # search reach (network metres); 'near' is within far_m. Beyond far_m (if set) the far limit below applies
    far_m: Optional[float] = None     # a combination farther than this (metres) is 'far' and limited by far_limit; None = no far distance, no limit (the default; the US study uses 2000 with a 20 km reach)
    far_limit: int = 6         # far combinations kept per cell (2 x modes); only used when far_m is set and the reach goes beyond it
    extra: int = 6             # extra candidates (2 x modes) the cap may use to replace refused far ones
    new_rules: int = 1         # 1 = per-mode priority cap (best / nearest / best-near / extremes per mode / diversity, far limit); 0 = the older single cap
    cell_radius_m: float = 66.0   # H3 res 10 edge length (~ centre-to-vertex radius)

    @staticmethod
    def us() -> "Config":
        """The US study: search reach 20 km, combinations farther than 2 km limited to 2 x modes."""
        return Config(max_walk_m=20000.0, far_m=2000.0)

    def array(self) -> np.ndarray:
        """The configuration as one float64 vector for the C core.

        Returns:
            The vector.
        """
        return np.array([self.tau_band, self.gamma, self.delta, self.dom_tau_h, self.dom_tau_v, self.h_max, self.v_min, self.s_min, self.p_min,
                         self.tol_h_abs, self.tol_v_abs, float(self.new_rules), (self.far_m if self.far_m is not None else 1e18), float(self.far_limit if self.far_m is not None and self.max_walk_m > self.far_m else -1), float(self.extra)], dtype=np.float64)


def sp_array(p: ScoreParams = DEFAULT) -> np.ndarray:
    """The scoring as one float64 vector for the C core (layout documented at the top of the scoring section of search_core.c).

    Args:
        p: Scoring parameters.

    Returns:
        float64 vector.
    """
    by = p.scale ** (1 / p.w_mode) if p.agg == "product" and p.scale != 1 else 1.0      # the C core has no scale: it goes with the mode
    head = [*(by * x for x in p.mrc), p.v_anchor, p.v_bonus, p.v_n, p.h_sat, p.h_p, p.h_q, p.walk_speed, p.plateau_m, *p.t0_base, p.k, p.p_shape, p.w_mode, p.w_speed, p.w_headway,
            {"power_mean": 1.0, "product": 2.0}.get(p.agg, 0.0), p.agg_p]
    top = float("inf") if p.stop_top is None else p.stop_top
    tables, pos = [], 40
    for c in (p.headway_curve, p.speed_curve, p.walk_curve):
        if c.kind == "table":
            head += [1.0, c.lo, c.hi, 1.0 if c.scale == "log" else 0.0, float(c.n), float(pos)]
            tables.append(np.asarray(c.y, dtype=np.float64)); pos += c.n
        else:
            head += [0.0, 0.0, 1.0, 0.0, 2.0, float(pos)]
    return np.concatenate([np.asarray([*head, top], dtype=np.float64), *tables])


AX_DIST, AX_HEAD, AX_MODE, AX_SPEED = 1, 2, 4, 8


def select_items(mode: np.ndarray, h: np.ndarray, v: np.ndarray, d: np.ndarray, q: np.ndarray, cap: int, axes: int, cfg: Config = Config()) -> np.ndarray:
    """The cap on generic items (tests): indexes chosen, in selection order.

    Args:
        mode: Mode per item (0 bus, 1 tram, 2 rail).
        h: Headway (min).
        v: Speed (km/h).
        d: Walking distance (m).
        q: Quality (score) per item.
        cap: Items to keep.
        axes: Number of axes used for diversity.
        cfg: Caps and floors.

    Returns:
        Indices of the chosen items.
    """
    mode = np.ascontiguousarray(mode, dtype=np.int32); h = np.ascontiguousarray(h, dtype=np.float64); v = np.ascontiguousarray(v, dtype=np.float64)
    d = np.ascontiguousarray(d, dtype=np.float64); q = np.ascontiguousarray(q, dtype=np.float64)
    out = np.full(max(cap, 1), -1, dtype=np.int32)
    c = _lib.select_items(C.c_int(len(mode)), _p(mode), _p(h), _p(v), _p(d), _p(q), C.c_int(axes), C.c_int(cap), _p(cfg.array()), _p(out))
    return out[:c].copy()


def select_new_items(mode: np.ndarray, h: np.ndarray, v: np.ndarray, d: np.ndarray, q: np.ndarray, cap: int, cfg: Config = Config(), use_dist: bool = True) -> np.ndarray:
    """The per-mode priority cap on given items (cells: ``use_dist``; items in distance order). Returns the accepted item indexes.

    Args:
        mode: Item modes (0 bus, 1 tram, 2 rail).
        h: Headways (min).
        v: Speeds (km/h).
        d: Distances (m).
        q: Default scores.
        cap: Items to keep.
        cfg: Caps and tolerances (``far_m``, ``far_limit``, ``extra``).
        use_dist: True for cells (distance axis and the near/far rules), False for the profiles of a station.
    """
    mode = np.ascontiguousarray(mode, dtype=np.int32); h = np.ascontiguousarray(h, dtype=np.float64); v = np.ascontiguousarray(v, dtype=np.float64)
    d = np.ascontiguousarray(d, dtype=np.float64); q = np.ascontiguousarray(q, dtype=np.float64)
    out = np.zeros(cap + 1, dtype=np.int32)
    c = _lib.select_new_items(C.c_int(len(mode)), _p(mode), _p(h), _p(v), _p(d), _p(q), C.c_int(int(use_dist)), C.c_int(cap), _p(cfg.array()), _p(out))
    return out[:c]


def select_profiles(off: np.ndarray, mode: np.ndarray, h: np.ndarray, v: np.ndarray, cfg: Config = Config(), params: ScoreParams = DEFAULT) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Profiles of many stations. `off[ns+1]` delimits the candidates (mode 0/1/2, headway min, speed km/h) of each station.
    Returns (idx[ns, P] into the candidate arrays or -1, count[ns], dropped[ns]).

    Args:
        off: ``[stations + 1]`` offsets into the candidate arrays.
        mode: Candidate mode.
        h: Candidate headway (min).
        v: Candidate speed (km/h).
        cfg: Caps and floors.
        params: Scoring parameters.
    """
    off = np.ascontiguousarray(off, dtype=np.int32); mode = np.ascontiguousarray(mode, dtype=np.int32)
    h = np.ascontiguousarray(h, dtype=np.float32); v = np.ascontiguousarray(v, dtype=np.float32)
    ns = len(off) - 1
    idx = np.full((ns, cfg.P), -1, dtype=np.int32); n = np.zeros(ns, dtype=np.int32); dr = np.zeros(ns, dtype=np.int32)
    ca, sp = cfg.array(), sp_array(params)
    _lib.select_profiles(C.c_int(ns), _p(off), _p(mode), _p(h), _p(v), C.c_int(cfg.P), _p(sp), _p(ca), _p(idx), _p(n), _p(dr))
    return idx, n, dr


class Profiles:
    """Station profile arrays in the layout the C code reads: [S, P] int8 mode (-1 empty), float32 headway and speed, plus summaries."""

    def __init__(self, mode: np.ndarray, h: np.ndarray, v: np.ndarray) -> None:
        """Store the items' mode, headway ``h`` and speed ``v`` as contiguous arrays."""
        self.mode = np.ascontiguousarray(mode, dtype=np.int8)
        self.h = np.ascontiguousarray(h, dtype=np.float32)
        self.v = np.ascontiguousarray(v, dtype=np.float32)
        self.S, self.P = self.mode.shape
        valid = self.mode >= 0
        self.n = np.ascontiguousarray(valid.sum(1), dtype=np.int32)
        self.smode = np.ascontiguousarray(np.where(valid, self.mode, -1).max(1), dtype=np.int8)
        self.shmin = np.ascontiguousarray(np.where(valid, self.h, np.inf).min(1), dtype=np.float32)
        self.svmax = np.ascontiguousarray(np.where(valid, self.v, 0).max(1), dtype=np.float32)

    def valid_mask(self) -> bool:
        """True for the filled profile slots.

        Returns:
            Boolean array ``[S, P]``.
        """
        return self.mode >= 0

    def args(self) -> tuple:
        """The profile arrays as C arguments, in the order the C core expects.

        Returns:
            Tuple of ctypes arguments.
        """
        return (C.c_int(self.P), _p(self.n), _p(self.mode), _p(self.h), _p(self.v), _p(self.smode), _p(self.shmin), _p(self.svmax))


def multilabel_search(indptr: np.ndarray, adj: np.ndarray, w: np.ndarray, src_node: np.ndarray, src_off: np.ndarray, src_station: np.ndarray, prof: Profiles, cfg: Config = Config(), reach: Optional[np.ndarray] = None) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Returns (lab_station[n,Kc], lab_dist[n,Kc], lab_n[n], lab_cap[n] (labels refused at that node because it was full), stats[stored, dropped_by_dominance, node_cap_hits]).

    Args:
        indptr: CSR row offsets of the street graph.
        adj: CSR neighbours.
        w: CSR edge lengths (m).
        src_node: Source node per snapped station end.
        src_off: Walking distance from the station to that node (m).
        src_station: Station index per source.
        prof: Station profiles.
        cfg: Caps and floors.
        reach: Optional search reach per station (m, one value per station of ``prof``): a station is searched up to its own reach instead of ``cfg.max_walk_m``
            (the Spain study searches the stations of interregional lines up to 50 km and the others up to 5 km).
    """
    n = len(indptr) - 1
    indptr = np.ascontiguousarray(indptr, dtype=np.int32); adj = np.ascontiguousarray(adj, dtype=np.int32); w = np.ascontiguousarray(w, dtype=np.float32)
    sn = np.ascontiguousarray(src_node, dtype=np.int32); so = np.ascontiguousarray(src_off, dtype=np.float32); ss = np.ascontiguousarray(src_station, dtype=np.int32)
    ls = np.full((n, cfg.Kc), -1, dtype=np.int32); ld = np.zeros((n, cfg.Kc), dtype=np.float32); ln = np.zeros(n, dtype=np.int32); st = np.zeros(3, dtype=np.int64)
    lc = np.zeros(n, dtype=np.uint8)
    ca = cfg.array()
    _lib.multilabel_search(C.c_int(n), _p(indptr), _p(adj), _p(w), C.c_int(len(sn)), _p(sn), _p(so), _p(ss), C.c_int(cfg.Kc), C.c_float(cfg.max_walk_m),
                           prof.args()[0], prof.args()[1], prof.args()[2], prof.args()[3], prof.args()[4], prof.args()[5], prof.args()[6], prof.args()[7],
                           _p(ca), _p(ls), _p(ld), _p(ln), _p(lc), _p(st), None if reach is None else _p(np.ascontiguousarray(reach, dtype=np.float32)))
    return ls, ld, ln, lc, st


def process_cells(rec_off: np.ndarray, ru: np.ndarray, rv: np.ndarray, ra: np.ndarray, rb: np.ndarray, rl: np.ndarray, lab: tuple, prof: Profiles, cfg: Config = Config(), params: ScoreParams = DEFAULT) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Stations per cell. `lab` = multilabel_search()[:4]. Returns (station[nc,K], dist_m[nc,K] uint16 (65535 empty), flag[nc], cropped[nc]).
    flag: bit0 the cap was needed, bit1 the candidate list limit was hit, bit2 the search refused labels at a node touching the cell.
    cropped = stations GENUINELY cut (non-dominated, above the floors, but over the cap or the list limit); stations dropped by floors or dominance are not counted.

    Args:
        rec_off: Offsets of each cell's edge records.
        ru: Edge start node per record.
        rv: Edge end node per record.
        ra: Entry position along the edge (m).
        rb: Exit position along the edge (m).
        rl: Edge length (m).
        lab: ``multilabel_search()[:4]``.
        prof: Station profiles.
        cfg: Caps and floors.
        params: Scoring parameters.
    """
    ls, ld, ln, lc = lab
    nc = len(rec_off) - 1
    ro = np.ascontiguousarray(rec_off, dtype=np.int32); u = np.ascontiguousarray(ru, dtype=np.int32); v = np.ascontiguousarray(rv, dtype=np.int32)
    a = np.ascontiguousarray(ra, dtype=np.float32); b = np.ascontiguousarray(rb, dtype=np.float32); l = np.ascontiguousarray(rl, dtype=np.float32)
    ost = np.full((nc, cfg.K), -1, dtype=np.int32); od = np.full((nc, cfg.K), 65535, dtype=np.uint16); of = np.zeros(nc, dtype=np.uint8); ocr = np.zeros(nc, dtype=np.uint8)
    ca, sp = cfg.array(), sp_array(params)
    pa = prof.args()
    _lib.process_cells(C.c_int(nc), _p(ro), _p(u), _p(v), _p(a), _p(b), _p(l), C.c_float(cfg.cell_radius_m), _p(ls), _p(ld), _p(ln), _p(lc), C.c_int(cfg.Kc), C.c_int(cfg.K),
                       C.c_int(cfg.Kcand), pa[0], pa[1], pa[2], pa[3], pa[4], pa[5], pa[6], pa[7], _p(sp), _p(ca), _p(ost), _p(od), _p(of), _p(ocr))
    return ost, od, of, ocr


def cap_cells(station: np.ndarray, dist: np.ndarray, prof: Profiles, cfg: Config = Config(), params: ScoreParams = DEFAULT) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The floors, dominance and cap alone, on candidate lists already found (e.g. the union of several chunk runs). A station may repeat in a row (its
    shortest distance counts). Returns (station[nc,K], dist_m[nc,K] uint16 (65535 empty), flag[nc], cropped[nc]) as :func:`process_cells`.

    Args:
        station: ``[nc, Kin]`` station index per candidate (-1 empty).
        dist: ``[nc, Kin]`` distance in metres (uint16, 65535 empty).
        prof: Station profiles (global station indexes).
        cfg: Caps and floors.
        params: Scoring parameters.
    """
    st = np.ascontiguousarray(station, dtype=np.int32); di = np.ascontiguousarray(dist, dtype=np.uint16)
    nc, kin = st.shape
    ost = np.full((nc, cfg.K), -1, dtype=np.int32); od = np.full((nc, cfg.K), 65535, dtype=np.uint16); of = np.zeros(nc, dtype=np.uint8); ocr = np.zeros(nc, dtype=np.uint8)
    ca, sp = cfg.array(), sp_array(params)
    pa = prof.args()
    _lib.cap_cells(C.c_int(nc), C.c_int(kin), _p(st), _p(di), C.c_int(cfg.K), C.c_int(cfg.Kcand), pa[0], pa[1], pa[2], pa[3], pa[4], pa[5], pa[6], pa[7],
                   _p(sp), _p(ca), _p(ost), _p(od), _p(of), _p(ocr))
    return ost, od, of, ocr


def ptlos_array(dist: np.ndarray, mode: np.ndarray, h: np.ndarray, v: np.ndarray, params: ScoreParams = DEFAULT) -> np.ndarray:
    """Level-of-service value (stop score x walk decay) of each (distance, mode, headway, speed), computed by the C core.

    Args:
        dist: Walking distance (m).
        mode: Mode (0 bus, 1 tram, 2 rail).
        h: Headway (min).
        v: Speed (km/h).
        params: Scoring parameters.

    Returns:
        float64 array.
    """
    dist = np.ascontiguousarray(dist, dtype=np.float64); mode = np.ascontiguousarray(mode, dtype=np.int32)
    h = np.ascontiguousarray(h, dtype=np.float64); v = np.ascontiguousarray(v, dtype=np.float64)
    out = np.empty(len(dist)); sp = sp_array(params)
    _lib.ptlos_array(C.c_int(len(dist)), _p(dist), _p(mode), _p(h), _p(v), _p(sp), _p(out))
    return out


def recompute_cells(cell_station: np.ndarray, cell_dist: np.ndarray, prof: Profiles, params: ScoreParams = DEFAULT) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The fast recomputation: (los[nc] float32 on 0-100, slot[nc] int8 winning station slot, profile[nc] int8 winning profile) under `params`.

    Args:
        cell_station: ``[cells, K]`` station per slot.
        cell_dist: ``[cells, K]`` walking distance (m).
        prof: Station profiles.
        params: Scoring parameters.
    """
    st = np.ascontiguousarray(cell_station, dtype=np.int32); di = np.ascontiguousarray(cell_dist, dtype=np.uint16)
    nc, K = st.shape
    los = np.zeros(nc, dtype=np.float32); slot = np.full(nc, -1, dtype=np.int8); pidx = np.full(nc, -1, dtype=np.int8)
    sp = sp_array(params)
    _lib.recompute_cells(C.c_int(nc), C.c_int(K), C.c_int(prof.P), _p(st), _p(di), _p(prof.n), _p(prof.mode), _p(prof.h), _p(prof.v), _p(sp), _p(los), _p(slot), _p(pidx))
    return los, slot, pidx


def recompute_stops(prof: Profiles, params: ScoreParams = DEFAULT) -> np.ndarray:
    """Stop score of every (station, profile) slot, shape [S, P] float32 (0 for empty slots).

    Args:
        prof: Station profiles.
        params: Scoring parameters.
    """
    out = np.zeros((prof.S, prof.P), dtype=np.float32)
    sp = sp_array(params)
    _lib.recompute_stops(C.c_int(prof.S), C.c_int(prof.P), _p(prof.mode), _p(prof.h), _p(prof.v), _p(sp), _p(out))
    return out


def recompute_cells_fast(cell_station: np.ndarray, cell_dist: np.ndarray, prof: Profiles, params: ScoreParams = DEFAULT, ss: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Like recompute_cells, but the stop scores are computed once (or passed in `ss`, shape [S, P]) and each cell only does the walk decay.

    Args:
        cell_station: ``[cells, K]`` station per slot.
        cell_dist: ``[cells, K]`` walking distance (m).
        prof: Station profiles.
        params: Scoring parameters.
        ss: Optional precomputed stop scores ``[S, P]``.

    Returns:
        ``(los, slot, profile)`` as :func:`recompute_cells`.
    """
    st = np.ascontiguousarray(cell_station, dtype=np.int32); di = np.ascontiguousarray(cell_dist, dtype=np.uint16)
    nc, K = st.shape
    if ss is None:
        ss = recompute_stops(prof, params)
    ss = np.ascontiguousarray(ss, dtype=np.float32)
    los = np.zeros(nc, dtype=np.float32); slot = np.full(nc, -1, dtype=np.int8); pidx = np.full(nc, -1, dtype=np.int8)
    sp = sp_array(params)
    _lib.recompute_cells_ss(C.c_int(nc), C.c_int(K), C.c_int(prof.P), _p(st), _p(di), _p(prof.n), _p(prof.mode), _p(ss), _p(sp), _p(los), _p(slot), _p(pidx))
    return los, slot, pidx
