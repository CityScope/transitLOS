"""Is the analysis day of a set of feeds a good one: how many trips run on it against the busiest and the median working day of the same window, whether it is a working day inside the calendar of the
feeds, whether they are out of date, and how many stops have service that day."""
from __future__ import annotations

from datetime import date, time, timedelta

import polars as pl

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Optional
    import geopandas as gpd


def audit(dirs: list[str], aoi: Optional[gpd.GeoDataFrame] = None) -> dict:
    """How representative the day the stop scoring picks for these feeds together is; ``verdict`` is ``OK`` or says what to look at.

    Args:
        dirs: Unzipped feeds.
        aoi: Area whose stops count.
    """
    from pyGTFSHandler.feed import Feed
    from . import stops as tstops

    feed = Feed(gtfs_dirs=dirs, aoi=aoi)
    picked = tstops.pick_analysis_date(feed)
    today = date.today()
    cal_lo, cal_hi = feed.calendar.min_date, feed.calendar.max_date
    horizon = tstops._REPRESENTATIVE_DATE_HORIZON_DAYS
    lo, hi = max(cal_lo, today - timedelta(days=horizon)), min(cal_hi, today + timedelta(days=horizon))
    in_horizon = lo <= hi
    if not in_horizon:
        lo, hi = cal_lo, cal_hi
    per_service = dict(feed.trips.lf.group_by("service_id").len().collect().iter_rows())
    days = feed.calendar.get_services_in_date_range(lo, hi, date_type=None)
    note = ""
    try:
        xy = feed.stops.lf.select(pl.col("stop_lon").mean(), pl.col("stop_lat").mean()).collect().row(0)
        days = feed.calendar.filter_by_date_type(days, "workday", xy[0], xy[1])
    except Exception as exc:
        note = f"holiday lookup failed ({exc}); weekends only"
        days = feed.calendar.filter_by_date_type(days, "weekday", None, None)
    counts = {str(r[0]): sum(per_service.get(sid, 0) for sid in r[1]) for r in days.select("date", "service_ids").iter_rows()}
    vals = sorted(counts.values())
    best = vals[-1] if vals else 0
    median = vals[len(vals) // 2] if vals else 0
    on_picked = counts.get(picked.isoformat(), 0)

    served = total = 0
    try:
        feed_stops = set(feed.stops.lf.select("stop_id").collect()["stop_id"].to_list())
        total = len(feed_stops)
        hw = feed.get_headway_at_stops(date=picked, start_time=time(6), end_time=time(22))
        hw = hw.collect() if hasattr(hw, "collect") else hw
        served = len(feed_stops & set(hw["stop_id"].to_list())) if "stop_id" in hw.columns else len(hw)
    except Exception as exc:
        note = (note + "; " if note else "") + f"stop coverage failed ({type(exc).__name__}: {str(exc)[:80]})"

    problems = []
    if picked.weekday() >= 5:
        problems.append("picked date is a weekend")
    if picked.isoformat() not in counts:
        problems.append("picked date is a holiday / not a working day in the window")
    if cal_hi < today:
        problems.append(f"STALE: service ended {cal_hi}")
    if not (cal_lo <= picked <= cal_hi):
        problems.append("picked date outside the calendar")
    if best and on_picked < 0.8 * best:
        problems.append(f"only {on_picked / best:.0%} of the busiest working day's trips")
    if total and served == 0:
        problems.append("no stop has service in 06:00-22:00 on the picked date")
    if not in_horizon:
        problems.append("calendar outside the +/-horizon around today (historical feed)")
    return {
        "n_feeds": len(dirs), "picked_date": picked.isoformat(), "weekday": picked.strftime("%a"),
        "trips_on_date": on_picked, "busiest_workday_trips": best, "median_workday_trips": median,
        "ratio_to_busiest": round(on_picked / best, 3) if best else None,
        "calendar_min": str(cal_lo), "calendar_max": str(cal_hi), "stops_with_service_06_22": served, "stops_in_feed": total,
        "verdict": "OK" if not problems else "; ".join(problems), "note": note,
    }
