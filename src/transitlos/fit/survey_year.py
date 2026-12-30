"""Service and people of the year of a transit-use survey: stations opened later and buildings built later are left out."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Optional, Sequence, Union

import numpy as np
import polars as pl

if TYPE_CHECKING:
    import geopandas as gpd

#: station kinds of a service mode (1 tram, 2 rail); bus stops have too few dates
KINDS = {1: ("tram",), 2: ("metro", "rail")}


def survey_years(values: Iterable[Any]) -> np.ndarray:
    """Year of each survey date (``2018``, ``2018-05``); 0 = unknown."""
    text = pl.Series([None if v is None else str(v) for v in values], dtype=pl.String)
    return text.str.extract(r"^((?:19|20)\d{2})(?:\D|$)").cast(pl.Int32).fill_null(0).to_numpy()


def station_openings(lat: np.ndarray, lon: np.ndarray, mode: np.ndarray, area: Any = None, stations: Optional[list] = None, pbf: Union[str, Path, None] = None,
                     cache_dir: Union[str, Path, None] = None) -> pl.DataFrame:
    """Opening dates of the tram and rail stations of a run.

    Args:
        lat, lon: Coordinates of the stations (deg).
        mode: Service modes, one row per station and one column per option.
        area: Area of the station sources; None = the box of the stations.
        stations: Station tables; None loads Wikidata and OpenStreetMap (``pygeofeatures.transport.stations``).
        pbf: ``.osm.pbf`` of the OpenStreetMap stations.
        cache_dir: Cache of the Wikidata answers.

    Returns:
        ``stop`` (row number), ``mode``, ``opened``, ``closed``, ``bound``. A rail station near both a metro and a railway station has a row for each; one without a date is unknown (null).
    """
    import geopandas as gpd
    import shapely
    from pygeofeatures.transport import opening_dates
    from pygeofeatures.transport.opening import MAX_DISTANCE_M
    from pygeofeatures.transport.stations import load_osm_stations, load_wikidata_stations

    lat, lon, mode = np.asarray(lat, float), np.asarray(lon, float), np.asarray(mode)
    rows = [(s, m, kind) for m, kinds in KINDS.items() for s in np.flatnonzero((mode == m).any(axis=1)) for kind in kinds]
    schema = {"stop": pl.Int32, "mode": pl.Int8, "opened": pl.String, "closed": pl.String, "bound": pl.String}
    if not rows:
        return pl.DataFrame(schema=schema)
    stop, m, kind = (np.array(c) for c in zip(*rows))
    points = gpd.GeoDataFrame({"mode": kind}, geometry=gpd.points_from_xy(lon[stop], lat[stop]), crs=4326)
    area = tuple(points.total_bounds) if area is None else area
    if stations is None:
        wanted = sorted(set(kind))
        stations = [load_wikidata_stations(area, wanted, cache_dir=cache_dir), load_osm_stations(area, wanted, pbf)]
    dated = opening_dates(points, area, mode="mode", stations=stations)
    # a kind of station that is not there says nothing about the stop
    crs = points.estimate_utm_crs()
    at, there = np.asarray(points.geometry.to_crs(crs).values), np.zeros(len(points), bool)
    for table in stations:
        for k in set(kind):
            i, t = np.flatnonzero(kind == k), table[(table["mode"] == k).to_numpy()]
            if len(t):
                there[i[np.unique(shapely.STRtree(np.asarray(t.geometry.to_crs(crs).values)).query(at[i], predicate="dwithin", distance=MAX_DISTANCE_M[k])[0])]] = True
    text = lambda c: [None if v is None or v != v else str(v) for v in dated[c]]   # noqa: E731
    out = pl.DataFrame({"stop": stop, "mode": m, "opened": text("start_date"), "closed": text("end_date"), "bound": text("bound")}, schema=schema)
    return out.filter(pl.Series(there))


def opened_later(openings: pl.DataFrame, year: int) -> pl.DataFrame:
    """``stop, mode`` of the stations that did not exist yet at the end of a year; a station with any earlier or unknown opening is not among them."""
    import pandas as pd
    from pygeofeatures.transport import existed

    if not len(openings):
        return openings.select("stop", "mode")
    dates = pd.DataFrame({"start_date": openings["opened"].to_list(), "end_date": [None] * len(openings), "bound": openings["bound"].to_list()}, dtype=object)
    new = [v is not None and v == v and not v for v in existed(dates, f"{year}-12-31").astype(object).where(lambda s: s.notna(), None)]
    return openings.with_columns(pl.Series("new", new, dtype=pl.Boolean)).group_by("stop", "mode").agg(pl.col("new").all()).filter("new").select("stop", "mode").sort("stop", "mode")


def items_at(options: pl.DataFrame, openings: Optional[pl.DataFrame], cell_stops: pl.LazyFrame, cells: Sequence[str], years: np.ndarray, **limits: Any) -> pl.DataFrame:
    """The service items of the cells (``transitlos.access.items.items_from_scores``), each cell with the stations of its survey year.

    Args:
        options: Service options of the stations (``profile_table``).
        openings: Result of :func:`station_openings`; None: every station counts.
        cell_stops: The run's cell table.
        cells: H3 cells.
        years: Survey year of each cell; 0 = today's service.
        limits: Further arguments of ``items_from_scores``.

    Returns:
        ``cell`` (row number), ``mode``, ``h``, ``v``, ``d``, ordered by cell.
    """
    from ..access.items import items_from_scores

    years, cells = np.asarray(years), pl.Series(cells)
    if openings is None or not (years > 0).any():
        return items_from_scores(options, cell_stops, cells, **limits)
    parts = []
    for year in np.unique(years):
        i = np.flatnonzero(years == year)
        o = options
        if year > 0:
            o = options.join(opened_later(openings, int(year)).with_columns(pl.col("stop").cast(options["stop"].dtype), pl.col("mode").cast(options["mode"].dtype)), on=["stop", "mode"], how="anti",
                             maintain_order="left")
        t = items_from_scores(o, cell_stops, cells[i], **limits)
        parts.append(t.with_columns(pl.Series("cell", i[t["cell"].to_numpy()], dtype=t["cell"].dtype)))
    return pl.concat(parts).sort("cell", maintain_order=True)


def existing_people(cells: Sequence[str], people: np.ndarray, years: np.ndarray, buildings: gpd.GeoDataFrame) -> np.ndarray:
    """People of each cell in the buildings that stood at the end of its survey year.

    Args:
        cells: H3 cells of one resolution.
        people: People of each cell today.
        years: Survey year of each cell; 0 = no change.
        buildings: Buildings in the unified schema of ``pygeofeatures.buildings``.

    Returns:
        ``people`` times the share of the floor area that existed; a building without a year counts as existing.
    """
    import h3
    from pygeofeatures.buildings import existing_share

    years = np.asarray(years)
    wanted = np.unique(years[years > 0])
    if not len(wanted):
        return np.asarray(people)
    cells = pl.Series(cells, dtype=pl.String)
    share = existing_share(buildings, h3.get_resolution(cells[0]), [int(y) for y in wanted])
    t = pl.DataFrame({"h3_cell": cells, "year": pl.Series(years, dtype=pl.Int64)}).join(share, on=["h3_cell", "year"], how="left", maintain_order="left")
    return np.asarray(people) * t["existing_share"].fill_null(1.0).to_numpy()
