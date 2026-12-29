"""Which unit of a country lies in which: the parents of the census sections and districts of the ranking tab, for any country.

Three sources, in this order: a parent column in the study's own table (``place``, ``county``, ``district``), the codes (most countries number a unit with the code of its parent first), and the cells
(``rank_cells``: the parent where most of the unit's people live). The codes are only used when they fit nearly every unit, so an unrelated numbering is never read as a hierarchy.
"""
from __future__ import annotations

import os
from typing import Callable, Dict, Iterable, List, Optional

import numpy as np

FIT = 0.95   # share of the units whose code has to start with the code of a parent


def tables_root(chunk_dir: str) -> str:
    """The folder of the study's tables by first level unit: ``section_data`` inside the chunk folder, else the data folder next to the page."""
    own = os.path.join(chunk_dir, "section_data")
    return own if os.path.isdir(own) else os.path.dirname(os.path.dirname(os.path.abspath(chunk_dir)))


def parents_by_code(units: Iterable[str], parents: Iterable[str]) -> Optional[Dict[str, str]]:
    """``{unit: the longest parent code it starts with}``; None when the codes are no hierarchy."""
    units, known = list(units), {str(p) for p in parents}
    sizes, out = sorted({len(p) for p in known}, reverse=True), {}
    for u in units:
        hit = next((u[:n] for n in sizes if len(u) > n and u[:n] in known), None)
        if hit:
            out[u] = hit
    if not units or len(out) < FIT * len(units):
        return None
    if len(sizes) == 1:   # one code length: the parents that are missing in the list (a place without cells of its own) too
        out = {u: u[:sizes[0]] for u in units if len(u) > sizes[0]}
    return out


def parents_by_cells(chunk_dir: str, unit: str, parent: str) -> Dict[str, str]:
    """``{unit: the parent where most of its people live}`` from the cells of ``rank_cells`` (columns ``u_<level>``)."""
    import pandas as pd

    folder, parts = os.path.join(chunk_dir, "rank_cells"), []
    for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if f.endswith(".parquet"):
            try:
                d = pd.read_parquet(os.path.join(folder, f), columns=["u_" + unit, "u_" + parent, "population"])
            except Exception:  # noqa: BLE001 - a table without one of the levels
                continue
            parts.append(d.dropna().groupby(["u_" + unit, "u_" + parent], as_index=False)["population"].sum())
    if not parts:
        return {}
    d = pd.concat(parts).groupby(["u_" + unit, "u_" + parent], as_index=False)["population"].sum().sort_values("population")
    return dict(zip(d["u_" + unit].astype(str), d["u_" + parent].astype(str)))   # the last one of every unit has most people


def parents(chunk_dir: str, units: List[str], unit: str, parent: str, known: Iterable[str]) -> Dict[str, str]:
    """The parent of every unit that has one (see the module text)."""
    return parents_by_code(units, known) or parents_by_cells(chunk_dir, unit, parent)


def _tail(code: str, parent: str) -> str:
    return code[len(parent):] if parent and code.startswith(parent) and len(code) > len(parent) else code


def section_levels(chunk_dir: str, index: dict, unit_rows: Callable) -> Dict[str, List[dict]]:
    """The rows of the census sections and districts, from ``<folder of the first level unit>/section.geoparquet`` (GEOID, population, level_of_service and, if the study has them, ``place``,
    ``county`` and ``district``).

    Args:
        chunk_dir: Stats chunk folder.
        index: Its ``index.json``; ``district_digits``: the district of a section is that many first characters of its code.
        unit_rows: ``ranking_tab._unit_rows``.
    """
    import pandas as pd
    import pyarrow.parquet as pq

    states, root, parts = index["states"], tables_root(chunk_dir), []
    for st in states:
        f = os.path.join(root, st["key"], "section.geoparquet")
        if os.path.isfile(f):
            have = [c for c in ("place", "county", "district") if c in pq.read_schema(f).names]
            parts.append(pd.read_parquet(f, columns=["GEOID", "population", "level_of_service", *have]).assign(_state=st["key"]))
    if not parts:
        return {}
    d = pd.concat(parts, ignore_index=True)
    d["GEOID"] = d["GEOID"].astype(str)
    ids = d["GEOID"].drop_duplicates().tolist()
    names = {str(p["id"]): p["name"] for st in states for p in st["places"]}
    up = {}
    for level, group in (("place", "places"), ("county", "counties")):
        up[level] = dict(zip(d["GEOID"], d[level].astype(str))) if level in d else parents(chunk_dir, ids, "section", level, [p["id"] for st in states for p in st[group]])
    if "district" in d:
        dist = dict(zip(d["GEOID"], d["district"].astype(str)))
    elif index.get("district_digits"):
        dist = {g: g[:index["district_digits"]] for g in ids}
    else:
        dist = parents_by_cells(chunk_dir, "section", "district")

    def where(g: str) -> dict:
        return {k: up[level][g] for k, level in (("prov", "county"), ("muni", "place")) if g in up[level]}

    def name(g: str) -> str:
        m, k = up["place"].get(g, ""), dist.get(g)
        return f"{names.get(m, m)} - " * bool(m) + (f"district {_tail(k, m)} " if k else "") + f"section {_tail(g, k or m)}"

    out: Dict[str, List[dict]] = {}
    sections: List[dict] = []
    for key, g in d.groupby("_state", sort=False):
        sections += unit_rows(g, "GEOID", name, key, extra=where)
    if not sections:
        return {}
    out["section"] = sections
    groups: Dict[str, List[dict]] = {}
    for r in sections:
        if r["id"] in dist:
            groups.setdefault(dist[r["id"]], []).append(r)
    rows = []
    for k, items in groups.items():   # the exact mean; the median of a district is the people-weighted median of its sections
        w, m, md = (np.array([r[c] for r in items], float) for c in ("w_population", "mean_population", "median_population"))
        order = np.argsort(md, kind="stable")
        half = min(int(np.searchsorted(np.cumsum(w[order]), w.sum() / 2)), len(items) - 1)
        first = items[0]
        muni = first.get("muni", "")
        rows.append({"name": f"{names.get(muni, muni)} - " * bool(muni) + f"district {_tail(k, muni)}", "state": first["state"], "id": k, **{c: first[c] for c in ("prov", "muni") if c in first},
                     "w_population": round(float(w.sum()), 1), "mean_population": round(float((w * m).sum() / w.sum()), 2), "median_population": float(md[order][half])})
    if rows:
        out["district"] = rows
    return out
