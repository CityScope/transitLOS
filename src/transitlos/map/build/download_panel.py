"""The download panel."""
from __future__ import annotations

from typing import List, Optional
from ..buildstamp import write_stamped

from .control_panel import (
    _dl_scope_html,
)
from .templates import _template




def build_download_panel_block(manifest_json: str, base_path: str = "results", place_options: Optional[List[dict]] = None) -> str:
    """Shared HTML+JS for the "Download data" panel.

    Used by both `_inject_maplibre_download_panel_into_saved_html` (one
    city's own map, `place_options=None`) and `combined_map.py` (which
    passes `place_options` -- one `{value, label, base_path}` per city --
    to add the place dropdown described in the task; `base_path` there is
    each city's own relative path from the combined map's HTML location,
    e.g. `"../beerseba/results"`, since the combined map has no downloads
    of its own to point at).

    `manifest_json` is a JSON object (baked in, same pattern as
    `_stats_json_data`) shaped:
        {"scopes": ["metro","core"], "h3_resolutions": [5,7,9,11],
         "census_levels": ["county","tract",...], "has_stops": true,
         "has_routes": true}
    For the combined map, `manifest_json` is instead a JSON *mapping* of
    place value -> that same per-place object (`window.__downloadManifests`),
    since different cities can have different resolutions/levels/census
    availability.

    Args:
        manifest_json: JSON of what can be downloaded (see above).
        base_path: Relative path of the results folder.
        place_options: Optional ``[{value, label, base_path}]`` for a page with several places.

    Returns:
        HTML and script of the panel.
    """
    place_select_html = ""
    if place_options:
        opts = "".join(
            f'<option value="{p["value"]}">{p["label"]}</option>' for p in place_options
        )
        place_select_html = f"""
  <label style="display:block;font-weight:600;margin-bottom:4px;">Place</label>
  <select id="dlPlaceSelect" style="width:100%;margin-bottom:10px;font:12px sans-serif;padding:3px;">{opts}</select>
"""
    base_paths_json = "null"
    if place_options:
        import json as _json
        base_paths_json = _json.dumps({p["value"]: p["base_path"] for p in place_options})
    return _template("build_download_panel_block.html", [place_select_html, _dl_scope_html(), manifest_json, base_paths_json, repr(base_path)])


def _inject_maplibre_download_panel_into_saved_html(path: str, downloads_manifest: dict) -> str:
    """Splice the "Download data" button + panel into a MapLibre `map.html`.

    User-requested feature: a real button/panel (matching the existing
    `#statsButton`/`#statsPanel` bottom-left stack style) offering
    checkboxes/pickers for H3 resolution, census level, stops, and route
    shapes, scoped by metro/city-core, driven entirely by
    `downloads_manifest` (computed at build time in `pipeline.py` from
    what this specific city's pipeline run actually wrote to
    `results/{metro,core}/downloads/...` -- see that call site). Clicking
    "Download" triggers real browser downloads via synthesized
    `<a download>` clicks, one per checked item, staggered to dodge the
    browser's multi-download popup-spam guard.

    No place dropdown here -- this is the single-city map; see
    `combined_map.py`'s own call into `build_download_panel_block` (shared
    helper, this function's `place_options=None` case) for the multi-city
    version.
    """
    import json as _json

    with open(path, "r", encoding="utf-8") as f:
        html = f.read()
    block = build_download_panel_block(_json.dumps(downloads_manifest), base_path="results")
    marker = "</body>"
    if marker not in html:
        raise ValueError(f"{path}: expected trailing '{marker}' from save_multi_maplibre, not found")
    html = html.replace(marker, block + marker, 1)
    write_stamped(path, html)
    return path
