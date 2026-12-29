"""Takes what is left of the first control panel out of a page that has the current one (``web/frontend/panel.js``, ``statsui.js``).

The current panel takes the inputs of the page (same elements, same listeners) and gives them their place, so the page only has to carry the inputs: no headings, rules, line breaks, symbols or buttons of the
panel before it. Until the current one stands, the controls are not drawn (:data:`GATE`): a visitor never sees the bare inputs. Idempotent; ``buildstamp.write_stamped`` runs it on every page it writes.
"""
from __future__ import annotations

import re

ICON = ('<svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">'
        '<path d="M3 17h14M5.5 17v-6M10 17V4M14.5 17V8"/></svg>')
WAITS = "#layer-switcher,#statsButton,#top-center-bar,#topBarAddressForm,#routeEditToggleBtn,#downloadButton,.maplibregl-ctrl-top-left"
#: hidden until ``panelready`` (panel.js) and the top bar has its value; after 6 s in any case
GATE = ('<style id="uiGate">@keyframes uiShow{to{visibility:visible}}html:not(.ui-ready) :is(' + WAITS + '){visibility:hidden;animation:uiShow 0s 6s forwards}</style>'
        '<script id="uiGateJs">(function(){var ok=false;addEventListener("panelready",function(){ok=true;});var t0=Date.now(),t=setInterval(function(){var r=document.getElementById("topBarResults");'
        'if((ok&&(!r||r.textContent.trim()))||Date.now()-t0>6000){clearInterval(t);document.documentElement.classList.add("ui-ready");}},40);})();</script>')
SYMBOLS = "⬡●▦□\U0001f6e3\U0001f3d7\ufe0f"


def _panel(h: str) -> str:
    """The markup of ``#layer-switcher``, without its scripts."""
    h = re.sub(r"<!--.*?-->\s*", "", h, flags=re.S)
    h = h.replace("<strong>Legend</strong>", "<strong>Map</strong>")
    h = re.sub(r"<strong>(?:Layers|Stops &amp; routes)</strong>(?:<br>)?\s*", "", h)
    h = re.sub(r'<button id="layer-controls-toggle".*?</button>\s*', "", h, flags=re.S)
    h = re.sub(r'<label[^>]*>\s*<input type="checkbox" id="basemapBwCheckbox">.*?</label>\s*', "", h, flags=re.S)      # of raster backgrounds, which no map has
    h = re.sub(r"<hr>\s*", "", h)
    h = re.sub(r"(</label>)\s*<br>", r"\1", h)
    h = re.sub(rf"(<input [^>]*>)\s*[{SYMBOLS}]+\s*", r"\1 ", h)
    return h


def clean(html: str) -> str:
    """The page without the old controls; unchanged when it has no current panel."""
    if "js/panel.js" not in html or '<div id="layer-switcher">' not in html:
        return html
    a = html.index('<div id="layer-switcher">')
    b = a
    depth = 0
    for m in re.finditer(r"<script\b.*?</script>|<!--.*?-->|<div\b|</div>", html[a:], flags=re.S):
        depth += {"<div": 1, "</div>": -1}.get(m[0], 0)
        if depth == 0 and m[0] == "</div>":
            b = a + m.end()
            break
    parts = re.split(r"(<script\b.*?</script>)", html[a:b], flags=re.S)
    html = html[:a] + "".join(p if p.startswith("<script") else _panel(p) for p in parts) + html[b:]
    i = html.find('<div id="statsButton"')
    if i >= 0:      # its drawing of old
        i, j = html.index(">", i) + 1, html.index("</div>", i)
        html = html[:i] + ICON + html[j:]
    html = re.sub(r'<style id="uiGate">.*?</style><script id="uiGateJs">.*?</script>', "", html, flags=re.S)
    html = re.sub(r"\s*document\.getElementById\('basemapBwCheckbox'\)\.addEventListener\('change', function\(e\) \{\s*__bmApplyOpacityBw\(\);\s*\}\);", "", html)
    html = html.replace("ensureArrows(); moveDark();", "moveDark();")      # would bring the button of the old panel back
    return html.replace("</head>", GATE + "</head>", 1)
