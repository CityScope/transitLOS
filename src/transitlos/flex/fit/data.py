"""The data of a fit: units (an area's observed transit use), their populated H3 cells and the cells' service items.

    unit   a geography with an observed transit share (block group, AGEB, centralidad, district): y of n counted people use transit
    cell   a populated H3 cell inside a unit (its centre in the unit), with its people
    item   one service option reaching a cell: mode, headway (min), speed (km/h) and distance (m) to the station
    group  an area (a city, a metro area): levels, dispersion, the slope of the score and control coefficients are per group
    fold   the spatial fold of a unit (cross-validation holds a fold out)

`FitData` holds numpy arrays; `FitData.tensors(device)` puts them on a device for the model. The builders `items_from_flex` and `assign_units` make
items and unit assignments from the files of a flex run (`stop_profiles`, `cell_stops`), whatever the area.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from typing import Optional, Sequence

#: the control that carries the density of a unit's place (log of residents per km2 within 1 km) and its global centring: curves can depend on it (ModelSpec.density_scale)
DENSITY_CONTROL, Z_MEAN, Z_SD = "log_density_1km", 7.0, 1.5
MODES = ("bus", "tram", "rail")
#: item speeds are clipped per mode (km/h): end-to-end speeds of express / intercity patterns reach 300 km/h
SPEED_CLIP = {0: (5.0, 70.0), 1: (5.0, 60.0), 2: (10.0, 130.0)}


@dataclass
class FitData:
    """Items, cells and units of one or more areas (group = area). Arrays are numpy until `tensors()`."""

    it_cell: np.ndarray
    it_mode: np.ndarray
    it_h: np.ndarray
    it_v: np.ndarray
    it_d: np.ndarray
    cell_unit: np.ndarray
    cell_pop: np.ndarray
    y: np.ndarray
    n: np.ndarray
    weight: np.ndarray
    group: np.ndarray
    fold: np.ndarray
    X: np.ndarray
    group_names: list = field(default_factory=list)
    control_names: list = field(default_factory=list)
    unit_ids: np.ndarray | None = None
    boost: np.ndarray | None = None      # extra weight of each unit in the FIT only (None = 1); the held-out scores keep the people weights
    group_lam: np.ndarray | None = None  # per group, how far its total weight is tempered (1 = every such group equal, 0 = plain people x boost; NaN or None = the fit's default); see `fit.group_weights`

    @property
    def n_unit(self) -> int:
        """Number of units (block groups)."""
        return len(self.y)

    @property
    def n_cell(self) -> int:
        """Number of cells."""
        return len(self.cell_unit)

    @property
    def n_group(self) -> int:
        """Number of groups (metros or places)."""
        return len(self.group_names)

    @staticmethod
    def concat(parts: list["FitData"]) -> "FitData":
        """Areas side by side: cell and unit indices offset, group ids renumbered in order (controls by name, missing = NaN)."""
        names = list(dict.fromkeys(c for p in parts for c in p.control_names))
        co = uo = go = 0
        cols = {k: [] for k in ("it_cell", "it_mode", "it_h", "it_v", "it_d", "cell_unit", "cell_pop", "y", "n", "weight", "group", "fold", "X", "ids", "boost", "lam")}
        gnames = []
        for p in parts:
            cols["it_cell"].append(p.it_cell.astype(np.int64) + co)
            cols["cell_unit"].append(p.cell_unit.astype(np.int64) + uo)
            for k in ("it_mode", "it_h", "it_v", "it_d", "cell_pop", "y", "n", "weight", "fold"):
                cols[k].append(getattr(p, k))
            cols["group"].append(p.group.astype(np.int64) + go)
            X = np.full((p.n_unit, len(names)), np.nan, np.float64)
            for j, c in enumerate(p.control_names):
                X[:, names.index(c)] = p.X[:, j]
            cols["X"].append(X)
            cols["boost"].append(np.ones(p.n_unit) if p.boost is None else p.boost)
            cols["lam"].append(np.full(p.n_group, np.nan) if p.group_lam is None else p.group_lam)
            cols["ids"].append(p.unit_ids if p.unit_ids is not None else np.arange(p.n_unit).astype(str))
            gnames += p.group_names
            co += p.n_cell
            uo += p.n_unit
            go += p.n_group
        cat = {k: np.concatenate(v) for k, v in cols.items()}
        return FitData(cat["it_cell"], cat["it_mode"], cat["it_h"], cat["it_v"], cat["it_d"], cat["cell_unit"], cat["cell_pop"], cat["y"], cat["n"],
                       cat["weight"], cat["group"], cat["fold"], cat["X"], gnames, names, cat["ids"], cat["boost"], cat["lam"])

    def aggregate(self, key: np.ndarray) -> "FitData":
        """Units with the same ``key`` (within a group) merged into one: transit and sample counts and people summed, controls and boost averaged by people, the cells of all of them kept.

        A coarser outcome area (tract, neighbourhood, district) has far less sampling noise than the survey or census units it is made of; the service
        term of the merged unit is the population-weighted mean of its cells' scores, as for any unit.
        """
        key = np.asarray(key).astype(str)
        _, first, inv = np.unique(np.char.add(self.group.astype(str), "|" + key), return_index=True, return_inverse=True)
        k = len(first)
        w = np.where(np.isfinite(self.weight) & (self.weight > 0), self.weight, 1.0)
        tot = np.bincount(inv, weights=w, minlength=k)

        def wmean(a: np.ndarray) -> np.ndarray:
            ok = np.isfinite(a)
            num = np.bincount(inv, weights=np.where(ok, a, 0.0) * w, minlength=k)
            den = np.bincount(inv, weights=ok * w, minlength=k)
            return np.where(den > 0, num / np.where(den > 0, den, 1.0), np.nan)

        X = np.column_stack([wmean(self.X[:, j]) for j in range(self.X.shape[1])]) if self.X.shape[1] else np.zeros((k, 0))
        boost = None if self.boost is None else np.nan_to_num(wmean(self.boost), nan=1.0)
        ids = np.asarray(key)[first]
        return FitData(self.it_cell, self.it_mode, self.it_h, self.it_v, self.it_d, inv[self.cell_unit].astype(np.int64), self.cell_pop,
                       np.bincount(inv, weights=self.y, minlength=k), np.bincount(inv, weights=self.n, minlength=k), np.bincount(inv, weights=self.weight, minlength=k),
                       self.group[first], self.fold[first], X, list(self.group_names), list(self.control_names), ids, boost, self.group_lam)

    def select_groups(self, keep: list[str]) -> "FitData":
        """The named areas only (re-indexed)."""
        gi = [self.group_names.index(g) for g in keep]
        um = np.isin(self.group, gi)
        return self.select_units(um, group_names=keep, group_map={g: i for i, g in enumerate(gi)})

    def select_units(self, um: np.ndarray, group_names: Optional[Sequence[str]]=None, group_map=None) -> "FitData":
        """The units in mask `um`, their cells and items (re-indexed)."""
        um = np.asarray(um, bool)
        new_u = np.full(self.n_unit, -1, np.int64)
        new_u[um] = np.arange(int(um.sum()))
        cm = um[self.cell_unit]
        new_c = np.full(self.n_cell, -1, np.int64)
        new_c[cm] = np.arange(int(cm.sum()))
        im = cm[self.it_cell]
        g = self.group[um]
        if group_map is not None:
            g = np.array([group_map[int(x)] for x in g], np.int64)
        return FitData(new_c[self.it_cell[im]], self.it_mode[im], self.it_h[im], self.it_v[im], self.it_d[im], new_u[self.cell_unit[cm]],
                       self.cell_pop[cm], self.y[um], self.n[um], self.weight[um], g, self.fold[um], self.X[um],
                       list(group_names or self.group_names), list(self.control_names), None if self.unit_ids is None else self.unit_ids[um], None if self.boost is None else self.boost[um],
                       self._group_lam_of(group_map))

    def _group_lam_of(self, group_map) -> Optional[np.ndarray]:
        """The groups' tempering after the groups are renumbered by ``group_map`` ({old index: new index}); unchanged without one."""
        if self.group_lam is None or group_map is None:
            return self.group_lam
        out = np.full(len(set(group_map.values())), np.nan)
        for old, new in group_map.items():
            out[new] = self.group_lam[old]
        return out

    @property
    def fit_weight(self) -> np.ndarray:
        """Weight of each unit in the fit: its people times its ``boost``."""
        return self.weight if self.boost is None else self.weight * self.boost

    def unserved_share(self) -> np.ndarray:
        """Share of each unit's people in cells with no service item at all."""
        has = np.zeros(self.n_cell, bool)
        has[self.it_cell] = True
        num = np.bincount(self.cell_unit, weights=self.cell_pop * ~has, minlength=self.n_unit)
        return num / np.maximum(np.bincount(self.cell_unit, weights=self.cell_pop, minlength=self.n_unit), 1e-12)

    def bad_share(self, h_max: float = 30.0, d_max: float = 1000.0) -> np.ndarray:
        """Share of each unit's people in cells with no service item within ``d_max`` metres that comes at most ``h_max`` minutes apart (no service counts as bad)."""
        best = np.full(self.n_cell, np.inf)
        ok = (self.it_d <= d_max) & np.isfinite(self.it_h)
        np.minimum.at(best, self.it_cell[ok], self.it_h[ok])
        bad = np.bincount(self.cell_unit, weights=self.cell_pop * (best > h_max), minlength=self.n_unit)
        return bad / np.maximum(np.bincount(self.cell_unit, weights=self.cell_pop, minlength=self.n_unit), 1e-12)

    def service_ramp(self, h0: float = 10.0, h1: float = 20.0, d_max: float = 1000.0) -> np.ndarray:
        """Mean over each unit's people of a ramp of the best headway at their cell: 0 up to ``h0`` minutes, 1 from ``h1`` on, linear between (no service counts as 1).

        Used to let a donor's units inform the curves only where service is as bad as the ramp says: not at all up to ``h0``, fully beyond ``h1``, gradually in between.
        """
        best = np.full(self.n_cell, np.inf)
        ok = (self.it_d <= d_max) & np.isfinite(self.it_h)
        np.minimum.at(best, self.it_cell[ok], self.it_h[ok])
        r = np.clip((np.where(np.isfinite(best), best, h1) - h0) / (h1 - h0), 0.0, 1.0)
        num = np.bincount(self.cell_unit, weights=self.cell_pop * r, minlength=self.n_unit)
        return num / np.maximum(np.bincount(self.cell_unit, weights=self.cell_pop, minlength=self.n_unit), 1e-12)

    def with_items(self, it_cell, it_mode, it_h, it_v, it_d) -> "FitData":
        """The same units and cells with other service items (a scenario: faster, more frequent or new service)."""
        d = FitData(**{**self.__dict__})
        d.it_cell, d.it_mode, d.it_h, d.it_v, d.it_d = (np.asarray(a) for a in (it_cell, it_mode, it_h, it_v, it_d))
        return d

    def tensors(self, dev: str="cpu") -> "Tensors":
        """The data as torch tensors on device ``dev``."""
        return Tensors(self, dev)


#: an item is no service when its headway is at least FAR_H minutes and it is more than FAR_D metres away, or its headway is at least VERY_FAR_H minutes and it is more than MID_D metres away
FAR_H, FAR_D, VERY_FAR_H, MID_D = 60.0, 1000.0, 120.0, 500.0


class Tensors:
    """FitData on the device; items sorted by cell (the per-cell maximum is a segment maximum)."""

    def __init__(self, d: FitData, dev) -> None:
        """Move the fit data ``d`` to the device ``dev``."""
        import torch

        usable = ~(((d.it_h >= FAR_H) & (d.it_d > FAR_D)) | ((d.it_h >= VERY_FAR_H) & (d.it_d > MID_D)))   # an item too slow and too far away is no service: cells left with none are the base cells
        o = np.argsort(d.it_cell, kind="stable")
        o = o[usable[o]]
        T = lambda a, dt=torch.float32: torch.as_tensor(np.ascontiguousarray(a), dtype=dt, device=dev)  # noqa: E731
        self.it_cell, self.it_mode = T(d.it_cell[o], torch.long), T(d.it_mode[o], torch.long)
        self.it_h, self.it_v, self.it_d = T(d.it_h[o]), T(d.it_v[o]), T(d.it_d[o])
        self.cell_unit, self.cell_pop = T(d.cell_unit, torch.long), T(d.cell_pop)
        self.cell_z = None
        if DENSITY_CONTROL in d.control_names:   # standardised log density of the cell's unit (the same constants everywhere, so places are comparable)
            z = (d.X[:, d.control_names.index(DENSITY_CONTROL)] - Z_MEAN) / Z_SD
            self.cell_z = T(np.nan_to_num(z)[d.cell_unit])
        self.y, self.n = T(d.y, torch.float64), T(np.maximum(d.n, 1e-6), torch.float64)
        self.group = T(d.group, torch.long)
        self.group_lam = None if d.group_lam is None else T(d.group_lam, torch.float64)
        self.n_unit, self.n_cell, self.n_group = d.n_unit, d.n_cell, d.n_group
        self.unit_pop = torch.zeros(self.n_unit, device=dev).index_add(0, self.cell_unit, self.cell_pop).clamp(min=1e-9)
        self.dev = dev


# ---------------------------------------------------------------------------------------------------------------------------------- builders
def items_from_flex(stop_profiles: pd.DataFrame, cell_stops: pd.DataFrame, cell_h3: np.ndarray, speed_clip: dict | None = None) -> pd.DataFrame:
    """The service items of the given cells from the files of a flex run.

    Args:
        stop_profiles: the run's station profiles: columns `mode_j`, `h_j`, `v_j` for each profile j (a station's service options).
        cell_stops: the run's cell table: `h3` and, for each of the K nearest stations, `stop_k` (station index, -1 none) and `dist_k` (m).
        cell_h3: the H3 ids of the cells, in the order of the fit data's cells.
        speed_clip: `{mode: (low, high)}` km/h (default `SPEED_CLIP`).

    Returns:
        One row per item: `cell` (index into `cell_h3`), `mode`, `h`, `v`, `d`; duplicates (same cell, mode, headway and speed: the nearest kept) dropped.
    """
    st = stop_profiles
    P = sum(1 for c in st.columns if c.startswith("mode_"))
    mode = np.column_stack([st[f"mode_{j}"] for j in range(P)]).astype(np.int16)
    hh = np.column_stack([st[f"h_{j}"] for j in range(P)]).astype(np.float32)
    vv = np.column_stack([st[f"v_{j}"] for j in range(P)]).astype(np.float32)
    cs = cell_stops
    K = sum(1 for c in cs.columns if c.startswith("stop_"))
    pos = pd.Series(np.arange(len(cs)), index=cs["h3"].astype(str))
    ci = pos.reindex(np.asarray(cell_h3).astype(str)).to_numpy()
    has = np.isfinite(ci)
    rows = ci[has].astype(np.int64)
    cell_idx = np.nonzero(has)[0]
    S = np.column_stack([cs[f"stop_{k}"].to_numpy() for k in range(K)])[rows]
    D = np.column_stack([cs[f"dist_{k}"].to_numpy() for k in range(K)])[rows].astype(np.float32)
    c_rep, k_rep = np.nonzero(S >= 0)
    stn, dist, cell = S[c_rep, k_rep], D[c_rep, k_rep], cell_idx[c_rep]
    out = []
    for j in range(P):
        m = mode[stn, j]
        ok = (m >= 0) & (hh[stn, j] > 0)
        out.append(pd.DataFrame({"cell": cell[ok], "mode": m[ok], "h": hh[stn[ok], j], "v": vv[stn[ok], j], "d": dist[ok]}))
    it = pd.concat(out, ignore_index=True)
    it = it.sort_values("d", kind="stable").drop_duplicates(["cell", "mode", "h", "v"], keep="first").sort_values(["cell", "mode"], kind="stable")
    clip = SPEED_CLIP if speed_clip is None else speed_clip
    lo = it["mode"].map({k: v[0] for k, v in clip.items()}).to_numpy(np.float32)
    hi = it["mode"].map({k: v[1] for k, v in clip.items()}).to_numpy(np.float32)
    it["v"] = np.clip(it["v"].to_numpy(np.float32), lo, hi)
    return it.reset_index(drop=True)


def assign_units(cell_h3: np.ndarray, units, nearest_within_m: float = 100.0) -> np.ndarray:
    """The index of the unit each cell's centre lies in (-1 outside every unit). `units`: a GeoDataFrame in EPSG:4326 (or any crs). Units drawn
    without the streets leave a street cell's centre outside: it goes to the nearest unit within `nearest_within_m`."""
    import geopandas as gpd
    import h3

    units = units.to_crs(4326).reset_index(drop=True)
    ll = np.array([h3.cell_to_latlng(h) for h in cell_h3])
    pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy(ll[:, 1], ll[:, 0]), crs=4326)
    j = gpd.sjoin(pts, units[["geometry"]].reset_index(names="unit"), how="left", predicate="within")
    j = j[~j.index.duplicated(keep="first")]
    u = j["unit"].fillna(-1).astype(int).reindex(range(len(cell_h3))).to_numpy().copy()
    miss = np.nonzero(u < 0)[0]
    if len(miss) and nearest_within_m > 0:
        b = units.total_bounds
        crs = "EPSG:%d" % ((32600 if (b[1] + b[3]) / 2 >= 0 else 32700) + int(((b[0] + b[2]) / 2 + 180) // 6) + 1)
        q = gpd.sjoin_nearest(pts.iloc[miss].to_crs(crs), units[["geometry"]].reset_index(names="unit").to_crs(crs), how="left", max_distance=nearest_within_m)
        q = q[~q.index.duplicated(keep="first")]
        u[q.index.to_numpy()] = q["unit"].fillna(-1).astype(int).to_numpy()
    return u


def spatial_folds(lon: np.ndarray, lat: np.ndarray, k: int = 5, seed: int = 0) -> np.ndarray:
    """Spatial cross-validation folds: units clustered by position (k-means on projected centroids, 5k clusters dealt out to k folds), so that
    neighbours fall in the same fold."""
    from scipy.cluster.vq import kmeans2

    xy = np.column_stack([lon * np.cos(np.radians(np.mean(lat))), lat])
    n_cl = min(len(xy), max(k * 5, k))
    rng = np.random.default_rng(seed)
    _, lab = kmeans2(xy, n_cl, seed=rng, minit="++")
    order = rng.permutation(n_cl)
    return np.array([int(np.where(order == c)[0][0]) % k for c in lab], np.int64)


def control_columns(d: FitData, names: list[str], per_group: bool = True, min_share: float = 0.5, classes: list | None = None) -> tuple[np.ndarray, list[str]]:
    """Controls standardised within each group (a missing value or a control a group lacks = its mean, 0 after standardising). With
    `per_group` each group has columns of its own (`group:control`, 0 in the other groups: every group its own coefficients); otherwise one column
    per control (one shared coefficient). A control a group has for under `min_share` of its units is left out of that group."""
    cols, out = [], []
    for g, gname in enumerate(d.group_names):
        m = d.group == g
        for c in names:
            if c not in d.control_names:
                continue
            v = d.X[:, d.control_names.index(c)]
            ok = m & np.isfinite(v)
            if ok.sum() < max(3, min_share * m.sum()) or np.std(v[ok]) <= 0:
                continue
            z = np.zeros(d.n_unit)
            z[ok] = (v[ok] - v[ok].mean()) / v[ok].std()
            if per_group:
                cols.append(z)
                out.append(f"{gname}:{c}")
            else:
                key = c if classes is None else f"{classes[g]}:{c}"
                j = out.index(key) if key in out else None
                if j is None:
                    cols.append(z)
                    out.append(key)
                else:
                    cols[j] = cols[j] + z
    return (np.column_stack(cols) if cols else np.zeros((d.n_unit, 0))), out
