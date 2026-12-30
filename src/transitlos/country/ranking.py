"""The transit shares of the ranking tab: every row of ``stats_chunks/ranking.json`` gets ``pred_share`` (the share the level of service predicts) and, where a survey covers it, ``transit_share`` (observed).

The observed one is the people-weighted mean of the survey areas of a place, only when they cover :data:`COVER` of its people and each belongs mostly to that place (:data:`INSIDE`): the value of a city is
never given to its districts. The people without a survey area take the rest of a coarser survey (:func:`with_coarse`), which only counts in places that hold nearly all of it (:data:`INSIDE_COARSE`). A
value converted from commuting marks the row (``transit_share_commute``); ``missing`` marks the places whose services are probably missing from the feeds, and those places keep their observed share. The
municipalities also get their metropolitan area (``metro``) and the sections their urban core (``core``).
"""
from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
import pandas as pd

from ..map.metro_areas import UN_LEVELS
from .spec import CountrySpec
from .tables import census_frame

log = logging.getLogger(__name__)
COVER, INSIDE, INSIDE_COARSE = 0.8, 0.5, 0.8
PART = 0.25     # a unit, a first level unit or a metropolitan area is marked when this share of its people live in marked municipalities


def with_coarse(cells: pd.DataFrame, zone: pd.Series, share: Mapping[str, float], commute: bool) -> pd.DataFrame:
    """``cells`` whose people without a survey area get the zone of a coarser survey of the same measure as their area.

    The value of what is left of a zone is the one that gives the whole zone its published share together with the survey areas inside it (between 0 and 1).

    Args:
        cells: ``unit, pop, share, commute`` (as in :func:`add_shares`) and, once a coarser survey is in it, ``coarse``.
        zone: The zone of every row (missing = none).
        share: ``{zone: published transit share}``.
        commute: Whether the shares are converted commuting shares.
    """
    d = cells.assign(coarse=cells["coarse"] if "coarse" in cells else False)
    known, zone = d["share"].notna(), zone.where(zone.isin(list(share)))
    people, rest = d["pop"].groupby(zone).sum(), d["pop"].where(~known, 0).groupby(zone).sum()
    counted = (d["pop"] * d["share"]).where(known, 0).groupby(zone).sum()
    left = ((pd.Series(share).reindex(people.index) * people - counted) / rest.where(rest > 0)).clip(0, 1)
    k = ~known & zone.notna()
    d.loc[k, "unit"] = "zone:" + zone[k].astype(str)
    d.loc[k, "share"] = zone[k].map(left)
    d.loc[k, "commute"] = commute
    d.loc[k, "coarse"] = True
    return d


def observed(cells: pd.DataFrame, place: pd.Series) -> dict:
    """``{place: (share, whether it is mostly converted commuting)}`` from the people of each survey area in each place."""
    d = cells.assign(place=place.to_numpy(), coarse=cells["coarse"] if "coarse" in cells else False)
    whole = d.groupby("unit")["pop"].sum()
    d = d.dropna(subset=["place"]).groupby(["place", "unit"], as_index=False).agg(pop=("pop", "sum"), share=("share", "first"), commute=("commute", "first"), coarse=("coarse", "first"))
    total = d.groupby("place")["pop"].sum()
    d = d[d["share"].notna() & (d["pop"] >= np.where(d["coarse"].astype(bool), INSIDE_COARSE, INSIDE) * d["unit"].map(whole))]
    g = d.assign(x=d["pop"] * d["share"], c=d["pop"] * d["commute"]).groupby("place")[["x", "c", "pop"]].sum()
    g = g[g["pop"] >= COVER * total.reindex(g.index)]
    return dict(zip(g.index, zip(g["x"] / g["pop"], g["c"] > 0.5 * g["pop"])))


def area_keys(spec: CountrySpec, chunks: Path, section: pd.Series) -> tuple:
    """``({ranking level: area of every row}, {"metro" | "core": {part: area}})`` of rows with their census section."""
    un = {level: json.loads((Path(chunks) / file).read_text(encoding="utf-8")).get(part, {}) if (Path(chunks) / file).is_file() else {} for level, (file, _, part) in UN_LEVELS.items()}
    sections = pd.concat([pd.DataFrame(census_frame(spec, c, spec.levels[3]).drop(columns="geometry")) for c in spec.finished()], ignore_index=True) if len(spec.section_digits) < 2 or not spec.unit_digits else None
    muni = spec.parent_of(section, "municipality", sections)
    unit = pd.Series(spec.unit_of(pd.DataFrame({"GEOID": section})), index=section.index) if spec.unit_digits else section.map(dict(zip(sections["GEOID"].astype(str), spec.unit_of(sections))))
    return {"section": section, "district": spec.parent_of(section, "district", sections), "place": muni, "county": unit, "metro": muni.map(un["metro"]), "core": section.map(un["core"]), "state": unit.map(spec.first_level)}, un


def add_shares(spec: CountrySpec, chunks: Path, cells: pd.DataFrame, missing: set, coarse: Sequence[tuple] = ()) -> None:
    """Adds the shares to ``ranking.json``.

    Args:
        spec: The country.
        chunks: The map's ``stats_chunks`` folder.
        cells: The people by survey area and census section: ``unit, section, pop, share, commute`` (``share`` missing where no survey covers them, ``commute`` True when it is a converted commuting share).
        missing: Ids of the municipalities whose services are probably missing from the feeds.
        coarse: Coarser surveys for the people without a survey area, the finest first: ``({municipality or unit id: zone}, {zone: share}, whether it is converted commuting)``.
    """
    f = Path(chunks) / "ranking.json"
    table = json.loads(f.read_text(encoding="utf-8"))
    cols = json.loads((Path(chunks) / "ranking_cols" / "columns.json").read_text(encoding="utf-8"))
    i = cols["columns"].index("predicted_transit_share")
    cells = cells.groupby(["unit", "section"], as_index=False).agg(pop=("pop", "sum"), share=("share", "first"), commute=("commute", "first"))
    s = cells["section"].astype(str)
    key, un = area_keys(spec, chunks, s)
    muni, unit = key["place"], key["county"]
    for zones, share, commute in coarse:
        cells = with_coarse(cells, muni.map(zones).fillna(unit.map(zones)), share, commute)
    lost = cells["pop"] * muni.isin(missing)
    for level, rows in table["levels"].items():
        if level not in key:
            continue
        f_level, pred = Path(chunks) / "ranking_cols" / level / f"{i}.json.gz", [None] * len(rows)
        if f_level.is_file():      # a level with a single area has none
            with gzip.open(f_level, "rt") as fh:
                pred = json.load(fh)
        real = observed(cells, key[level])
        part = lost.groupby(key[level]).sum() / cells["pop"].groupby(key[level]).sum()
        marked = set(part.index[part >= PART])
        for r, p in zip(rows, pred):
            for k in ("transit_share", "transit_share_commute", "missing"):
                r.pop(k, None)
            if str(r["state"] if level == "state" else r["id"]) in marked:
                r["missing"] = 1
            if p is not None:
                r["pred_share"] = round(p, 4)
            v = real.get(str(r["state"] if level == "state" else r["id"]))
            if v is not None:
                r["transit_share"] = round(float(v[0]), 4)
                if v[1]:
                    r["transit_share_commute"] = 1
            for area, part in (("metro", "place"), ("core", "section")):
                if level == part and r["id"] in un[area]:
                    r[area] = un[area][r["id"]]
        log.info(f"ranking, {level}: {sum('transit_share' in r for r in rows)} of {len(rows)} rows with an observed share")
    f.write_text(json.dumps(table, separators=(",", ":")), encoding="utf-8")
