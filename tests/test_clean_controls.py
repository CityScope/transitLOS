"""The page keeps the inputs of the control panel and nothing of the panel before it."""
from transitlos.map.clean_controls import clean

PAGE = """<html><head></head><body><div id="layer-switcher">
<div id="layer-switcher-head"><strong>Legend</strong><button id="layer-controls-toggle" type="button">x</button><button id="layer-switcher-toggle">y</button></div>
<div id="layer-switcher-body"><strong>Layers</strong><br><!-- note --><hr>
<label><input type="radio" name="__base_group" value="hexagons"> ⬡ hexagons</label><br>
<label><input type="checkbox" value="streets"> 🛣️ streets</label><br><script>var a = "<hr>";</script>
<label><input type="checkbox" id="basemapBwCheckbox"> Black &amp; white basemap <span>(raster)</span></label></div></div>
<div id="statsButton" title="Statistics">📊</div><hr><script src="js/panel.js"></script></body></html>"""


def test_clean():
    c = clean(PAGE)
    for gone in ("Legend", "Layers", "note", "layer-controls-toggle", "⬡", "🛣", "basemapBw", "📊"):
        assert gone not in c, gone
    assert 'value="hexagons"> hexagons</label>' in c and 'value="streets"> streets</label>' in c and "layer-switcher-toggle" in c
    assert 'var a = "<hr>"' in c and c.count("<hr>") == 2      # scripts and what is outside the panel stay
    assert c.count('id="uiGate"') == 1 and clean(c) == c


def test_other_pages_stay():
    p = PAGE.replace("js/panel.js", "js/x.js")
    assert clean(p) == p
