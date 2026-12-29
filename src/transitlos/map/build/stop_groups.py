"""Bring an already built map page to the current look of the stop groups (the symbol of the best mode with the number of stops at its centre and the best score below it).

The code of the groups lives in ``map/js/maplibre_stops_routes_part*.js``; ``restyle_stop_groups`` takes the new group code from there and puts it in the place of the old
code of a page built earlier, so the pages need no new full build. A page that has the new groups is left as it is.
"""
from __future__ import annotations

import re
from pathlib import Path

_JS = Path(__file__).resolve().parent.parent / "js"
_START = "    map.addSource('__stops_overlay', {"
_END = "    // Stop icons -- NO circle background/symbol at all"


def _span(text: str, a: str, b: str) -> str:
    i = text.index(a)
    return text[i : text.index(b, i)]


def restyle_stop_groups(page: str) -> str:
    """The page with the new stop groups.

    Args:
        page: The html of a map page.

    Returns:
        The page, changed when it still has the old circles with a number.
    """
    if "__stops_cluster_score" in page or _START not in page:
        return page
    src = (_JS / "maplibre_stops_routes_part2.js").read_text()
    new_overlay = _span(src, _START, _END)
    page = page.replace(_span(page, _START, _END), new_overlay, 1)
    for pat in (r"var __stopClusterBands = \[.*?\];", r"var __stopOverlayLayerIds = \[[^\]]*\];"):
        page = re.sub(pat, lambda m: re.search(pat, src, re.S).group(0), page, count=1, flags=re.S)
    return page.replace("'__stops_cluster', '__stops_cluster_count']", "'__stops_cluster', '__stops_cluster_count', '__stops_cluster_score']")
