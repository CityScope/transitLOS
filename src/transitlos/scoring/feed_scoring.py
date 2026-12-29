"""Stop scoring of every area = the same scoring as the US study (`best_subset_scoring`, `stop_merge`):

  * `best_subset_stop_scores`: each station gets its BEST achievable score over mode tiers (bus+tram+rail / tram+rail / rail only)
    crossed with minimum-speed cutoffs, headways re-derived per subset (never a naive recombination), 06:00-22:00 window;
  * strict 150 m station grouping (`GTFS_STOP_GROUPING=complete`: no two stops of a group are farther apart than that);
  * feeds without service on the analysis date (expired / not started) are NOT combined with the others: each is scored alone on its
    own representative date and every group's stops are concatenated;
  * `merge_same_location_stops`: one row per location, best score kept, route lists joined.

Only the pieces that are specific to the US study are replaced: the route mode (bus/tram/rail) comes from each route's GTFS `route_type`
(no NTD), and the analysis date from `transitlos.transit.stops.pick_analysis_date` (automatic, per feed or shared) or an explicit pin.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from datetime import date, time
from pathlib import Path
from typing import TYPE_CHECKING, Dict, Optional, Sequence, Tuple, Union

import geopandas as gpd
import pandas as pd
import polars as pl

os.environ["GTFS_STOP_GROUPING"] = "complete"  # read by pyGTFSHandler at Feed construction

if TYPE_CHECKING:
    from pyGTFSHandler.feed import Feed

logger = logging.getLogger(__name__)
STOP_GROUP_DISTANCE_M = 150.0
_CANONICAL_ROUTE_TYPE = {"bus": 3, "tram": 0, "rail": 2}


def _route_modes(dirs: Sequence[Path]) -> pl.DataFrame:
    """`route_id, scoring_mode` ('bus' / 'tram' / 'rail') from each route's GTFS route_type."""
    from transitlos.scoring.mrc import mode_category

    frames = []
    for file_id, d in enumerate(dirs):   # file_id = position in the Feed's gtfs_dirs list
        p = d / "routes.txt"
        if not p.is_file():
            continue
        try:
            routes = pl.read_csv(p, infer_schema_length=0, truncate_ragged_lines=True)
            routes = routes.rename({c: c.strip().lstrip("﻿") for c in routes.columns})
            if "route_type" in routes.columns:
                modes = [mode_category(int(v) if v not in (None, "") and str(v).strip().lstrip("-").isdigit() else None)
                         for v in routes["route_type"].to_list()]
            else:
                modes = ["bus"] * len(routes)
            frames.append(pl.DataFrame({"route_id": routes["route_id"].cast(pl.Utf8), "scoring_mode": modes, "file_id": [file_id] * len(routes)}))
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"{d}: could not read route modes ({exc}); treating its routes as bus")
    if not frames:
        return pl.DataFrame(schema={"route_id": pl.Utf8, "scoring_mode": pl.Utf8})
    return pl.concat(frames, how="diagonal_relaxed").unique(["route_id", "file_id"], keep="first")


_HOLIDAYS: dict = {}   # (country, region, year) -> {iso date: name}, looked up once per area


def _holiday_name(day: date, aoi: gpd.GeoDataFrame) -> Optional[str]:
    """The public holiday the date falls on in the area's country and region (None when it is none, or the holiday service is unreachable)."""
    try:
        from datetime import timedelta

        from pyGTFSHandler.utils import date_parsing, geocoding

        c = aoi.to_crs(4326).union_all().centroid
        key = (round(c.y, 1), round(c.x, 1), day.year)
        if key not in _HOLIDAYS:
            country, region = geocoding.get_country_region(c.y, c.x)
            _HOLIDAYS[key] = {str(date(1970, 1, 1) + timedelta(days=int(n))): name
                              for n, name in date_parsing.get_holidays(day.year, country, region).select("date", "name").iter_rows()}
        return _HOLIDAYS[key].get(day.isoformat())
    except Exception:  # noqa: BLE001
        return None


def day_label(day: date, aoi: Optional[gpd.GeoDataFrame] = None) -> str:
    """`Tuesday 2026-12-01` plus `, public holiday: <name>` when it is one."""
    h = _holiday_name(day, aoi) if aoi is not None else None
    return f"{day:%A} {day.isoformat()}" + (f", public holiday: {h}" if h else "")


def _service_check(d: Path, day: date, aoi: gpd.GeoDataFrame, group_m: float, strict: bool = False) -> tuple:
    """`(fits, why not)`: whether the feed can be scored on `day`, and if not what is wrong with the date for it."""
    from pyGTFSHandler.feed import Feed

    none = "it has no service that day (outside its calendar, or no trips that day of the week)"
    try:
        feed = Feed(gtfs_dirs=[str(d)], aoi=aoi, start_date=day, end_date=day, stop_group_distance=group_m)
        if feed.trips.lf.limit(1).collect().height == 0:
            return False, none
    except Exception as exc:  # noqa: BLE001 -- the feed library raises when a date has no trips at all
        if "no trips found" in str(exc).lower():
            return False, none
        raise
    if strict:   # the date was chosen by the user: used as it is
        return True, ""
    from transitlos.transit.day_check import day_volume_ratio

    try:
        r = day_volume_ratio(d, day)
    except Exception:  # noqa: BLE001
        r = None
    if r is not None and not (0.8 <= r <= 1.25):
        return False, f"it runs {r:.0%} of its usual trips for that day of the week"
    return True, ""


def _has_service_on(d: Path, day: date, aoi: gpd.GeoDataFrame, group_m: float, strict: bool = False) -> bool:
    from pyGTFSHandler.feed import Feed

    feed = Feed(gtfs_dirs=[str(d)], aoi=aoi, start_date=day, end_date=day, stop_group_distance=group_m)
    if feed.trips.lf.limit(1).collect().height == 0:
        return False
    if strict:   # the date was chosen by the user: used as it is
        return True
    # a holiday or a normal day, never a mix: reduced / holiday service on the shared date -> scored alone on the feed's own typical day
    from transitlos.transit.day_check import day_volume_ratio

    try:
        r = day_volume_ratio(d, day)
    except Exception:  # noqa: BLE001
        r = None
    if r is not None and not (0.8 <= r <= 1.25):
        logger.warning(f"feed {d.name}: {day} runs {r:.0%} of its usual trips for that weekday -- scored on its own typical day")
        return False
    return True


def score_city_stops(
    gtfs_dirs: Sequence[Union[str, Path]],
    aoi: gpd.GeoDataFrame,
    per_feed: bool = False,
    date_range: Optional[Union[Tuple, Dict[str, Tuple]]] = None,
    start_time: time = time(6, 0),
    end_time: time = time(22, 0),
    stop_group_distance: float = STOP_GROUP_DISTANCE_M,
    stop_table_sink: Optional[list] = None,
    day_type: str = "weekday",
    strict_date: bool = False,
) -> gpd.GeoDataFrame:
    """One scored row per station of a city.

    Feeds with service on the shared date are loaded together, the others on
    their own date.

    Args:
        gtfs_dirs: GTFS folders; those without ``stops.txt`` are skipped.
        aoi: City area.
        per_feed: Score every feed on its own.
        date_range: Pinned ``(start, end)``, or per folder name.
        start_time: Start of the daily window.
        end_time: End of the daily window.
        stop_group_distance: Metres within which stops form a station.
        stop_table_sink: Gets one table of real stops per load.
        day_type: ``"weekday"``, ``"saturday"`` or ``"sunday"``.
        strict_date: Keep a pinned date even if a feed's volume is unusual.

    Returns:
        Stations with ``stop_score``, sub-scores, ``mode_category`` and ``analysis_date``.

    Raises:
        ValueError: If no feed gives a scored stop.
    """
    dirs = [Path(d) for d in gtfs_dirs if (Path(d) / "stops.txt").is_file()]
    scorer = _CityScorer(aoi, date_range, start_time, end_time, stop_group_distance, stop_table_sink, day_type, strict_date)

    if per_feed:
        for d in dirs:
            scorer.alone(d)
    else:
        scorer.together(dirs)

    frames = scorer.frames
    if not frames:
        raise ValueError(f"score_city_stops: no feed produced any scored stop inside the AOI ({[d.name for d in dirs][:5]}...)")
    all_stops = pl.concat([pl.from_pandas(f) if isinstance(f, pd.DataFrame) else f for f in frames], how="diagonal_relaxed").to_pandas()
    gdf = gpd.GeoDataFrame(all_stops, geometry=gpd.points_from_xy(all_stops["stop_lon"], all_stops["stop_lat"]), crs=4326)
    from ..transit.stop_merge import merge_same_location_stops

    gdf = merge_same_location_stops(gdf)
    gdf["mode_category"] = gdf["scoring_mode"]
    gdf["route_type"] = gdf["scoring_mode"].map(_CANONICAL_ROUTE_TYPE)
    return gdf


@dataclass
class _CityScorer:
    """The loads of one city; scored tables collect in ``frames``."""

    aoi: gpd.GeoDataFrame
    date_range: Optional[Union[Tuple, Dict[str, Tuple]]]
    start_time: time
    end_time: time
    stop_group_distance: float
    stop_table_sink: Optional[list]
    day_type: str
    strict_date: bool
    frames: list = field(default_factory=list)

    def load(self, group: Sequence[Path], day: Optional[date] = None) -> "Feed":
        """The feeds of ``group``, limited to ``day`` if given."""
        from pyGTFSHandler.feed import Feed

        dates = {} if day is None else {"start_date": day, "end_date": day}
        return Feed(gtfs_dirs=[str(d) for d in group], aoi=self.aoi, stop_group_distance=self.stop_group_distance, **dates)

    def pick_date(self, feed: "Feed") -> date:
        """The typical ``day_type`` of a feed."""
        from transitlos.transit.stops import pick_analysis_date

        return pick_analysis_date(feed, day_type=self.day_type)

    def pinned(self, d: Path) -> Optional[date]:
        """The date asked for a feed folder."""
        r = self.date_range.get(d.name) if isinstance(self.date_range, dict) else self.date_range
        return None if r is None else (r[0].date() if hasattr(r[0], "date") else r[0])

    def score(self, group: Sequence[Path], day: date, feed: Optional["Feed"] = None) -> Optional[pd.DataFrame]:
        """Scored stations of one load, or None."""
        from .best_subset import best_subset_stop_scores

        feed = feed or self.load(group, day)
        scored = best_subset_stop_scores(feed, day, _route_modes(group), self.start_time, self.end_time)
        if scored.empty:
            return None
        scored = feed.add_stop_coords(scored)
        scored["analysis_date"] = day.isoformat()
        if self.stop_table_sink is not None:   # every real stop_id at its own location, with its own routes / mode (the map draws these)
            from transitlos.transit.stop_table import stop_table_from_feed

            tbl = stop_table_from_feed(feed, scored)
            tbl["analysis_date"] = day.isoformat()
            self.stop_table_sink.append(tbl)
        return scored

    def _day_of(self, d: Path, feed: "Feed") -> date:
        """Pinned date of a feed, replaced by its typical day if unusual there."""
        day = self.pinned(d)
        if day is None:
            return self.pick_date(feed)
        from transitlos.transit.day_check import day_volume_ratio

        try:
            _r = day_volume_ratio(d, day)
        except Exception:  # noqa: BLE001
            _r = None
        if _r is not None and not (0.8 <= _r <= 1.25) and not self.strict_date:
            return self.pick_date(feed)
        return day

    def alone(self, d: Path, requested: Optional[date] = None, reason: str = "") -> None:
        """Score one feed on its own date; failures are logged and skipped."""
        try:
            day = self.pinned(d)
            requested = requested or day
            feed = self.load([d])
            day = self._day_of(d, feed)
            try:
                out = self.score([d], day, self.load([d], day))
            except Exception as exc_day:  # noqa: BLE001 -- a pinned / shared date outside this feed's calendar (expired feed): its own date
                own = self.pick_date(feed)
                if own == day:
                    raise
                logger.warning(f"feed {d.name}: no service on {day} ({str(exc_day)[:80]}); scored on its own date {own}")
                print(f"[stop-scoring] feed {d.name}: no service on {day}; scored on its own date {own}", flush=True)
                day = own
                out = self.score([d], day, self.load([d], day))
        except Exception as exc:  # noqa: BLE001 -- e.g. nothing of this feed inside the AOI
            logger.warning(f"feed {d.name}: skipped ({type(exc).__name__}: {str(exc)[:100]})")
            print(f"[stop-scoring] feed {d.name}: skipped ({type(exc).__name__}: {str(exc)[:100]})", flush=True)
            return
        if requested is not None and day != requested:   # the date asked for (chosen or shared) did not fit this feed: say which date it got
            print(f"[stop-scoring] WARNING feed {d.name}: the date {day_label(requested, self.aoi)} does not fit it ({reason or 'no service or an unusual day for this feed'}); "
                  f"scored on its own typical day {day_label(day, self.aoi)}", flush=True)
        self._keep(out, d.name)

    def _keep(self, out: Optional[pd.DataFrame], source_feed: Optional[str] = None) -> None:
        """Collect a scored table."""
        if out is not None:
            if source_feed is not None:
                out["source_feed"] = source_feed
            self.frames.append(out)

    def together(self, dirs: Sequence[Path]) -> None:
        """One load of all feeds that serve the shared date, the rest alone."""
        shared = next((self.pinned(d) for d in dirs if self.pinned(d) is not None), None)
        if shared is None:
            shared = self.pick_date(self.load(dirs))
        in_window, expired, reasons = [], [], {}
        for d in dirs:
            try:
                ok, why = _service_check(d, shared, self.aoi, self.stop_group_distance, self.strict_date)
                (in_window if ok else expired).append(d)
                reasons[d.name] = why
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"feed {d.name}: could not check service on {shared}: {exc}")
                expired.append(d)
                reasons[d.name] = f"its service on that date could not be checked ({str(exc)[:60]})"
        print(f"[stop-scoring] shared analysis date {shared}: {len(in_window)} feeds with service, {len(expired)} scored on their own dates", flush=True)
        if in_window:
            self._combined(in_window, shared)
        for d in expired:
            self.alone(d, requested=shared, reason=reasons.get(d.name, ""))

    def _combined(self, dirs: Sequence[Path], day: date) -> None:
        """All ``dirs`` in one load; one by one if that fails."""
        try:
            self._keep(self.score(dirs, day))
        except Exception as exc:  # noqa: BLE001 -- one bad feed must not discard the others
            logger.warning(f"combined load failed ({exc}); scoring the feeds one by one")
            for d in dirs:
                try:
                    out = self.score([d], day)
                except Exception as exc2:  # noqa: BLE001
                    logger.warning(f"feed {d.name}: skipped ({exc2})")
                    continue
                self._keep(out, d.name)



def add_route_labels(stops: gpd.GeoDataFrame, gtfs_dirs: Sequence[Union[str, Path]]) -> gpd.GeoDataFrame:
    """Route names for the stop popups / route badges (`route_labels`, shared with the US study)."""
    from ..transit.route_labels import add_route_labels as _add

    return _add(stops, gtfs_dirs)


def build_stop_table_file(city_dir: Path, config: object, force: bool = False) -> gpd.GeoDataFrame:
    """`<city>/results/stops_by_id.parquet`: every real stop_id at its own location with ITS routes / mode + its station's scores.

    The map draws this table (the scored stations of `stops.parquet` are one row per parent station). Re-scores like the pipeline did
    (same Feed groups, dates from `results/analysis_dates.json`) without touching the stored scores or the street level of service.
    """
    import json
    from datetime import date

    out = Path(city_dir) / "results" / "stops_by_id.parquet"
    if out.is_file() and not force:
        return gpd.read_parquet(out)
    aoi = gpd.read_file(Path(city_dir) / "aoi.gpkg")
    dates_file = Path(city_dir) / "results" / "analysis_dates.json"
    date_range = None
    if dates_file.is_file():
        date_range = {k: (date.fromisoformat(v), date.fromisoformat(v)) for k, v in json.loads(dates_file.read_text()).items()}
    sink: list = []
    score_city_stops(sorted(str(p) for p in (Path(city_dir) / "gtfs").iterdir() if p.is_dir()), aoi, per_feed=config.stops_per_feed,
                     date_range=date_range, stop_table_sink=sink)
    table = pd.concat(sink, ignore_index=True) if sink else pd.DataFrame()
    if table.empty:
        return gpd.GeoDataFrame(table)
    gdf = gpd.GeoDataFrame(table, geometry=gpd.points_from_xy(table["stop_lon"], table["stop_lat"]), crs=4326)
    gdf.to_parquet(out)
    return gdf
