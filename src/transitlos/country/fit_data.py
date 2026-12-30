"""The tables a national fit (:mod:`transitlos.fit.national`) reads, from the finished units of a country and its transit-use surveys.

``cells.parquet``: one row per populated res-11 cell of a unit's zone: ``id``, ``place`` (the unit), ``own`` (False: another unit's people in its margin), ``pop``, ``lit`` (literature score, 0-1), ``unit`` (row
number of its survey unit in ``units.parquet``, -1 without one) and the census and street columns. :mod:`transitlos.country.survey_units` adds the survey unit's observed share and weight, so the fit
reads the cells and nothing of the surveys. ``options.parquet``: the service options of the cells (``cell`` = row number, mode, headway, speed, walk) up to ``WALK_MAX`` and ``H_MAX``. ``units.parquet``:
the survey units with the transit share of the trips of every purpose (``share_all``).
"""
from __future__ import annotations

import functools
import os
import tempfile
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Iterable, Optional, Sequence

import numpy as np
import polars as pl

from .spec import CountrySpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import geopandas as gpd

WALK_MAX, H_MAX = 2500.0, 240.0      # m, min
#: controls of a fit: the common column names of the census and the streets
CENSUS = ("incomePerCapitaMean", "giniIndex", "ageMean", "under18_share", "over65_share", "female_share", "education_basic_or_less_share", "university_share", "foreign_born_share", "renter_rate",
          "dwellings_built_before_1945_share", "dwellings_built_1945_1970_share", "dwellings_built_after_2000_share", "unemployment_rate", "poverty_share", "street_length_m", "street_intersections")
COVER = 0.9        # a control counts when it is known for this share of the people of every unit


def units_of(spec: CountrySpec, code: str, layers: dict) -> Optional[gpd.GeoDataFrame]:
    """The survey units of a unit of the country (GeoDataFrame, EPSG:4326; empty without a survey) with their share of all trips from the survey layers ``{name: (polygons, column)}``."""
    import geopandas as gpd

    f = spec.unit(code) / "results" / "outcomes.parquet"
    if not f.is_file():
        return None
    o = gpd.read_parquet(f).to_crs(4326)
    o = o[o["share_tc"].notna()].reset_index(drop=True)
    o["share_all"] = np.nan
    points = gpd.GeoDataFrame({"i": np.arange(len(o))}, geometry=o.representative_point(), crs=4326)
    for b in set(o["basis"]) & set(layers):
        g, c = layers[b]
        j = gpd.sjoin(points[(o["basis"] == b).to_numpy()], g[[c, "geometry"]], how="left", predicate="within").drop_duplicates("i").set_index("i")
        o.loc[j.index, "share_all"] = j[c].to_numpy(float)
    return o if len(o) else None


def station_openings(spec: CountrySpec, pbf: Optional[Path] = None, cache_dir: Optional[Path] = None) -> pl.DataFrame:
    """Opening dates of the tram and rail stations of the country (:func:`transitlos.fit.survey_year.station_openings`), kept in ``station_openings.parquet`` of the scoring until that is run again."""
    from ..fit.survey_year import station_openings as dates

    f, stations = spec.scoring / "station_openings.parquet", spec.scoring / "stations.parquet"
    if not f.is_file() or f.stat().st_mtime < stations.stat().st_mtime:
        t = pl.read_parquet(stations, columns=["lat", "lon"])
        dates(t["lat"], t["lon"], np.load(spec.scoring / "profiles.npz")["mode"], pbf=pbf, cache_dir=cache_dir).write_parquet(f)
    return pl.read_parquet(f)


def survey_people(iso3: str, units: gpd.GeoDataFrame, years: np.ndarray, unit: np.ndarray, cells: pl.Series, people: np.ndarray, cache_dir: Optional[Path]) -> np.ndarray:
    """People of the cells in the buildings that stood in the survey year of their unit (``years`` of the units, 0 unknown; ``unit`` of each cell, -1 none)."""
    import geopandas as gpd
    from pygeofeatures.buildings import load_buildings

    from ..fit.survey_year import existing_people

    if not (years > 0).any():
        return people
    buildings = load_buildings(iso3, gpd.GeoDataFrame(geometry=units.geometry[years > 0]), cache_dir=cache_dir)
    return existing_people(cells, people, np.where(unit >= 0, years[unit], 0), buildings)


def unit_tables(spec: CountrySpec, code: str, layers: dict, census: Sequence[str], tmp: str, survey_year: bool = True, cache_dir: Optional[Path] = None) -> str:
    """Writes the tables of one unit into ``tmp``; returns a line to log."""
    from geohierarchy.h3_vector import cell_ids
    from ..access.items import assign_units, profile_table
    from ..fit.survey_year import items_at, survey_years

    folder = spec.unit(code)
    table = pl.scan_parquet(folder / "results" / "metro" / "downloads" / "h3_res11.parquet")
    names = table.collect_schema().names()
    number = lambda c: pl.col(c).cast(pl.Float64, strict=False)   # noqa: E731
    columns = [number(c).cast(pl.Float32) for c in census if c in names]
    if {"households", "singlePersonHouseholds"} <= set(names):
        columns.append((number("singlePersonHouseholds") / pl.when(number("households") > 0).then(number("households"))).cast(pl.Float32).alias("single_share"))
    pop = next(c for c in ("census_residents", "population") if c in names)
    t = (table.select(h3=pl.col("h3_cell").cast(pl.String), pop=number(pop).cast(pl.Float32), *columns).unique("h3", keep="first", maintain_order=True).filter(pl.col("pop") > 0)
         .join(pl.scan_parquet(folder / "scoring" / "own_cells.parquet").select(h3=pl.col("h3_cell").cast(pl.String), own=True).unique(), on="h3", how="left", maintain_order="left")
         .join(pl.scan_parquet(folder / "scoring" / "scores_default.parquet").select(pl.col("h3").cast(pl.String), lit=(pl.col("los") / 100).cast(pl.Float32)), on="h3", how="left", maintain_order="left").collect())
    o = units_of(spec, code, layers)
    unit = np.full(len(t), -1) if o is None else assign_units(t["h3"], o)
    years, openings, today = np.zeros(len(t), int), None, float(t["pop"].sum())
    if o is not None and survey_year and "survey_date" in o:
        of_unit = survey_years(o["survey_date"])
        years = np.where(unit >= 0, of_unit[unit], 0)
        openings = station_openings(spec)
        t = t.with_columns(pl.Series("pop", survey_people(spec.iso3, o, of_unit, unit, t["h3"], t["pop"].to_numpy(), cache_dir), dtype=pl.Float32))
    z = np.load(spec.scoring / "profiles.npz")
    it = items_at(profile_table(z["mode"], z["h"], z["v"]), openings, pl.scan_parquet(folder / "scoring" / "cell_stops.parquet"), t["h3"], years, speed_clip=spec.speed_clip, max_d=WALK_MAX, max_h=H_MAX)
    it.select("cell", m=pl.col("mode").cast(pl.Int8), h="h", v="v", d="d").write_parquet(f"{tmp}/{code}_options.parquet")
    t.select(pl.Series("id", cell_ids(t["h3"])), pl.lit(code).alias("place"), pl.col("own").fill_null(False), "pop", pl.col("lit").fill_null(0), pl.Series("unit", unit.astype(np.int32)),
             *[c for c in t.columns if c not in ("h3", "pop", "own", "lit")]).write_parquet(f"{tmp}/{code}_cells.parquet")
    if o is not None:
        import h3

        at = o.representative_point()
        o["pop"] = np.bincount(unit[unit >= 0], t["pop"].to_numpy()[unit >= 0], len(o))
        o["f7"] = [h3.latlng_to_cell(b, a, 7) for a, b in zip(at.x, at.y)]
        pl.from_pandas(o.drop(columns="geometry").assign(place=code)).write_parquet(f"{tmp}/{code}_units.parquet")
    return f"{code}: {0 if o is None else len(o)} units, {len(t)} cells, {len(it)} options, {1 - float(t['pop'].sum()) / max(today, 1.0):.1%} of the people in buildings after the survey"


def gaps(cells: pl.DataFrame) -> list:
    """The census columns that are not known everywhere: for less than :data:`COVER` of the people of some unit. A model takes nothing that a part of the country does not have."""
    columns = [c for c in cells.columns if c not in ("id", "place", "own", "pop", "lit", "unit")]
    share = lambda c: (pl.col("pop") * pl.col(c).cast(pl.Float64).fill_nan(None).is_not_null()).sum() / pl.col("pop").sum()   # noqa: E731
    known = cells.filter("own").group_by("place").agg(*[share(c).alias(c) for c in columns]).sort("place")
    out = []
    for c in columns:
        low = known.filter(pl.col(c) < COVER).sort(c)
        if len(low):
            out.append(c)
            print(f"left out, not known everywhere: {c} ({len(low)} units, {low[c][0]:.0%} of the people in {low['place'][0]})", flush=True)
    return out


def assemble(tmp: str, codes: list, out: Path) -> None:
    """One table of each kind for the country; the row numbers of the units become those of the country."""
    cells, options, units, nc, nu = [], [], [], 0, 0
    for code in codes:
        c = pl.read_parquet(f"{tmp}/{code}_cells.parquet")
        cells.append(c.with_columns(pl.when(pl.col("unit") >= 0).then(pl.col("unit") + nu).otherwise(-1).cast(pl.Int32).alias("unit")))
        options.append(pl.read_parquet(f"{tmp}/{code}_options.parquet").with_columns(pl.col("cell") + nc))
        f = Path(f"{tmp}/{code}_units.parquet")
        if f.is_file():
            units.append(pl.read_parquet(f))
            nu += len(units[-1])
        nc += len(c)
    table = pl.concat(cells, how="diagonal_relaxed")
    table.drop(gaps(table)).write_parquet(out / "cells.parquet")
    for name, parts in (("options", options), ("units", units)):
        pl.concat(parts, how="diagonal_relaxed").write_parquet(out / f"{name}.parquet")


def write_own_cells(spec: CountrySpec, codes: Optional[Iterable[str]] = None) -> None:
    """``scoring/own_cells.parquet`` of the units: the res-11 cells whose centre lies in the unit (the fits' interpreter has no geopandas to find them)."""
    import pandas as pd

    from .tables import own_cells

    for code in spec.finished(list(codes or [])):
        df = pd.read_parquet(spec.downloads(code) / "h3_res11.parquet", columns=["h3_cell"])
        pd.DataFrame({"h3_cell": df["h3_cell"][own_cells(spec, code, df["h3_cell"])].astype(str).to_numpy()}).to_parquet(spec.unit(code) / "scoring" / "own_cells.parquet")
        print(code, flush=True)


def write(spec: CountrySpec, out: Path, layers: dict, census: Sequence[str] = CENSUS, workers: Optional[int] = None, survey_year: bool = True,
          pbf: Optional[Path] = None, cache_dir: Optional[Path] = None) -> None:
    """Writes the three tables and the neighbour disks into ``out``.

    Args:
        spec: The country, its units run (``results/outcomes.parquet``: survey units with ``share_tc`` and ``basis``, the name of their survey).
        out: Folder of the fit.
        layers: ``{survey: (polygons in EPSG:4326, column with the transit share of the trips of every purpose, transit / (transit + motorized))}``.
        census: Controls to keep.
        workers: Units at the same time (default ``STUDY_PARALLEL`` or 4).
        survey_year: Count only the stations and the buildings of the year of each survey (column ``survey_date`` of the units; :mod:`transitlos.fit.survey_year`).
        pbf: ``.osm.pbf`` of the country, for the opening dates of the stations.
        cache_dir: Cache of the buildings and of the Wikidata answers.
    """
    from .share_model import write_disks

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    codes = sorted(p.parents[1].name for p in (spec.root / spec.units_folder).glob("*/scoring/own_cells.parquet"))
    if survey_year:
        station_openings(spec, pbf, cache_dir)     # once, before the workers need it
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        with ProcessPoolExecutor(workers or int(os.environ.get("STUDY_PARALLEL", "4")), mp_context=get_context("spawn")) as ex:     # polars does not survive a fork
            for r in ex.map(functools.partial(unit_tables, spec, layers=layers, census=census, tmp=tmp, survey_year=survey_year, cache_dir=cache_dir), codes):
                print(r, flush=True)
        assemble(tmp, codes, out)
    write_disks(out, spec.center)
