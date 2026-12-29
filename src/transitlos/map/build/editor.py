"""The network editor panel."""
from __future__ import annotations

import json
import os
from typing import Optional
from ..buildstamp import write_stamped
from ..pop_chunks import GEOID_CHUNK_DIRNAME, POP_CHUNK_DEG, POP_CHUNK_DIRNAME
from pathlib import Path

from .access_js import (
    _maplibre_compute_access_js,
)
from .js_files import (
    _js_file,
)
from .zoom_levels import (
    CENSUS_LIVE_RECOLOR_LEVEL,
)
from .templates import _template

_ORIG_FILE = str(Path(__file__).resolve().parent.with_suffix(".py"))   # the path of the module this one was split from




# --- Scenario / route editor ("edit mode") ----------------------------------
#
# All 4 phases of this feature are now built. What lives here:
#   * a top-right "Edit" toggle button,
#   * entering/exiting edit mode (streets off + active shape opacity halved,
#     both restored on exit),
#   * scenario create/pick UI (with the reserved, never-editable "current"
#     scenario from `default_edit_params.json`),
#   * a route list with New/Edit/Delete for USER-CREATED routes only,
#   * a route metadata form (name / color / headway / mode),
#   * geometry editing on top of Leaflet-Geoman: draw, move node, add node,
#     delete node, extend-from-an-endpoint-only, add/delete station,
#   * an in-memory data model (`window.__editorState`) + JSON export/import,
#   * (Phase 3) per-segment grade separation + speed (with manual override)
#     and the live per-route cost, all driven from `default_edit_params.json`,
#   * (Phase 4) the purely client-side access-score recompute -- straight-line
#     buffers over the H3 res-11 population grid delivered as small on-demand
#     static chunk files (`transitlos.map.pop_chunks`) -- and the always-on
#     top-center summary bar (`#editSummaryBar`: scenario name / level of service
#     / cost / impact / impact-per-$M + the impact_score emoji).
#
# The Phase 4 recompute is deliberately a SIMPLIFICATION of the real pipeline,
# per explicit instruction: straight-line ("as the crow flies") distance from a
# res-11 cell centroid to the nearest new/edited stop, not a street-network
# walk. Everything else -- `stop_score`, `walk_decay`, the
# `accessibility_score = stop_score * D(t)` product, the walking speed and the
# 2 km outer cutoff -- mirrors `transitlos.scoring` exactly, by reusing the
# Discretization tab's own `__jsStopScore`/`__jsWalkDecay` mirrors rather than
# writing a second copy of those formulas.

EDIT_PARAMS_FILENAME = "default_edit_params.json"

# Pinned, NOT `@latest`: an unpinned CDN URL silently changes the drawing
# library under an already-published map. 2.20.0 is the current release
# (verified against the npm registry when this feature was built).
GEOMAN_VERSION = "2.20.0"
GEOMAN_JS = f"https://unpkg.com/@geoman-io/leaflet-geoman-free@{GEOMAN_VERSION}/dist/leaflet-geoman.min.js"
GEOMAN_CSS = f"https://unpkg.com/@geoman-io/leaflet-geoman-free@{GEOMAN_VERSION}/dist/leaflet-geoman.css"

# Fallback used only if `default_edit_params.json` can't be found -- keeps the
# editor functional (modes + reserved scenario name are all the Phase 2 UI
# actually reads) rather than throwing at map-build time.
_EDIT_PARAMS_FALLBACK = {
    "modes": {
        "rail": {"label": "Rail", "icon": "fa-train", "default_color": "#DA291C"},
        "tram": {"label": "Tram", "icon": "fa-train-tram", "default_color": "#00843D"},
        "brt": {"label": "BRT", "icon": "fa-bus-simple", "default_color": "#0072CE", "scores_as": "tram"},
        "bus": {"label": "Bus", "icon": "fa-bus-simple", "default_color": "#8b0000"},
    },
    "scenarios": {"reserved_current_name": "current"},
}


def load_edit_params(path: Optional[str] = None) -> dict:
    """Read `default_edit_params.json` (the editor's config) as a dict.

    Looked up relative to this file (``<repo>/transitLOS/default_edit_params.json``)
    unless an explicit path is given, so a study can pass its own copy in
    without touching code.

    Args:
        path: Optional path of the JSON file.

    Returns:
        The editor parameters (the built-in fallback if the file cannot be read).
    """
    if path is None:
        here = os.path.dirname(os.path.abspath(_ORIG_FILE))
        # Packaged copy first (ships in the wheel), then the repo-root copy (source checkouts).
        packaged = os.path.join(here, EDIT_PARAMS_FILENAME)
        # build.py -> map/ -> transitlos/ -> src/ -> transitLOS/
        repo_copy = os.path.normpath(os.path.join(here, "..", "..", "..", EDIT_PARAMS_FILENAME))
        path = repo_copy if os.path.isfile(repo_copy) else packaged
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return dict(_EDIT_PARAMS_FALLBACK)


def _editor_html(params: dict) -> str:
    """Static HTML/CSS for the edit button, the editor panel and the scenario modal."""
    modes = params.get("modes", {})
    mode_options = "".join(
        f'<option value="{k}">{v.get("label", k)}</option>' for k, v in modes.items()
    )
    return _template("editor_html_1.css.html") + mode_options + _template("editor_html_2.html")


def _editor_js(map_var: Optional[str], params: dict, pop_chunk_cfg: Optional[dict] = None) -> str:
    """All editor behavior.

    Placeholder-substituted (`__MAP_REF__`/`__PARAMS__`) rather than written
    as an f-string: this block is almost entirely JS object/function braces,
    and doubling every one of them would make it unreadable and
    trivially breakable.
    """
    map_ref = f'window["{map_var}"]' if map_var else "null"
    if pop_chunk_cfg is None:
        pop_chunk_cfg = {"dir": POP_CHUNK_DIRNAME, "deg": POP_CHUNK_DEG, "res": 11}
    geoid_chunk_cfg = {"dir": GEOID_CHUNK_DIRNAME, "deg": POP_CHUNK_DEG, "level": CENSUS_LIVE_RECOLOR_LEVEL}
    js = _js_file("editor_js.js")
    return (
        js.replace("__MAP_REF__", map_ref)
        .replace("__PARAMS__", json.dumps(params))
        .replace("__POPCHUNKS__", json.dumps(pop_chunk_cfg))
        .replace("__GEOIDCHUNKS__", json.dumps(geoid_chunk_cfg))
    )


def _editor_block(
    map_var: Optional[str],
    params: Optional[dict] = None,
    pop_chunk_cfg: Optional[dict] = None,
) -> str:
    """CDN tags + HTML + `load`-deferred JS for the scenario/route editor."""
    params = params if params is not None else load_edit_params()
    return (
        f'<link rel="stylesheet" href="{GEOMAN_CSS}">\n'
        f'<script src="{GEOMAN_JS}"></script>\n'
        + _editor_html(params)
        + "<script>\nwindow.addEventListener('load', function() {\n"
        + _editor_js(map_var, params, pop_chunk_cfg)
        + "\n});\n</script>\n"
    )


def _inject_maplibre_editor_into_saved_html(
    path: str,
    params: dict,
    pop_chunk_cfg: dict,
    stats_data_json: str,
    region: str = "global",
) -> str:
    """Splice `_maplibre_compute_access_js`'s output into a MapLibre `map.html` (item 2 of the session's port).

    `save_multi_maplibre` (geohierarchy) already wrote the route-draw tool
    and live-recolor plumbing this hooks into; this function runs AFTER that
    save, appending the computeAccess port's JS just before the page's
    single closing `</script>` tag so it shares that script's scope (`map`,
    `window.__linesState`, `window.__setAccessOverride`, etc. are all
    already defined there by the time this code runs, since script tags
    execute top-to-bottom).
    """
    with open(path, "r", encoding="utf-8") as f:
        html = f.read()
    js = _maplibre_compute_access_js(params, pop_chunk_cfg, stats_data_json, region)
    marker = "</script>\n</body>"
    if marker not in html:
        raise ValueError(f"{path}: expected trailing '{marker}' from save_multi_maplibre, not found")
    html = html.replace(marker, js + "\n" + marker, 1)
    write_stamped(path, html)
    return path
