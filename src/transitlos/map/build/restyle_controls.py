"""Bring an already built map page to the current layer-panel controls: the dropdown that opens one list only, the checkbox of "Opacity by", the contrast slider up to 200 %
and the legend titles without nested parentheses. The code lives in the packages (``geohierarchy`` custom select and style controls, ``control_panel.py``); the pages built earlier
get it by text replacement, so they need no new full build. A page that has the new code is left as it is."""
from __future__ import annotations

import re as _re
from pathlib import Path

from fancymaps import templates as _templates

_JSDIR = Path(_templates.__file__).resolve().parent

_CIRCLE_OLD = '        var lo = L.minzoom || 0, hi = Math.min(L.maxzoom == null ? 24 : L.maxzoom, lo + 4), d = __domainsForLayer(id), f = window.__circleField;\n        var a = __radiusRangeAt(id, lo), b = __radiusRangeAt(id, hi), k = window.__circleScale || 1;   // k: the "Circle size" slider\n        var sc = function(e) { return k === 1 ? e : [\'*\', k, e]; };   // inside each stop: a zoom curve must stay the top-level expression\n        map.setPaintProperty(id, \'circle-radius\', a[0] === b[0] && a[1] === b[1] ? sc(__circleRadiusExpr(f, d, a[1], a[0]))\n          : [\'interpolate\', [\'exponential\', 2], [\'zoom\'], lo, sc(__circleRadiusExpr(f, d, a[1], a[0])), hi, sc(__circleRadiusExpr(f, d, b[1], b[0]))]);\n'
_CIRCLE_NEW = '        var lo = L.minzoom || 0, hi = Math.min(L.maxzoom == null ? lo + 4 : L.maxzoom, lo + 12), d = __domainsForLayer(id), f = window.__circleField, k = window.__circleScale || 1;   // k: the "Circle size" slider\n        var sc = function(e) { return k === 1 ? e : [\'*\', k, e]; };   // inside each stop: a zoom curve must stay the top-level expression\n        var zs = []; for (var zz = lo; zz < hi; zz++) zs.push(zz); zs.push(hi);   // a stop at every zoom level: the radius range follows the cell spacing on screen all the way to the layer\'s last zoom (the legend draws the same range)\n        var expr = [\'interpolate\', [\'exponential\', 2], [\'zoom\']];\n        zs.forEach(function(z) { var r = __radiusRangeAt(id, z); expr.push(z, sc(__circleRadiusExpr(f, d, r[1], r[0]))); });\n        map.setPaintProperty(id, \'circle-radius\', zs.length < 2 ? sc(__circleRadiusExpr(f, d, __radiusRangeAt(id, lo)[1], __radiusRangeAt(id, lo)[0])) : expr);\n'

_LEVEL = (   # the selector of core / metro / municipality / region of the map is called Level, as in the US map; in the statistics tabs it chooses the area (see restyle_controls)
    ('<span style="font-weight:600;">Area</span>', '<span style="font-weight:600;">Level</span>'),
    ('font-weight:700;margin-bottom:4px;">Area</div>', 'font-weight:700;margin-bottom:4px;">Level</div>'),
    ("Area' + toggle", "Level' + toggle"),
    ('title="Analysis area: also sets the Area of the stats panel and the score at the top"', 'title="Level: also sets the level of the stats panel and the score at the top"'),
    ("ar.title='UN or official analysis area: sets the stats-panel Area, the top score and the mask'", "ar.title='UN or official level: sets the stats-panel Level, the top score and the mask'"),
)

_TOPBAR = (   # the top bar's score follows every change of the scoring, not only a change of the length of its text
    ("JSON.stringify(window.__scoreApi && window.__scoreApi.params ? window.__scoreApi.params() : '').length;", "JSON.stringify(window.__scoreApi && window.__scoreApi.params ? window.__scoreApi.params() : '');"),
)

_CONTRAST_RE = (   # the contrast code of pages built at different times (the exponent of the curve was `1 / (1 + c)`, `1 + 2 * c`, ...)
    (r"var c = Math\.max\(0, Math\.min\(1, window\.__opacityContrast\)\);\n(\s*)var minOp = 1 - 0\.95 \* c, maxOp = 1;\n\s*var gamma = [^;]*;",
     lambda m: "var c = Math.max(0, Math.min(2, window.__opacityContrast));   // 0..1 widens the opacity range, 1..2 additionally pushes the middle values toward transparent\n" + m.group(1) + "var minOp = 1 - 0.98 * Math.min(c, 1), maxOp = 1;\n" + m.group(1) + "var pw = 1 + 3 * Math.max(0, c - 1);"),
    (r"var c = Math\.max\(0, Math\.min\(1, window\.__opacityContrast\)\), minOp = 1 - 0\.95 \* c, gamma = [^;]*;\n(\s*)var norm = Math\.max\(0, Math\.min\(1, \(value - d\[0\]\) / Math\.max\(d\[1\] - d\[0\], 1e-9\)\)\);",
     lambda m: "var c = Math.max(0, Math.min(2, window.__opacityContrast)), minOp = 1 - 0.98 * Math.min(c, 1);\n" + m.group(1) + "var norm = Math.pow(Math.max(0, Math.min(1, (value - d[0]) / Math.max(d[1] - d[0], 1e-9))), 1 + 3 * Math.max(0, c - 1));"),
)

_LATE_LOADS = (("  prefetch(); rkPre.catch(function() {}); loadCols();", "  loadCols();"),   # the ranking table loads when its tab opens
               ("['coalesce', ['get', field], d[0]]", "['coalesce', ['get', field], ['feature-state', 'opv'], d[0]]"))   # "Opacity by" of a column the tile lacks (opfill.js)

_CONTRAST = (
    ('id="opacityContrastSlider" min="0" max="100"', 'id="opacityContrastSlider" min="0" max="200"'),
    ('Circle size (<span id="circleLegendField"></span>)', 'Circle size: <span id="circleLegendField"></span>'),
    ('Opacity (<span id="opacityLegendField"></span>)', 'Opacity: <span id="opacityLegendField"></span>'),
)


def restyle_controls(page: str) -> str:
    """The page with the current controls (custom select, contrast, legend titles).

    Args:
        page: The html of a map page.

    Returns:
        The page with the new code in the place of the old.
    """
    page = page.replace(_CIRCLE_OLD, _CIRCLE_NEW)   # circles keep growing with the zoom up to the layer's last zoom (the radius was frozen 4 zoom levels after its first)
    page = _re.sub(r"\['max', 0, \['min', 1, \['/', \['-', \['to-number', \['coalesce', \['get', field\], (?:\['feature-state', 'opv'\], )?d\[0\]\]\], d\[0\]\], span\]\]\]", lambda m: "['^', " + m.group(0) + ", pw]", page) if ", pw]" not in page else page   # the contrast above 100 % bends the middle values down
    for pat, rep in _CONTRAST_RE:
        page = _re.sub(pat, rep, page)
    page = _re.sub(r'(AreaWrap" style="flex:1;">\s*)<label>Level</label>', r"\1<label>Area</label>", page)      # the statistics tabs choose an area; pages built before said Level
    page = _re.sub(r'<label>Level</label>(\s*<select id="\w*CompareAreaSelect")', r"<label>Area</label>\1", page)
    for old, new in _LEVEL + _TOPBAR + _CONTRAST + _LATE_LOADS:
        page = page.replace(old, new)
    a = page.find(".__csel-wrap { position: relative")
    if a >= 0 and "__csel-has-none" not in page:
        start = page.rfind("<style>", 0, a)
        end_marker = "})();\n</script>"
        end = page.find(end_marker, a)
        if start >= 0 and end >= 0:
            page = page[:start] + (_JSDIR / "custom_select_js.js").read_text().rstrip("\n") + page[end + len(end_marker):]
    return page
