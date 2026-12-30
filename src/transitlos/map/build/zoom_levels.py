"""Zoom bands and the coarseness of the census levels."""
from __future__ import annotations

from typing import Optional, Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # names of the annotations only
    import pandas as pd

import re
from typing import Dict, Hashable, List
import numpy as np





# Item 6 (2026-08-16): which census level gets the post-Compute live-recolor
# treatment. Block group is the finest/most-common "census geometries" level
# and the one `transitlos.map.pop_chunks.build_geoid_chunks_from_h3_and_census`
# is meant to be run against; tract/county are a documented followup (they'd
# need their own GEOID<->h3-cell chunks, or a rollup of this level's mapping).
CENSUS_LIVE_RECOLOR_LEVEL = "blockgroup"


# 2026-09-29 bug fix (live report: "circles maps load very very badly or
# incompletely but hexagon view not" -- reproduced via screenshot
# comparison: the circles view showed a SOLID color blob covering the
# entire visible map, including areas hexagons correctly rendered as
# empty/no-data). Root cause: circle radius was a flat 2-18px range at
# EVERY h3 resolution, but resolution-11 cells are only ~25m across --
# at typical display zoom that's much narrower than an 18px marker, so
# adjacent circles massively overlap and "bleed" into neighboring cells
# that have no data of their own, visually blanketing the whole screen.
# Coarser resolutions (5/7) don't have this problem -- their cells are
# genuinely km-wide, comparable to or larger than an 18px marker on
# screen. A pure geometric scale-by-cell-size would shrink fine-resolution
# circles to sub-pixel (impractical -- they'd become invisible/
# unclickable), so this is a pragmatic tiered cap, not a precise formula:
# generous at coarse resolutions, tightened at fine ones specifically to
# stop the overlap-into-neighboring-cells effect, while keeping every tier
# comfortably clickable.
LEAN_TILE_MIN_RES = 10   # H3 resolutions from this one up carry a lean property set in their tiles (see `_popup_fields`)


#: Every layer of a shape (hexagons, circles, census) is visible only inside its own zoom band: no coarse "fallback" layer
#: stays drawn under the finer ones. Set to False to restore the old gap-filling backdrop.
STRICT_ZOOM_BANDS = True


def _level_zoom_bands(levels: List[Hashable], total_zoom_levels: int = 26) -> Dict[Hashable, tuple[int, int]]:
    """Split `[0, total_zoom_levels - 1]` across `levels`, using fixed real-world zoom anchors.

    Every `HierarchyMap`'s levels must jointly partition the *entire*
    `[0, 25]` zoom range with no gaps (`resolution.validate_resolutions`
    enforces this even for a single-level map) -- so each independently
    built `HierarchyMap` (shape hierarchies, the streets overlay, the
    development overlay) needs its own full-range partition, not a shared
    slice of it.

    2026-09-01 (user reference points, replacing the earlier
    proportional-weighting scheme; shifted one zoom level lower the same
    day per follow-up feedback). 2026-09-02 follow-up (explicit user
    request: "make the zoom levels less strict... require one zoom level
    less to change to the next... careful in places like Hamburg the
    maximum census resolution is municipality so it should be active much
    earlier"): shifted again, AND the coarse/middle boundary was pulled in
    further specifically so an absolutely-coarse tier (state/province/
    municipality-equivalent) doesn't need to wait for a deep zoom just
    because a given country happens to have several such levels between
    it and the true finest one. Block-sized geometries (the finest level --
    a census block, or H3's finest resolution) now activate at zoom 13 or
    deeper; the single coarsest level (nation/state) shares zoom 0-6; any
    levels strictly BETWEEN coarsest and finest (county/municipality/
    district and similar) now split the WIDER zoom 7-12 band (6 zoom
    levels, up from 5) -- e.g. Hamburg's own 5-level hierarchy (nation,
    state, municipality, district, grid) now shows municipality from
    around zoom 8 instead of zoom 10-11. Applies identically to census
    admin levels and H3 resolutions -- both call sites already share this
    one function.

    Concretely (`n = len(levels)`, coarsest-to-finest order):
      - `n == 1`: that single level covers the whole range.
      - `n == 2`: the coarser level covers 0-12 (there's no real
        "county/municipal" tier distinct from "coarsest" here, so it just
        persists right up to the finest level's zoom-13 floor); the finest
        covers 13 to the end.
      - `n >= 3`: the single coarsest level gets 0-6; every level strictly
        between coarsest and finest (the "county/municipal and anything
        finer-but-not-finest" tier) splits 7-12 evenly, in coarse-to-fine
        order; the finest level gets 13 to the end.

    Falls back to an even split (still gapless, every level >=1 zoom
    level) if `total_zoom_levels` is too small to fit these fixed anchors
    (`< 14`, i.e. no room left for the finest level's own zoom-13-to-end
    span) -- not a realistic case at the real default of 26, but keeps the
    function well-defined for a hypothetically smaller total.

    Args:
        levels: Ordered level keys, coarsest to finest (H3 resolutions
            ascending, or census level names coarse-to-fine) -- order
            determines which anchor each level gets, not just remainder
            assignment.
        total_zoom_levels: Number of zoom levels to partition, starting at
            0 (default 26, i.e. the full `[0, 25]`).

    Returns:
        Mapping of level -> `(min_zoom, max_zoom)`, jointly and exactly
        partitioning `[0, total_zoom_levels - 1]`.
    """
    n = len(levels)
    total = total_zoom_levels
    if n == 1:
        return {levels[0]: (0, total - 1)}

    # 2026-09-01/02: shifted twice lower than the original user reference
    # points (block >=15, municipal ~10) -- the strict anchors made finer
    # geometry (and, worse, absolutely-coarse admin tiers like
    # municipality) activate later than felt natural in practice.
    FINEST_MIN_ZOOM = 12   # was 13 (2026-11-07 user request: the high-resolution layers stay visible one zoom level further out)
    COARSEST_MAX_ZOOM = 5  # was 6

    if total < FINEST_MIN_ZOOM + 1:
        # Not enough room for the fixed anchors -- even split fallback,
        # same shape as the old degenerate-case handling.
        base = total // n
        spans = [base] * n
        for i in range(total - base * n):
            spans[-(i + 1)] += 1
        spans = [max(1, s) for s in spans]
        drift = total - sum(spans)
        i = n - 1
        while drift != 0:
            step = 1 if drift > 0 else -1
            if spans[i] + step >= 1:
                spans[i] += step
                drift -= step
            i = (i - 1) % n
        bands: Dict[Hashable, tuple[int, int]] = {}
        z = 0
        for level, span in zip(levels, spans):
            bands[level] = (z, z + span - 1)
            z += span
        return bands

    if n == 2:
        return {levels[0]: (0, FINEST_MIN_ZOOM - 1), levels[1]: (FINEST_MIN_ZOOM, total - 1)}

    # n >= 3: coarsest = [0, 6], finest = [13, total-1], every level in
    # between splits [7, 12] as evenly as possible (6 zoom levels), in
    # coarse-to-fine order -- an earlier middle level never starts later
    # than a finer one.
    bands = {levels[0]: (0, COARSEST_MAX_ZOOM), levels[-1]: (FINEST_MIN_ZOOM, total - 1)}
    middle_levels = levels[1:-1]
    n_middle = len(middle_levels)
    middle_total = FINEST_MIN_ZOOM - (COARSEST_MAX_ZOOM + 1)  # 6, for the real 13/7/6 anchors
    base = middle_total // n_middle
    spans = [base] * n_middle
    for i in range(middle_total - base * n_middle):
        spans[i] += 1  # earlier (coarser) middle levels absorb any remainder first
    spans = [max(1, s) for s in spans]
    drift = middle_total - sum(spans)
    i = n_middle - 1
    while drift != 0:
        step = 1 if drift > 0 else -1
        if spans[i] + step >= 1:
            spans[i] += step
            drift -= step
        i = (i - 1) % n_middle
    z = COARSEST_MAX_ZOOM + 1
    for level, span in zip(middle_levels, spans):
        bands[level] = (z, z + span - 1)
        z += span
    return bands


def _finite_domain(series: pd.Series) -> tuple[float, float]:
    """Compute a `(min, max)` domain from a pandas Series, ignoring NaN/inf."""
    values = series.to_numpy(dtype=float)
    values = values[np.isfinite(values)]
    if values.size == 0:
        return (0.0, 1.0)
    return (float(values.min()), float(values.max()))


# Geography coarseness for the "native level" of derived columns (lowest rank = coarsest = lowest resolution). The first pattern that
# matches a native-level name decides its rank; unknown names rank as the finest so they never hide a known coarser level.
_LEVEL_COARSENESS = (
    (r"nation|country|national", 0), (r"state|region|autonom|canton|prefecture", 1), (r"metro|cbsa|urban area|conurb", 2),
    (r"province|county|department|kreis|governorate", 3), (r"municipal|place|city|comuna|locality|parish|town|borough|stadtteil|ortsteil|delegaci|village|gemeinde|kommun|zip", 4),
    (r"district|distrito|neighbo|ward|zone|zona|sub-area", 5), (r"tract|section|secci|statistical area|ageb|block group|bezirk|census area|precinct|poll|wahlbezirk|quarter", 6),
    (r"block|manzana|grid|cell|h3|hex|raster|building|polygon", 7),
)


def _level_coarseness(level: str) -> int:
    text = str(level or "").lower()
    for pattern, rank in _LEVEL_COARSENESS:
        if re.search(pattern, text):
            return rank
    return len(_LEVEL_COARSENESS)


def _derived_native_levels(num_den: Optional[Sequence[str]], base_row: Optional[dict], level: Optional[str], rows_by_col: Dict[str, dict]) -> List[str]:
    """Native level of a derived column: the coarsest (lowest-resolution) native level among the census columns it is computed from."""
    parents = [rows_by_col.get(c) for c in (num_den or ())] or [base_row]
    levels = [lv for r in parents if r for lv in (r.get("native_levels") or ([r.get("level")] if r.get("level") else []))]
    if not levels:
        levels = list(base_row["native_levels"]) if base_row else ([level] if level else [])
    levels = [str(x) for x in levels if x]
    return [min(levels, key=_level_coarseness)] if levels else []
