"""The levels and sources that only the United States have on the ranking tab (``ranking_tab.py`` holds what every country shares): the Census metropolitan areas (CBSA) from the counties, the
electoral and school districts and tracts of the study's state tables, and the commuters by public transport of the American Community Survey."""
from __future__ import annotations

from typing import Union, Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    from pathlib import Path

import os
from typing import Dict, List

#: names of the levels of the US tables (their "place" is no municipality of the country's schema)
LABELS = {"state": "State", "cbsa": "Metro area (Census CBSA)", "county": "County", "place": "Place", "tract": "Census tract", "congressional": "Congressional district (national)",
          "legislative": "State legislative district", "school": "School district", "voting": "Voting district"}
def cbsa_rows(county_rows: List[dict], weights: Sequence[str]) -> List[dict]:
    """Official Census CBSAs (metro + micro areas): county rows aggregated by CBSA (mean exact, median = weighted median of county medians)."""
    from .ranking_tab import _set_share, _transit_of

    from pycensus.geometry.metro_areas import us_delineation

    try:
        d = us_delineation()
    except Exception as exc:  # noqa: BLE001
        print(f"[ranking] CBSA table unavailable: {exc!r}")
        return []
    by_fips = dict(zip(d["county"], zip(d["code"], d["name"], d["micro"])))
    groups: Dict[str, List[dict]] = {}
    for r in county_rows:
        hit = by_fips.get(r.get("id"))
        if hit:
            groups.setdefault(hit[0], []).append((r, hit))
    rows = []
    for code, items in groups.items():
        hit = items[0][1]
        row = {"name": hit[1] + (" (micro)" if hit[2] else ""), "state": items[0][0]["state"], "states": sorted({r["state"] for r, _ in items}), "id": code}
        for wcol in weights:
            ws = [(r.get("w_" + wcol), r.get("mean_" + wcol), r.get("median_" + wcol)) for r, _ in items if r.get("w_" + wcol)]
            if not ws:
                continue
            tot = sum(w for w, _, _ in ws)
            row["w_" + wcol] = round(tot, 1)
            row["mean_" + wcol] = round(sum(w * m for w, m, _ in ws) / tot, 2)
            acc, half = 0.0, tot / 2
            for w, _, md in sorted(ws, key=lambda x: x[2]):
                acc += w
                if acc >= half:
                    row["median_" + wcol] = md
                    break
        _set_share(row, _transit_of([r for r, _ in items]))   # CBSA = sum of ALL its counties
        if "mean_population" in row:
            rows.append(row)
    return rows


def cbsa_map() -> dict:
    """{county fips: CBSA code}; empty when the Census table cannot be read."""
    from pycensus.geometry.metro_areas import us_delineation

    try:
        d = us_delineation()
    except Exception:  # noqa: BLE001
        return {}
    return dict(zip(d["county"], d["code"]))


def extra_levels(data_root: str, states: list) -> Dict[str, List[dict]]:
    """The rows of the levels read from the state folders of the study (``data/<State>/...geoparquet``): tracts, school, congressional, state legislative and voting districts."""
    import pandas as pd

    from .ranking_tab import _unit_rows

    cols = ["GEOID", "population", "level_of_service"]
    res: Dict[str, List[dict]] = {}
    county_names = {c["id"]: c["name"] for st in states for c in st["counties"]}
    spec = {"congressional": ("congressional_district.geoparquet", "Congressional district"),
            "school": ("school_district.geoparquet", "School district"),
            "legislative": ("state_legislative_district.geoparquet", "State legislative district"),
            "voting": ("voting_district.geoparquet", "Voting district")}
    for lvl, (fn, label) in spec.items():
        rows: List[dict] = []
        for st in states:
            f = os.path.join(data_root, st["key"], fn)
            if os.path.isfile(f):
                rows += _unit_rows(pd.read_parquet(f, columns=cols), "GEOID", lambda g, st=st, label=label: f"{st['name']} - {label} {g[2:]}", st["key"])
        if rows:
            res[lvl] = rows
    tracts: List[dict] = []
    for st in states:
        base = os.path.join(data_root, st["key"], "counties")
        for cid in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            f = os.path.join(base, cid, "tract.geoparquet")
            try:
                if os.path.isfile(f):
                    tracts += _unit_rows(pd.read_parquet(f, columns=cols), "GEOID", lambda g, st=st: f"{county_names.get(g[:5], g[:5])}, {st['name']} - tract {g[5:]}", st["key"], extra=lambda g: {"prov": g[:5]})
            except Exception:  # a county file being rewritten by the data pipeline: skipped
                continue
    if tracts:
        res["tract"] = tracts
    return res


def commuters(data_root: str, states: list) -> Dict[str, Dict[str, tuple]]:
    """``{level: {unit id: (commuters by public transport, workers)}}`` of the American Community Survey; ``state`` has the states' own totals."""
    import pandas as pd

    counts: Dict[str, Dict[str, tuple]] = {}

    def read(f: Union[str, Path], lvl: str) -> None:
        try:
            d = pd.read_parquet(f, columns=["GEOID", "publicTransportCommuters", "acs5_workers"])
        except Exception:  # noqa: BLE001
            return
        w = pd.to_numeric(d["acs5_workers"], errors="coerce"); t = pd.to_numeric(d["publicTransportCommuters"], errors="coerce")
        ok = (w > 0) & t.notna()
        counts.setdefault(lvl, {}).update({g: (float(a), float(b)) for g, a, b in zip(d["GEOID"][ok].astype(str), t[ok], w[ok])})
    for st in states:
        base = os.path.join(data_root, st["key"])
        for lvl, fn in (("county", "county.geoparquet"), ("place", "place.geoparquet"), ("congressional", "congressional_district.geoparquet"),
                        ("school", "school_district.geoparquet"), ("legislative", "state_legislative_district.geoparquet"), ("voting", "voting_district.geoparquet")):
            if os.path.isfile(os.path.join(base, fn)):   # places / districts: resampled from block groups (a sub-municipal source: allowed)
                read(os.path.join(base, fn), lvl)
        cd = os.path.join(base, "counties")
        for cid in sorted(os.listdir(cd)) if os.path.isdir(cd) else []:
            f = os.path.join(cd, cid, "tract.geoparquet")
            if os.path.isfile(f):
                read(f, "tract")
    for st in states:
        try:
            d = pd.read_parquet(os.path.join(data_root, st["key"], "state.geoparquet"), columns=["publicTransportCommuters", "acs5_workers"])
        except Exception:  # noqa: BLE001
            continue
        counts.setdefault("state", {})[st["key"]] = (float(pd.to_numeric(d["publicTransportCommuters"]).sum()), float(pd.to_numeric(d["acs5_workers"]).sum()))
    return counts
