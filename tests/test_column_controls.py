"""The pure parts of "Color by" and the overlay control, and what the build writes for them."""
import json
import shutil
import subprocess
from pathlib import Path

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import pytest

import fancymaps
import transitlos
from fancymaps.sampling import celltable
from shapely.geometry import box
from transitlos.country.landuse import add_to_table, by_group
from transitlos.country.outlines import area_stats
from transitlos.map.popup_cells import write_coarse_cells
from transitlos.web import column_cfg

FRONT = Path(transitlos.__file__).parent / "web" / "frontend"


def _node():
    n = shutil.which("node")
    if n:
        return n
    try:
        import nodejs_wheel
    except ImportError:
        pytest.skip("no node")
    return str(Path(nodejs_wheel.__file__).parent / "bin" / "node")


def test_hidden_columns():
    names = ["population", "population_universe", "u_county", "_h3_9_h3_cell", "h3_cell", "GEOID", "area_m2", "level_of_service", "poverty_share"]
    assert column_cfg.visible_columns(names, ["population"]) == ["population", "poverty_share"]


def test_dress_is_repeatable():
    once = column_cfg.dress("<body><p></p></body>", {"cols": ["a"]})
    assert column_cfg.dress(once, {"cols": ["a"]}) == once and once.count("overlay.js") == 1
    assert column_cfg.dress(once, {"cols": ["b"]}).count("window.COLUMN_CFG") == 1
    own = "<body><script>m.setLayoutProperty(id, 'visibility', g === curGroup ? 'visible' : 'none')</script></body>"
    assert column_cfg.dress(column_cfg.dress(own, {}), {}).count("window.__aoOff") == 1


def test_area_stats_by_kind():
    t = pd.DataFrame({"area": ["a", "a", "b"], "population": [10.0, 30.0, 5.0], "level_of_service": [20.0, 60.0, 1.0], "name": ["x", "y", "z"]})
    s = area_stats(t, "area")
    assert s["a"] == {"level_of_service": 50.0, "population": 40.0} and s["b"]["population"] == 5.0


def test_coarse_cells(tmp_path):
    kids = sorted(h3.cell_to_children(h3.latlng_to_cell(42.5, 1.5, 8), 9))[:2]
    write_coarse_cells(pd.DataFrame({"h3": kids, "population": [10.0, 30.0]}), str(tmp_path), (8,))
    ix = json.loads((tmp_path / "r8" / "index.json").read_text())
    assert ix["res"] == 8 and ix["cols"] == ["population"] and sum(ix["chunks"].values()) == 1
    assert celltable.JS.is_file() and column_cfg.config(tmp_path, cells=".")["coarse"] == [8]


def test_browser_functions(tmp_path):
    colorby = Path(fancymaps.__file__).parent / "frontend" / "colorby.js"
    (tmp_path / "t.js").write_text(f"""
const fs = require('fs'); globalThis.window = globalThis;
for (const f of {json.dumps([str(colorby), str(FRONT / "colorcols.js"), str(FRONT / "overlay.js")])}) (0, eval)(fs.readFileSync(f, 'utf8'));
const C = ColorCols, O = Overlay, share = C.scale('share', Array.from({{length: 101}}, (_, i) => i / 333)), count = C.scale('count', [0, 1, 5, 120, 4321, 98765]);
const square = O.rings({{type: 'LineString', coordinates: [[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]}});
console.log(JSON.stringify({{share, count, cats: C.scale('categorical', [2, 1, 2]), none: C.scale('count', []), low: C.colour(count, -1), high: C.colour(count, 1e9), text: C.text(share, share.edges[1]),
  short: [C.short(1234567), C.short(0.12345), C.short(null)], ordered: C.ordered(['a', 'b', 'c'], (c) => [...c].reverse(), (c) => c === 'a'), is: [C.is('poverty_share'), C.is('diff_los')],
  choices: O.choices({{core: {{label: 'core'}}, metro: {{label: 'metro'}}}}, [{{id: 'e', label: 'extra'}}], ['section'], {{x: {{level: 'census section', name: 'X'}}, y: {{level: '100m grid'}}}}, ['x', 'y'], (l) => l),
  inside: [O.inside(square, 1, 1), O.inside(square, 3, 1)], agg: O.aggregate({{population: [1, 3], n: [2, 4], r: [10, null]}}, ['n', 'r'], {{n: 'count'}})}}));
""")
    r = json.loads(subprocess.run([_node(), str(tmp_path / "t.js")], capture_output=True, text=True, check=True).stdout)
    assert r["share"]["percent"] and len(r["share"]["colours"]) == len(r["share"]["edges"]) - 1
    assert all(float(f"{e:.3g}") == e for e in r["share"]["edges"] + r["count"]["edges"]) and np.all(np.diff(r["count"]["edges"]) > 0)
    assert list(r["cats"]["categories"]) == ["1", "2"] and r["none"] is None
    assert r["low"] == r["count"]["colours"][0] and r["high"] == r["count"]["colours"][-1] and r["text"].endswith("%")
    assert r["short"] == ["1.23M", "0.123", "–"] and r["ordered"] == ["a", "c", "b"] and r["is"] == [True, False]
    assert [c[0] for c in r["choices"]] == ["o:metro", "o:core", "x:e", "l:section", "c:x|section", "c:y|section"]
    assert r["inside"] == [True, False] and r["agg"] == {"n": 6, "r": 10}


def test_land_use_category_and_classes(tmp_path):
    kids = sorted(h3.cell_to_children(h3.latlng_to_cell(42.5, 1.5, 8), 9))[:2]
    write_coarse_cells(pd.DataFrame({"h3": kids, "forest_share": [0.6, 0.6], "residential_share": [1.0, 0.0]}), str(tmp_path), (8,))
    ix = json.loads((tmp_path / "r8" / "index.json").read_text())
    assert ix["names"]["landuse"] == ["forest"]
    conf = column_cfg.config(tmp_path, cells="r8")
    assert conf["kinds"]["landuse"] == "categorical" and conf["kinds"]["forest_share"] == "share" and conf["classes"]["landuse"][0][0] == "water"


def test_land_use_of_groups_by_area():
    g = gpd.GeoDataFrame({"a": ["x", "x"], "forest_share": [1.0, 0.0], "park_share": [0.0, 1.0], "landuse": ["forest", "park"]},
                         geometry=[box(0, 0, 0.3, 0.1), box(0.3, 0, 0.4, 0.1)], crs=4326)
    out = by_group(g, "a").loc["x"]
    assert abs(out["forest_share"] - 0.75) < 0.01 and out["landuse"] == "forest"


def test_land_use_written_into_tables(tmp_path):
    cell = h3.latlng_to_cell(42.5, 1.5, 9)
    areas = gpd.GeoDataFrame({"kind": ["forest"]}, geometry=[box(1.4, 42.4, 1.6, 42.6)], crs=4326)
    plain, geo = tmp_path / "h3_res9.parquet", tmp_path / "census_a.parquet"
    pd.DataFrame({"h3_cell": [cell]}).to_parquet(plain)
    gpd.GeoDataFrame({"GEOID": ["a"]}, geometry=[box(1.49, 42.49, 1.51, 42.51)], crs=4326).to_parquet(geo)
    for f in (plain, geo, plain):
        add_to_table(f, areas)
    assert pd.read_parquet(plain)["landuse"].tolist() == ["forest"] and gpd.read_parquet(geo)["forest_share"].iloc[0] > 0.99
