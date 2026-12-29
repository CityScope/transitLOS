"""Change the headway of routes and rebuild the profiles of the stations they serve, as the map editor does (frontend/edit.js): a port of its `headway`, `candidates`,
`selectProfiles` and the re-timed departures of `E.departures`. Departures of a station: arrays ``t`` (s after the window start), ``sec`` (direction), ``rank`` (mode 0 bus, 1 tram, 2 rail),
``dist`` (m), ``tm`` (s), ``route``, ``grp`` (feed group)."""
from __future__ import annotations

import math
from typing import Dict, List

import numpy as np

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Callable

CFG = dict(tau=0.30, gamma=2.0, delta=0.05, domH=0.10, domV=0.05, hMax=1e9, vMin=0.0, sMin=0.0)   # core.Config defaults
STEP = 5


def headway(times: np.ndarray, T: float) -> float:
    """``direction_subset.direction_headway_minutes`` of sorted departures (s after the window start) in a window of T s."""
    n = len(times)
    if not n:
        return math.inf
    s = float(np.sum(np.diff(times) ** 2)) if n > 1 else 0.0
    ini = times[0] + (T - times[-1])
    return (s + ini * ini) / T / 60.0


def candidates(dep: Dict[str, np.ndarray], T: float) -> List[dict]:
    """The (mode, headway, speed) options of a station from its departures (``profiles.feed_candidates``): per mode tier and minimum speed in 5 km/h steps; feed groups on their own, pooled."""
    grp = dep.get("grp")
    if grp is not None and len(grp):
        gs = np.unique(grp)
        if len(gs) > 1:
            out: List[dict] = []
            for g in gs:
                m = grp == g
                out += candidates({k: v[m] for k, v in dep.items() if k != "grp"}, T)
            return out
    t, sec, rank, dist, tm = (np.asarray(dep[k], float) for k in ("t", "sec", "rank", "dist", "tm"))
    good = np.isfinite(dist) & np.isfinite(tm) & (tm > 0)
    spd = np.where(good, dist / 1000.0 / np.where(tm > 0, tm, 1.0) * 3600.0, np.nan)
    out = []
    for mode in range(3):
        sel = rank >= mode
        if not sel.any():
            continue
        top = np.nanmax(spd[sel]) if np.isfinite(spd[sel]).any() else -math.inf
        top = math.floor(top / STEP) * STEP if math.isfinite(top) else 0
        seen = set()
        for k in range(int(round(top / STEP)) + 1):
            cut = k * STEP
            use = sel & ~(np.isfinite(spd) & (spd < cut))
            nk = int(use.sum())
            if not nk or nk in seen:
                continue
            seen.add(nk)
            s0, s1 = np.sort(t[use & (sec == 0)]), np.sort(t[use & (sec != 0)])
            hw = min(headway(s0, T), headway(s1, T))
            ok = use & good
            if not math.isfinite(hw) or not ok.any():
                continue
            out.append({"mode": mode, "h": hw, "v": dist[ok].sum() / 1000.0 / (tm[ok].sum() / 3600.0)})
    return out


def _select_core(it: List[dict], cap: int) -> List[int]:
    n, na = len(it), 3
    h = np.array([x["h"] for x in it]); v = np.array([x["v"] for x in it]); q = np.array([x["q"] for x in it]); mode = np.array([x["mode"] for x in it])
    lh, lv, qmax = math.log(h.max()) - math.log(h.min()), v.max() - v.min(), q.max()
    g = [(math.log(h.max()) - np.log(h)) / lh if lh > 1e-9 else np.ones(n), mode / 2.0, (v - v.min()) / lv if lv > 1e-9 else np.ones(n)]
    cl = lambda x: np.clip(x, 1e-3, 1.0)   # noqa: E731
    chosen = np.zeros(n, bool)
    out: List[int] = []

    def add(i: int) -> None:
        if not chosen[i] and len(out) < cap:
            chosen[i] = True
            out.append(i)
    add(int(np.argmax(q)))   # first max, as the JS loop
    from itertools import combinations
    for size in range(1, na):
        if len(out) >= cap:
            break
        for idx in combinations(range(na), size):
            has_mode = 1 in idx
            for li in range(3 if has_mode else 1):
                if len(out) >= cap:
                    break
                level = 2 - li if has_mode else -1
                m = (mode == level) if level >= 0 else np.ones(n, bool)
                if not m.any():
                    continue
                sc = np.exp(np.mean([np.log(cl(g[a])) for a in idx], axis=0))
                best = sc[m].max()
                ok = np.where(m & (sc >= best * (1 - CFG["tau"])))[0]
                if len(ok):
                    add(int(ok[np.argmax(q[ok])]))
    while len(out) < cap:
        pick, bgain, bd = -1, -1.0, 0.0
        G = np.stack(g, 1)
        for i in range(n):
            if chosen[i]:
                continue
            dm = min(math.sqrt(float(np.sum((G[i] - G[c]) ** 2)) / na) for c in out)
            qq = q[i] / qmax if qmax > 0 else 1.0
            gain = max(qq, 0.0) ** CFG["gamma"] * dm
            if gain > bgain:
                bgain, pick, bd = gain, i, dm
        if pick < 0 or bd < CFG["delta"]:
            break
        add(pick)
    return out


def select_profiles(cand: List[dict], P: int, qfun: Callable) -> List[dict]:
    """The at most ``P`` profiles kept of a station's options: floors, exact dominance, tolerance merge best first, then the core selection (``search_core.c select_profiles_one``). ``qfun(mode, h, v)``: stop score."""
    it = []
    for c in cand:
        if not (c["h"] <= CFG["hMax"]) or not (c["v"] >= CFG["vMin"]):
            continue
        q = float(qfun(c["mode"], c["h"], c["v"]))
        if q < CFG["sMin"]:
            continue
        it.append({"mode": c["mode"], "h": c["h"], "v": c["v"], "q": q})
    m = len(it)
    keep = [True] * m
    for i in range(m):
        for j in range(m):
            if i == j or not keep[i]:
                continue
            ge = it[j]["mode"] >= it[i]["mode"] and it[j]["h"] <= it[i]["h"] and it[j]["v"] >= it[i]["v"]
            eq = it[j]["mode"] == it[i]["mode"] and it[j]["h"] == it[i]["h"] and it[j]["v"] == it[i]["v"]
            if ge and (not eq or j < i):
                keep[i] = False
    ord_ = sorted([i for i in range(m) if keep[i]], key=lambda i: -it[i]["q"])   # stable: equal scores keep their order
    kept: List[int] = []
    for a in ord_:
        if not any(it[b]["mode"] >= it[a]["mode"] and it[b]["h"] <= it[a]["h"] * (1 + CFG["domH"]) and it[b]["v"] >= it[a]["v"] * (1 - CFG["domV"]) for b in kept):
            kept.append(a)
    it2 = [it[k] for k in kept]
    return it2 if len(it2) <= P else [it2[k] for k in _select_core(it2, P)]


def retimed(dep: Dict[str, np.ndarray], factor: Dict[int, float], T: float) -> Dict[str, np.ndarray]:
    """A station's departures with the headway of some routes multiplied (``factor[route]``): such a route runs a regular timetable at the new interval, from its departure
    closest to the middle of the window, in each direction."""
    keys = ("t", "sec", "rank", "dist", "tm", "route", "grp")
    cols = {k: [] for k in keys}
    route, sec = np.asarray(dep["route"]), np.asarray(dep["sec"])
    done = np.zeros(len(route), bool)
    for r in np.unique(route):
        for sc in np.unique(sec[route == r]):
            m = (route == r) & (sec == sc)
            f = factor.get(int(r), 1.0)
            idx = np.where(m)[0]
            if f == 1.0:
                for k in keys:
                    cols[k].append(np.asarray(dep[k])[idx])
                continue
            times = np.sort(np.asarray(dep["t"], float)[idx])
            step = headway(times, T) * f * 60.0
            anchor = times[np.argmin(np.abs(times - T / 2))]
            gen = []
            if step > 0 and math.isfinite(step):
                gen = list(np.arange(anchor, -1e-9, -step)) + list(np.arange(anchor + step, T + 1e-9, step))
            n = len(gen)
            d, tmv = np.asarray(dep["dist"], float)[idx], np.asarray(dep["tm"], float)[idx]
            dm = d[np.isfinite(d)].mean() if np.isfinite(d).any() else np.nan
            ok = np.isfinite(tmv) & (tmv > 0)
            tm = tmv[ok].mean() if ok.any() else np.nan
            for k, val in (("t", np.array(gen)), ("sec", np.full(n, sc)), ("rank", np.full(n, np.asarray(dep["rank"])[idx[0]])), ("dist", np.full(n, dm)), ("tm", np.full(n, tm)),
                           ("route", np.full(n, r)), ("grp", np.full(n, np.asarray(dep["grp"])[idx[0]]))):
                cols[k].append(val)
    return {k: (np.concatenate(v) if v else np.array([])) for k, v in cols.items()}
