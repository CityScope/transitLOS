"""Ranking tab of the stats panel of a nation-wide map of any country (maps whose stats come from per-state `stats_chunks/`).

`build_ranking_table(chunk_dir)` streams every `<state>.json.gz` once and writes `ranking.json`: for each geometry level that the chunks
carry (state / county / place), the population-weighted mean and median `level_of_service` of every unit, for each weight column that exists
(population, workplaces-like count columns). Levels whose geometry is not in the chunks (metropolitan areas, tracts, electoral districts,
school districts ...) are listed in the tab as "not available" rather than faked.
`RANKING_JS` is the tab: level picker, weight column, mean / median, restricted to the scope chosen in the scope bar.
"""
from __future__ import annotations

from typing import Union, Callable, Iterable, Sequence, Tuple
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    import pandas as pd

import gzip
import json
import os
from typing import Dict, List, Optional

import numpy as np

from .build.js_files import _js_file
from .metro_areas import UN_LEVELS
from .pop_range import POP_RANGE_JS
from .ranking_units import section_levels, tables_root

_WEIGHT_HINTS = ("workplace",)
BASE = {"muni": "place", "section": "section"}     # the level of the ranking that a unit of UN_LEVELS is


def _wstats(v: np.ndarray, w: np.ndarray, idx: int, n: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per-group weighted mean and weighted median of v (weights w) for group index idx in [0, n)."""
    m = (idx >= 0) & np.isfinite(v) & np.isfinite(w) & (w > 0)
    v, w, idx = v[m], w[m], idx[m]
    mean = np.full(n, np.nan)
    med = np.full(n, np.nan)
    tot = np.bincount(idx, weights=w, minlength=n)
    with np.errstate(all="ignore"):
        mean = np.bincount(idx, weights=w * v, minlength=n) / tot
    order = np.lexsort((v, idx))
    v, w, idx = v[order], w[order], idx[order]
    cw = np.cumsum(w)
    starts = np.searchsorted(idx, np.arange(n), side="left")
    ends = np.searchsorted(idx, np.arange(n), side="right")
    for g in range(n):
        a, b = starts[g], ends[g]
        if a == b:
            continue
        base = cw[a - 1] if a else 0.0
        half = base + (cw[b - 1] - base) / 2
        med[g] = v[min(a + int(np.searchsorted(cw[a:b], half)), b - 1)]
    return mean, med, tot


def _metro_rows(part_rows: List[dict], weights: Sequence[str], map_path: str, unit: str = "muni") -> List[dict]:
    """Metropolitan areas or urban cores from a {"areas": {code: name}, unit: {id: code}} file (``metro_areas.UN_LEVELS``): the rows of their parts aggregated
    (mean exact, median = weighted median of the medians of the parts)."""
    if not os.path.isfile(map_path):
        return []
    m = json.load(open(map_path))
    groups: Dict[str, List[dict]] = {}
    for r in part_rows:
        code = m[unit].get(r.get("id"))
        if code:
            groups.setdefault(code, []).append(r)
    rows = []
    for code, items in groups.items():
        centre = max(items, key=lambda r: r.get("w_population") or 0)   # the part with most people: its state is the one named next to the area
        row = {"name": m["areas"][code], "state": centre["state"], "states": sorted({r["state"] for r in items}), "id": code,
               "provs": sorted({r["prov"] for r in items if r.get("prov")}), "munis": sorted({r.get("muni") or r["id"] for r in items})}
        for wcol in weights:
            ws = [(r.get("w_" + wcol), r.get("mean_" + wcol), r.get("median_" + wcol)) for r in items if r.get("w_" + wcol) and r.get("mean_" + wcol) is not None]
            if not ws:
                continue
            tot = sum(w for w, _, _ in ws)
            row["w_" + wcol] = round(tot, 1)
            row["mean_" + wcol] = round(sum(w * mn for w, mn, _ in ws) / tot, 2)
            acc = 0.0
            for w, _, md in sorted(ws, key=lambda x: x[2]):
                acc += w
                if acc >= tot / 2:
                    row["median_" + wcol] = md
                    break
        _set_share(row, _transit_of(items))   # Spain metro area: only when EVERY municipality has survey data
        if "mean_population" in row:
            rows.append(row)
    return rows


def _unit_rows(df: pd.DataFrame, key: str, namer: Callable, state: str, extra: Optional[Callable] = None) -> List[dict]:
    """Rows (population-weighted mean / median level of service) of the units in `df` (cols GEOID/key, population, level_of_service)."""
    df = df[np.isfinite(df["level_of_service"]) & (df["population"] > 0)]
    if df.empty:
        return []
    codes, uniq = np.unique(df[key].astype(str).to_numpy(), return_inverse=True)[1], None
    uniq = np.unique(df[key].astype(str).to_numpy())
    mean, med, tot = _wstats(df["level_of_service"].to_numpy(float), df["population"].to_numpy(float), codes, len(uniq))
    rows = []
    for i, u in enumerate(uniq):
        if np.isfinite(mean[i]):
            r = {"name": namer(u), "state": state, "id": u, "w_population": round(float(tot[i]), 1),
                 "mean_population": round(float(mean[i]), 2), "median_population": round(float(med[i]), 2)}
            if extra:
                r.update(extra(u))
            rows.append(r)
    return rows


def _transit_of(items: Iterable[dict], min_cover: float = 1.0) -> Optional[tuple]:
    """Transit share of a larger area from its parts' COUNTS (sum of transit commuters / sum of commuters): only upscaling, never a share
    spread down. None unless the parts with data hold at least `min_cover` of the parts' population (1.0: every part must have data)."""
    tot = sum(r.get("w_population") or 0.0 for r in items)
    have = [r for r in items if r.get("transit_den")]
    cov = sum(r.get("w_population") or 0.0 for r in have)
    if not have or (tot > 0 and cov / tot < min_cover - 1e-9):
        return None
    num, den = sum(r["transit_num"] for r in have), sum(r["transit_den"] for r in have)
    return (round(num / den, 4), num, den) if den > 0 else None


def _set_share(row: dict, agg: Optional[tuple]) -> None:
    if agg:
        row["transit_share"], row["transit_num"], row["transit_den"] = agg


def _attach_transit_shares(out: Dict[str, List[dict]], chunk_dir: str, states: list, country: str) -> None:
    """`transit_share` (0-1) on the ranking rows, ONLY where the source publishes the geography or it is an exact sum of published parts (never a share spread down from a municipal or larger
    unit; values resampled from a sub-municipal source such as block groups are fine). The study puts the published counts in a file ``modal_split*.json`` next to its tables: ``{"muni": {id:
    {"public", "total"}}, "prov": {...}}``; the first level is summed from its provinces and the metropolitan areas from their municipalities, only when every part has data. The US has its own
    source (`ranking_us.commuters`)."""
    root = tables_root(chunk_dir)
    counts: Dict[str, Dict[str, tuple]] = {}
    if country == "us":
        from .ranking_us import commuters

        counts = commuters(root, states)
    else:
        files = sorted(f for f in os.listdir(root) if f.startswith("modal_split") and f.endswith(".json"))
        if not files:
            return
        with open(os.path.join(root, files[-1]), encoding="utf-8") as fh:
            ms = json.load(fh)
        for lvl, key in (("place", "muni"), ("county", "prov")):
            counts[lvl] = {k: (v["public"], v["total"]) for k, v in ms.get(key, {}).items() if v.get("total")}
    for lvl, m in counts.items():
        for r in out.get(lvl, []):
            c = m.get(str(r.get("state") if lvl == "state" else r.get("id")))
            if c and c[1] > 0:
                r["transit_num"], r["transit_den"], r["transit_share"] = c[0], c[1], round(c[0] / c[1], 4)
    if "state" not in counts:
        for r in out.get("state", []):
            _set_share(r, _transit_of([c for c in out.get("county", []) if c.get("state") == r.get("state")]))


def iso_code(country: Optional[str]) -> str:
    """Two-letter code (upper case) of a country key, name or ISO code; the text itself when pyCensus does not know it, '' for None."""
    if not country:
        return ""
    from pycensus import levels

    try:
        return levels.iso2(country) or country.upper()
    except ValueError:
        return country.upper()


def _money_factors(country: Optional[str]) -> Optional[dict]:
    """Multipliers from million USD at PPP (the unit of the costs) to the three moneys of the page: ``real`` (market USD: the price level), ``price`` (1) and ``income``
    (mean yearly incomes per million: 1e6 over the income), for the study's country; None when it is unknown."""
    if not country:
        return None
    from ..costs import params as P

    c = iso_code(country)
    inc = P.mean_income(c)
    return {"real": P.price_level(c), "price": 1.0, "income": (1e6 / inc) if inc == inc and inc > 0 else None}


def _attach_class_histograms(rows: List[dict], d: dict, idx: np.ndarray, n: int, los: np.ndarray) -> None:
    """For the units with a network cost, the residents ``W`` and the sum of residents x level of service ``S`` by density class and 5-point band of the score
    (5 x 20 numbers each, class-major): the page sums them for any goals, exactly when a goal is a multiple of 5 (``transitlos.scenarios.goals``)."""
    from transitlos.scenarios.goals import NO_GOAL, classify

    if "urbanization_smod" not in d or not any(r.get("cap") for r in rows):
        return
    cls = classify(np.nan_to_num(np.asarray(d["urbanization_smod"], dtype=float), nan=0.0).astype(int)).astype(int)
    pop = np.nan_to_num(np.asarray(d["population"], dtype=float), nan=0.0)
    band = np.clip(np.floor(np.nan_to_num(los) / 5.0), 0, 19).astype(int)
    ok = (idx >= 0) & (idx < n) & (cls != NO_GOAL)
    key = idx[ok] * 100 + cls[ok] * 20 + band[ok]
    W = np.bincount(key, weights=pop[ok], minlength=n * 100)
    S = np.bincount(key, weights=(pop * np.nan_to_num(los))[ok], minlength=n * 100)
    for r in rows:
        i = r["i"]
        if r.get("cap") and i < n:
            r["W"], r["S"] = np.rint(W[i * 100:(i + 1) * 100]).astype(int).tolist(), np.rint(S[i * 100:(i + 1) * 100]).astype(int).tolist()


def _state_cells(chunk_dir: str, st: dict) -> Optional[dict]:
    """Every cell of a state: its own table, or its counties' (``p_<id>.json.gz``) where the state's is a sample."""
    parts = [(i, os.path.join(chunk_dir, f"p_{c['id']}.json.gz")) for i, c in enumerate(st["counties"])]
    parts = [(i, f) for i, f in parts if os.path.isfile(f)]
    if not parts:
        path = os.path.join(chunk_dir, st["key"] + ".json.gz")
        return json.load(gzip.open(path)) if os.path.isfile(path) else None
    out: dict = {}
    n = 0
    for i, f in parts:
        d = json.load(gzip.open(f))
        k = len(d["h3_cell"])
        d["county"] = [i] * k
        for c in d.keys() | out.keys():
            out.setdefault(c, [None] * n).extend(d.get(c) or [None] * k)
        n += k
    return out


def build_ranking_table(chunk_dir: str, country: Optional[str] = None) -> str:
    """``ranking.json``: score and weights of every state, county and place from the stats chunks (and
    ``ranking_top.json``).

    Args:
        chunk_dir: Stats chunk folder (with ``index.json``).
        country: Country key or ISO code: its own levels and sources (US), and the prices and income that turn the costs into real money, price adjusted or mean incomes.

    Returns:
        Path of ``ranking.json``.
    """
    index = json.load(open(os.path.join(chunk_dir, "index.json")))
    states = index["states"]
    code = iso_code(country).lower()
    out: Dict[str, List[dict]] = {"state": [], "county": [], "place": []}
    weights_seen: List[str] = ["population"]
    for st in states:
        d = _state_cells(chunk_dir, st)
        if d is None:
            continue
        v = np.asarray(d["level_of_service"], dtype=float)
        wcols = ["population"] + [c for c in d if any(h in c.lower() for h in _WEIGHT_HINTS) and c.lower().replace("_", "") in ("workplaces", "popworkplacestotal", "lodeswacworkplaces", "statcanworkplaces", "siiclworkplaces", "baworkplaces")]
        for c in wcols:
            if c not in weights_seen:
                weights_seen.append(c)
        cols = {"state": (np.zeros(len(v), dtype=int), 1, [st["name"]]),
                "county": (np.asarray(d.get("county", [-1] * len(v)), dtype=int), len(st["counties"]), [c["name"] for c in st["counties"]]),
                "place": (np.asarray(d.get("place", [-1] * len(v)), dtype=int), len(st["places"]), [p["name"] for p in st["places"]])}
        if "unweighted" not in weights_seen:
            weights_seen.append("unweighted")
        for level, (idx, n, names) in cols.items():
            rows = [{"name": nm, "state": st["key"], "i": i} for i, nm in enumerate(names)]
            for c in wcols + ["unweighted"]:
                w = np.ones(len(v)) if c == "unweighted" else np.asarray(d[c], dtype=float)   # unweighted: every cell counts the same
                mean, med, tot = _wstats(v, w, idx, n)
                for i, r in enumerate(rows):
                    if np.isfinite(mean[i]):
                        r["w_" + c] = round(float(tot[i]), 1)
                        r["mean_" + c] = round(float(mean[i]), 2)
                        r["median_" + c] = round(float(med[i]), 2)
            if level in ("county", "place"):
                for r in rows:
                    e = (st["counties"] if level == "county" else st["places"])[r["i"]]
                    r["id"] = e["id"]
                    if level == "place" and e.get("c") is not None and 0 <= e["c"] < len(st["counties"]):
                        r["prov"] = st["counties"][e["c"]]["id"]     # the unit of the level above it
                    if e.get("vkm"):
                        r["vkm"] = e["vkm"]          # vehicle-km of a day of service inside the unit (the offer, always a day)
                    if e.get("cap"):
                        r["cap"], r["veh"] = e["cap"], e.get("veh", 0.0)    # construction cost of the network and its vehicles, million USD PPP
            elif st.get("vkm"):
                for r in rows:
                    r["vkm"] = st["vkm"]
                    if st.get("cap"):
                        r["cap"], r["veh"] = st["cap"], st.get("veh", 0.0)
            _attach_class_histograms(rows, d, idx, n, v)
            out[level].extend(r for r in rows if "mean_population" in r)
        # population + workplaces composite weight, when a workplaces column exists in the chunk
        jc = next((c for c in wcols if c != "population"), None)
        if jc:
            wpj = np.asarray(d["population"], dtype=float) + np.nan_to_num(np.asarray(d[jc], dtype=float))
            if "population+workplaces" not in weights_seen:
                weights_seen.append("population+workplaces")
            for level, (idx, n, names) in cols.items():
                mean, med, tot = _wstats(v, wpj, idx, n)
                rows = [r for r in out[level] if r["state"] == st["key"]]
                for r in rows:
                    i = r["i"]
                    if i < n and np.isfinite(mean[i]):
                        r["w_population+workplaces"], r["mean_population+workplaces"], r["median_population+workplaces"] = round(float(tot[i]), 1), round(float(mean[i]), 2), round(float(med[i]), 2)
    try:
        if code == "us":
            from .ranking_us import extra_levels

            out.update(extra_levels(tables_root(chunk_dir), states))
        else:
            out.update(section_levels(chunk_dir, index, _unit_rows))
    except Exception as exc:  # noqa: BLE001
        print(f"[ranking] extra levels skipped: {exc!r}")
    try:
        _attach_transit_shares(out, chunk_dir, states, code)
    except Exception as exc:  # noqa: BLE001
        print(f"[ranking] transit shares skipped: {exc!r}")
    if code == "us":
        from .ranking_us import cbsa_rows

        out["cbsa"] = cbsa_rows(out["county"], weights_seen)
        if not out["cbsa"]:
            del out["cbsa"]
    for level, (file, _, unit) in UN_LEVELS.items():
        rows = _metro_rows(out.get(BASE[unit], []), weights_seen, os.path.join(chunk_dir, file), unit)
        if rows:
            out[level] = rows
    path = os.path.join(chunk_dir, "ranking.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"levels": out, "weights": weights_seen, "money": _money_factors(country)}, f, separators=(",", ":"))
    write_ranking_top(chunk_dir, out)
    return path


_TOP_KEYS = ("name", "state", "states", "id", "mean_population", "w_population", "cap")


def write_ranking_top(chunk_dir: str, levels: Optional[dict] = None, money: Optional[dict] = None) -> str:
    """`ranking_top.json`: the state / county / place rows with only what the top bar's score needs, so the page does not download the
    whole ranking table (tens of MB) at start; `ranking.json` is fetched when the stats panel is opened.

    Args:
        chunk_dir: Stats chunk folder.
        levels: Ranking levels; ``None`` = read ``ranking.json``.
        money: Factors of the moneys of the page (``_money_factors``); ``None`` = read ``ranking.json``.

    Returns:
        Path of ``ranking_top.json``.
    """
    if levels is None or money is None:
        table = json.load(open(os.path.join(chunk_dir, "ranking.json")))
        levels, money = levels or table["levels"], money or table.get("money")
    top = {lv: [{k: r[k] for k in _TOP_KEYS if k in r} for r in levels.get(lv, [])] for lv in ("state", "county", "place")}
    path = os.path.join(chunk_dir, "ranking_top.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"levels": top, "money": money}, f, separators=(",", ":"))
    return path


# ---- "Rank by" any share / count column (2026-11-14, user) -------------------------------------------------------------------------------
# The study's stats-chunk step writes `rank_cells/<state>.parquet` (`write_rank_cells`): finer cells than the res-8 chunks (US res 9, Spain
# res 10) with the same map columns and, per ranking level, the id of the unit each cell centre falls in. `build_rank_columns` aggregates them
# for every level (count columns summed; share / rate / density / median ... columns population-weighted means, the rule of
# `build.is_relative_field`) and writes one small file per (level, column) aligned with that level's rows in `ranking.json`, fetched by the
# tab only when the column is picked.
RANK_SKIP = {"h3", "h3_cell", "county", "place", "level_of_service"}
RANK_CELLS = "rank_cells"
RANK_COLS = "ranking_cols"


def write_rank_cells(cells: pd.DataFrame, state_key: str, units: dict, out_dir: str) -> str:
    """`cells` (column `h3`, `population` and the map's numeric columns) + per level in `units` ({level: GeoDataFrame GEOID/geometry,
    or a callable on the joined ids}) the unit id of each cell centre -> `<out_dir>/rank_cells/<state_key>.parquet`.

    Args:
        cells: Cells with ``h3``, ``population`` and numeric columns.
        state_key: State key.
        units: ``{level: GeoDataFrame or function}``.
        out_dir: Stats chunk folder.

    Returns:
        Path of the parquet.
    """
    import geopandas as gpd
    import h3
    import pandas as pd

    df = cells.reset_index(drop=True)
    ll = np.asarray([h3.cell_to_latlng(c) for c in df["h3"].astype(str)], dtype=float).reshape(-1, 2)
    pts = gpd.GeoDataFrame({"_i": np.arange(len(df))}, geometry=gpd.points_from_xy(ll[:, 1], ll[:, 0]), crs=4326)
    out = {"population": pd.to_numeric(df.get("population"), errors="coerce").astype("float32")}
    for c in df.columns:
        if c not in RANK_SKIP and c != "population" and pd.api.types.is_numeric_dtype(df[c]):
            out[c] = pd.to_numeric(df[c], errors="coerce").astype("float32")
    out["u_state"] = np.full(len(df), state_key, dtype=object)
    derived = {}
    for level, g in units.items():
        if callable(g):
            derived[level] = g
            continue
        if g is None or not len(g):
            continue
        g = g[["GEOID", "geometry"]].to_crs(4326)
        j = gpd.sjoin(pts, g, how="left", predicate="within").drop_duplicates("_i").sort_values("_i")
        out["u_" + level] = j["GEOID"].astype(object).where(j["GEOID"].notna(), None).to_numpy()
    for level, fn in derived.items():   # e.g. Spain census district = the section id's first 7 characters
        out["u_" + level] = fn(out)
    path = os.path.join(out_dir, RANK_CELLS, state_key + ".parquet")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pd.DataFrame(out).to_parquet(path)
    return path


def _sig(v: float) -> Union[int, float, None]:
    if v is None or not np.isfinite(v):
        return None
    if v == 0:
        return 0
    return float(f"{v:.4g}")


def build_rank_columns(chunk_dir: str, country: str = "") -> int:
    """`ranking_cols/columns.json` + `ranking_cols/<level>/<i>.json` (see the block comment). Returns the number of files written.

    Args:
        chunk_dir: Stats chunk folder.
        country: Two-letter code of the country (the US has a grouping of its counties of its own).
    """
    import pandas as pd

    from .build import is_relative_field

    cdir = os.path.join(chunk_dir, RANK_CELLS)
    if not os.path.isdir(cdir):
        return 0
    table = json.load(open(os.path.join(chunk_dir, "ranking.json")))
    rows_by_level = table["levels"]
    files = sorted(f for f in os.listdir(cdir) if f.endswith(".parquet"))
    # extra groupings: the metropolitan areas, from the municipality ids (US CBSA: from the county ids)
    maps = {}
    if country == "us":
        from .ranking_us import cbsa_map

        cb = cbsa_map()
        if cb:
            maps["cbsa"] = ("county", cb)
    for level, (file, _, unit) in UN_LEVELS.items():
        if os.path.isfile(os.path.join(chunk_dir, file)):
            maps[level] = (BASE[unit], json.load(open(os.path.join(chunk_dir, file), encoding="utf-8"))[unit])
    cols, acc = None, {}   # acc[level][col] = (sum v*w or v, sum w) per unit id
    for f in files:
        d = pd.read_parquet(os.path.join(cdir, f))
        if cols is None:
            cols = []
        for c in d.columns:
            if not c.startswith("u_") and c != "population" and c not in cols:
                cols.append(c)
        w = d["population"].to_numpy(dtype=float)
        w = np.where(np.isfinite(w) & (w > 0), w, 0.0)
        levels = {c[2:]: d[c].to_numpy() for c in d.columns if c.startswith("u_")}
        for lvl, (base, m) in maps.items():
            if base in levels:
                levels[lvl] = np.array([m.get(x) if isinstance(x, str) else None for x in levels[base]], dtype=object)
        allc = [c for c in d.columns if not c.startswith("u_")]
        for lvl, ids in levels.items():
            ok = np.array([isinstance(x, str) and x != "" for x in ids])
            if not ok.any():
                continue
            u, inv = np.unique(ids[ok].astype(str), return_inverse=True)
            A = acc.setdefault(lvl, {})
            for c in allc:
                v = d[c].to_numpy(dtype=float)[ok]
                fin = np.isfinite(v)
                rel = is_relative_field(c)
                ww = w[ok] if rel else np.ones(fin.size)
                num = np.bincount(inv, weights=np.where(fin, v * ww if rel else v, 0.0), minlength=len(u))
                den = np.bincount(inv, weights=np.where(fin, ww, 0.0), minlength=len(u))
                prev = A.setdefault(c, {})
                for k, uid in enumerate(u):
                    if den[k] > 0:
                        a, b = prev.get(uid, (0.0, 0.0))
                        prev[uid] = (a + num[k], b + den[k])
    if not cols:
        return 0
    cols = ["population"] + [c for c in cols if c != "population"]
    rel = [bool(is_relative_field(c)) for c in cols]
    out_dir = os.path.join(chunk_dir, RANK_COLS)
    import shutil

    shutil.rmtree(out_dir, ignore_errors=True)
    import re

    pct_re = re.compile(r"(share|rate|ratio|pct|percent)$", re.I)
    vmax = {}
    for A in acc.values():   # percent-like columns stored as 0-1 (Spain) or 0-100 (US ACS): the tab needs the scale to show a %
        for i, c in enumerate(cols):
            if rel[i] and pct_re.search(c) and c in A:
                vmax[c] = max(vmax.get(c, 0.0), max((abs(t[0] / t[1]) for t in A[c].values() if t[1] > 0), default=0.0))
    pct = [0 if not (rel[i] and pct_re.search(c)) else (100 if vmax.get(c, 0.0) > 1.5 else 1) for i, c in enumerate(cols)]
    n, avail = 0, {}
    for lvl, rows in rows_by_level.items():
        A = acc.get(lvl)
        if not A:
            continue
        ids = [str(r.get("state")) if lvl == "state" else (str(r["id"]) if r.get("id") is not None else None) for r in rows]
        os.makedirs(os.path.join(out_dir, lvl), exist_ok=True)
        have = []
        for i, c in enumerate(cols):
            m = A.get(c)
            if not m:
                continue
            vals = []
            for uid in ids:
                t = m.get(uid) if uid is not None else None
                vals.append(None if t is None or t[1] <= 0 else _sig(t[0] / t[1] if rel[i] else t[0]))
            if sum(v is not None for v in vals) < 2:   # a column needs at least two units to rank
                continue
            with gzip.open(os.path.join(out_dir, lvl, f"{i}.json.gz"), "wt", encoding="utf-8", compresslevel=6) as fh:
                json.dump(vals, fh, separators=(",", ":"))
            have.append(i)
            n += 1
        avail[lvl] = have
    with open(os.path.join(out_dir, "columns.json"), "w") as fh:
        json.dump({"columns": cols, "relative": rel, "pct": pct, "levels": avail}, fh, separators=(",", ":"))
    return n


RANKING_JS = POP_RANGE_JS + _js_file("ranking_tab_js.js")   # the tab's script is in js/ranking_tab_js.js

def ranking_script(chunk_dir: str, rel_dir: str, view: dict, rebuild: bool = False) -> str:
    """The ranking tab of a nation-wide map, (re)building its tables when they are missing or older than the data.

    Args:
        chunk_dir: Stats chunk folder.
        rel_dir: Path of that folder relative to the page.
        view: What the page says about its country (:func:`transitlos.map.country_view.country_view`).
        rebuild: Rebuild every table.

    Returns:
        ``<script>`` block.
    """
    table = os.path.join(chunk_dir, "ranking.json")
    if rebuild or not os.path.isfile(table):
        build_ranking_table(chunk_dir, view["country"])
    elif not os.path.isfile(os.path.join(chunk_dir, "ranking_top.json")) or os.path.getmtime(os.path.join(chunk_dir, "ranking_top.json")) < os.path.getmtime(table):
        write_ranking_top(chunk_dir)
    if os.path.isdir(os.path.join(chunk_dir, RANK_CELLS)) and (rebuild or not os.path.isfile(os.path.join(chunk_dir, RANK_COLS, "columns.json"))
                                                                or os.path.getmtime(os.path.join(chunk_dir, RANK_COLS, "columns.json")) < os.path.getmtime(table)):
        try:
            print(f"[ranking] {build_rank_columns(chunk_dir, view['country'])} rank-by column files")
        except Exception as exc:  # noqa: BLE001
            print(f"[ranking] rank-by columns skipped: {exc!r}")
    cfg = {"dir": rel_dir, "labels": view["labels"], "unavailable": [], "rows": 14, "country": view["country"], "nation": view["nation_name"], "codes": view["codes"]}
    return "<script>\n" + RANKING_JS.replace("__RCFG__", json.dumps(cfg)) + "\n</script>\n"
