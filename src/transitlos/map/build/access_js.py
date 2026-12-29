"""The in-browser access computation."""
from __future__ import annotations

import json
from ..pop_chunks import GEOID_CHUNK_DIRNAME, POP_CHUNK_DEG

from .js_files import (
    _js_template,
)
from .js_helpers import (
    _discretization_params_js,
)
from .zoom_levels import (
    CENSUS_LIVE_RECOLOR_LEVEL,
)




def _maplibre_compute_access_js(
    params: dict,
    pop_chunk_cfg: dict,
    stats_data_json: str,
    region: str,
) -> str:
    """MapLibre port of `computeAccess()` (Phase 4 of `_editor_js`) -- item 2 of the session's priority list.

    A deliberately SCOPED port, not a 1:1 port of the Folium version:

    - Single current route only (no named-scenario system, no per-segment
      grade separation) -- `window.__routeState()` (the existing MapLibre
      draw tool) supplies the geometry; every drawn point is treated as a
      station (Folium lets the user pick which points are stations one at a
      time -- here they all are, a simplification given the port's time
      budget); mode/headway/grade-separation are one control each for the
      WHOLE route rather than per-segment.
    - Live recolor targets the `hexagons:h3_{POP_CHUNK_RES}` level only
      (verified to exist for boston_city, matching the population chunks'
      own resolution exactly -- so no h3-parent rollup is needed, unlike
      Folium's per-feature `_h3_override_lookup_js`). Coarser hex
      resolutions and the census/circle levels are NOT live-recolored by
      this port.
    - Cost/fleet-size estimate (`routeCost` in the Folium version) is not
      ported -- only the accessibility recompute itself.

    Everything it DOES compute reuses the exact same formulas as the Folium
    version (`__jsStopScore`, `__jsWalkDecay`, walk-buffer/distance math),
    copied verbatim from `_stats_panel_js`/`_editor_js` in this file, so the
    numbers this produces are not a second, drifting implementation.
    """
    consts_js = _discretization_params_js(region)
    return _js_template("maplibre_compute_access_js.js", [json.dumps(params), json.dumps(pop_chunk_cfg), json.dumps({'dir': GEOID_CHUNK_DIRNAME, 'deg': pop_chunk_cfg.get('deg', POP_CHUNK_DEG), 'level': CENSUS_LIVE_RECOLOR_LEVEL}), consts_js, json.dumps(CENSUS_LIVE_RECOLOR_LEVEL), json.dumps(CENSUS_LIVE_RECOLOR_LEVEL), json.dumps(CENSUS_LIVE_RECOLOR_LEVEL)])
