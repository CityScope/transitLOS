"""Page data files of a map.

`externalise` moves the stop and route data of a baked map page into files next to it (`<city>/data/routes.json`, `stops.json`), fetched when the page opens.

The baked page holds both as JavaScript literals (about 8 MB in Boston) that the browser must download and parse before anything else runs. The code that
uses them (route and stop overlays) runs inside one function; it now waits for the two files and then runs unchanged.
"""
from __future__ import annotations

from typing import Union, Iterable

import json
from pathlib import Path

_DEC = json.JSONDecoder()
_FETCH_OLD = ('window.__transit = {routes: d[0], stops: d[1]}; });</script>\n')
_UNPACK = ('<script>function __unpackStops(s) { if (!s || !s.packed) return s; var n = s.n, ks = s.keys, recs = new Array(n), i, j, c, o; '
           'var cols = ks.map(function(k) { var c = s.cols[k]; if (c.as) c = s.cols[c.as]; if (c.t && !c.d) c.d = c.w.map(function(w) { return w === null ? null : w.map(function(j) { return c.t[j]; }).join(c.s); }); return c; }); '
           'for (i = 0; i < n; i++) { o = {}; for (j = 0; j < ks.length; j++) { c = cols[j]; o[ks[j]] = c.d ? c.d[c.i[i]] : c[i]; } recs[i] = o; } '
           'var out = {}; for (var k in s) if (k !== "packed" && k !== "n" && k !== "keys" && k !== "cols") out[k] = s[k]; out.records = recs; return out; }\n')
#: the loader of a page: the stops and the routes' styles open the page; the route lines (``data/routes_lines.json``) are fetched when the map is near the zoom where a line is drawn
LOADER = (_UNPACK +
          'window.__transitReady = Promise.all([fetch("data/routes.json").then(function(r) { return r.json(); }), '
          'fetch("data/stops.json").then(function(r) { return r.json(); })]).then(function(d) { window.__transit = {routes: d[0], stops: __unpackStops(d[1])}; });\n'
          'window.__routeLines = function() { if (window.__routeLinesP) return window.__routeLinesP; return window.__routeLinesP = window.__transitReady.then(function() { var fc = window.__transit.routes; if (fc.features.length) return; '
          'return fetch("data/routes_lines.json").then(function(r) { return r.json(); }).then(function(f) { for (var i = 0; i < f.length; i++) fc.features.push(f[i]); var m = window.__mainMap || window.__map, s = m && m.getSource && m.getSource("__routes_overlay"); if (s) s.setData(fc); }); }); };\n'
          '(function() { var n = 0, t = setInterval(function() { var m = window.__mainMap || window.__map; if (++n > 40000) { clearInterval(t); return; } if (!m || !m.getZoom || !window.__transit) return; '
          'var z = (window.__transit.routes.min_zoom && Object.keys(window.__transit.routes.min_zoom).length) ? Math.min.apply(null, Object.keys(window.__transit.routes.min_zoom).map(function(k) { return window.__transit.routes.min_zoom[k]; })) : 0; '
          'if (m.getZoom() >= z - 1) { clearInterval(t); window.__routeLines(); } }, 400); })();</script>\n')
_LOADER_V2 = ('<script>function __unpackStops(s) { if (!s || !s.packed) return s; var n = s.n, ks = s.keys, cols = ks.map(function(k) { return s.cols[k]; }), recs = new Array(n), i, j, c, o; '
          'for (i = 0; i < n; i++) { o = {}; for (j = 0; j < ks.length; j++) { c = cols[j]; o[ks[j]] = c.d ? c.d[c.i[i]] : c[i]; } recs[i] = o; } '
          'var out = {}; for (var k in s) if (k !== "packed" && k !== "n" && k !== "keys" && k !== "cols") out[k] = s[k]; out.records = recs; return out; }\n'
          'window.__transitReady = Promise.all([fetch("data/routes.json").then(function(r) { return r.json(); }), '
          'fetch("data/stops.json").then(function(r) { return r.json(); })]).then(function(d) { window.__transit = {routes: d[0], stops: __unpackStops(d[1])}; });</script>\n')
_LOADER_V1 = ('<script>window.__transitReady = Promise.all([fetch("data/routes.json").then(function(r) { return r.json(); }), '
              'fetch("data/stops.json").then(function(r) { return r.json(); })]).then(function(d) { window.__transit = {routes: d[0], stops: d[1]}; });</script>\n')


def pack_stops(obj: dict) -> dict:
    """The stops data (``{"records": [{...}, ...], ...}``) as columns: one array per field, text fields that repeat as a dictionary plus indices (``{"d": [...], "i": [...]}``).
    A field equal to another is a reference to it (``{"as": name}``) and a dictionary of lists of words (the routes of a stop) keeps every word once (``{"t": words, "s": separator, "w": [[word, ...], ...]}``).
    The page unpacks it (``__unpackStops``) into the same records, so the code that uses them does not change."""
    recs = obj.get("records") or []
    if obj.get("packed") or not recs:
        return obj
    keys = list(dict.fromkeys(k for r in recs for k in r))
    cols, seen = {}, {}
    for k in keys:
        vals = [r.get(k) for r in recs]
        if k in ("lon", "lat"):
            vals = [round(v, 5) if isinstance(v, float) else v for v in vals]     # a metre
        same = seen.setdefault(json.dumps(vals), k)
        if same != k:
            cols[k] = {"as": same}
            continue
        strs = [v for v in vals if isinstance(v, str)]
        if strs and len(set(strs)) < 0.6 * len(strs):
            d = list(dict.fromkeys(v for v in vals))
            ix = {v: i for i, v in enumerate(d)}
            cols[k] = {**_words(d), "i": [ix[v] for v in vals]}
        else:
            cols[k] = vals
    out = {k: v for k, v in obj.items() if k != "records"}
    out.update({"packed": 1, "n": len(recs), "keys": keys, "cols": cols})
    return out


def _words(d: list) -> dict:
    """The dictionary of a text column: as it is or, when its entries are lists that share their words, by words (the smaller one)."""
    best = {"d": d}
    for sep in (";", ","):
        rows = [None if v is None else v.split(sep) for v in d]
        t = list(dict.fromkeys(w for r in rows if r for w in r))
        ix = {w: i for i, w in enumerate(t)}
        new = {"t": t, "s": sep, "w": [None if r is None else [ix[w] for w in r] for r in rows]}
        if len(json.dumps(new)) < 0.7 * len(json.dumps(best)):
            best = new
    return best


def repack_stops(f: Path) -> None:
    """Packs ``stops.json`` again with the current format (a file packed before)."""
    obj = json.loads(Path(f).read_text(encoding="utf-8"))
    if obj.get("packed"):
        cols = {k: ([c["d"][i] for i in c["i"]] if isinstance(c, dict) and "d" in c else c) for k, c in obj["cols"].items()}
        if any(isinstance(c, dict) for c in cols.values()):
            return     # already in the current format
        recs = [dict(zip(obj["keys"], v)) for v in zip(*(cols[k] for k in obj["keys"]))]
        obj = {**{k: v for k, v in obj.items() if k not in ("packed", "n", "keys", "cols")}, "records": recs}
    Path(f).write_text(json.dumps(pack_stops(obj), separators=(",", ":")), encoding="utf-8")


def split_units(web: Path) -> None:
    """Moves the ids of the census units (megabytes in a big city, needed by the editor only) from ``meta.json``, which opens the page, to ``units.json``."""
    f = Path(web) / "meta.json"
    m = json.loads(f.read_text(encoding="utf-8"))
    if "bg_ids" in m:
        (Path(web) / "units.json").write_text(json.dumps({k: m.pop(k) for k in ("bg_ids", "tract_ids") if k in m}, separators=(",", ":")), encoding="utf-8")
        m["has_units"] = True
        f.write_text(json.dumps(m, separators=(",", ":")), encoding="utf-8")


def read_meta(web: Path) -> dict:
    """``meta.json`` of an area's pack with the unit ids of ``units.json`` when they are in a file of their own."""
    m = json.loads((Path(web) / "meta.json").read_text(encoding="utf-8"))
    if m.get("has_units"):
        m.update(json.loads((Path(web) / "units.json").read_text(encoding="utf-8")))
    return m


def split_routes(data_dir: Path) -> None:
    """``routes.json`` keeps the styles, zoom limits and weights (it opens the page); the lines go to ``routes_lines.json``, read when the map comes near the zoom they are drawn at (idempotent)."""
    f = data_dir / "routes.json"
    if not f.is_file():
        return
    obj = json.loads(f.read_text(encoding="utf-8"))
    if not isinstance(obj, dict) or not obj.get("features"):
        lines = data_dir / "routes_lines.json"
        if isinstance(obj, dict) and (not lines.is_file() or lines.read_text(encoding="utf-8").strip() == "[]"):     # no line has a shape: the page offers no switch for them
            lines.write_text("[]", encoding="utf-8")
            f.write_text(json.dumps({**obj, "none": True}, separators=(",", ":")), encoding="utf-8")
        return
    (data_dir / "routes_lines.json").write_text(json.dumps(obj["features"], separators=(",", ":")), encoding="utf-8")
    obj["features"] = []
    f.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")


def upgrade(page: str, page_path: Union[str, Path]) -> str:
    """Gives an older page the current loader (packed stops, route lines read lazily) and splits its ``data/`` files (idempotent; a page without a loader is unchanged)."""
    if _LOADER_V1 not in page and _LOADER_V2 not in page:
        return page
    data = Path(page_path).parent / "data"
    f = data / "stops.json"
    if f.is_file():
        obj = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(obj, dict) and not obj.get("packed"):
            f.write_text(json.dumps(pack_stops(obj), separators=(",", ":")), encoding="utf-8")
    split_routes(data)
    return page.replace(_LOADER_V1, LOADER, 1) if _LOADER_V1 in page else page.replace(_LOADER_V2, LOADER, 1)


def _take(page: str, name: str, out: Path, key: str) -> str:
    """Replace ``var <name> = {json};`` by a reference to the loaded data and write the json."""
    head = f"var {name} = "
    a = page.find(head)
    if a < 0:
        return page
    obj, end = _DEC.raw_decode(page, a + len(head))
    out.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")
    return page[:a] + f"var {name} = window.__transit.{key}" + page[end:]


def externalise(page: str, city_dir: Path) -> str:
    """The page with the route and stop data loaded from ``data/`` (unchanged when it has none of them)."""
    if "var stopsData = " not in page:
        return page
    opening = "(function() {\n  if (!map) return;"
    names = [n for n in ("routesFC", "stopsData") if f"var {n} = " in page]   # no routes: no line has a shape

    def wrapper(text: str) -> tuple:
        """Start and end of the function that uses the data."""
        return text.rfind(opening, 0, text.find(f"var {names[0]} = ")), text.find("\n})();", text.find("var stopsData = "))

    if min(wrapper(page)) < 0:
        return page
    data = city_dir / "data"
    data.mkdir(exist_ok=True)
    (data / "routes.json").write_text('{"type":"FeatureCollection","features":[]}', encoding="utf-8")
    (data / "routes_lines.json").write_text("[]", encoding="utf-8")
    if "routesFC" in names:
        page = _take(page, "routesFC", data / "routes.json", "routes")
    page = _take(page, "stopsData", data / "stops.json", "stops")
    sf = data / "stops.json"
    sf.write_text(json.dumps(pack_stops(json.loads(sf.read_text(encoding="utf-8"))), separators=(",", ":")), encoding="utf-8")
    start, end = wrapper(page)
    page = page[:start] + "window.__transitReady.then(function() {\n  if (!map) return;" + page[start + len(opening):end] + "\n});" + page[end + len("\n})();"):]
    split_routes(data)
    first = page.find('<script src="https://unpkg.com/maplibre')
    return page[:first] + LOADER + page[first:]


# ---- the data of another place's comparison ("Compare with" in the statistics tabs) -------------------------------------------------------------------------------

import numpy as np

COMPARE_FIXED = {"h3_cell", "level_of_service", "population", "equity_curve", "correlation"}


def shared_columns(column_lists: Iterable[Iterable[str]]) -> set[str]:
    """The column names that at least two places have (``column_lists``: one iterable of names per place): the names a comparison of two places can use."""
    from collections import Counter

    count: Counter = Counter()
    for names in column_lists:
        count.update(set(names))
    return {k for k, n in count.items() if n >= 2}


def compare_packs(city_dir: Path, stats: dict, los: dict, keep: set[str]) -> list[Path]:
    """Write ``<city_dir>/compare/<area>.json`` for each area of ``stats`` ({area: {column: list}}): the cells with the columns in ``keep`` and the level of service of every
    precomputed scoring and scenario (``los``: {"h3": {area: [cell]}, "los": {scoring: {scenario: {area: [value]}}}})."""
    out_dir = Path(city_dir) / "compare"
    out_dir.mkdir(exist_ok=True)
    nan = lambda v: [None if isinstance(x, float) and not np.isfinite(x) else x for x in v]  # noqa: E731
    paths = []
    for area, cols in stats.items():
        if not isinstance(cols, dict) or "h3_cell" not in cols:
            continue
        ids = cols["h3_cell"]
        pos = {h: i for i, h in enumerate(los["h3"].get(area, []))}
        idx = [pos.get(h, -1) for h in ids]
        out = {"h3_cell": ids}
        for k, v in cols.items():
            if k not in COMPARE_FIXED and k in keep and isinstance(v, list):
                out[k] = nan(v)
        if "population" in cols:
            out["population"] = nan(cols["population"])
        out["los"] = {n: {s: [None if j < 0 else arr[j] for j in idx] for s, a in sc.items() for arr in [a.get(area)] if arr is not None} for n, sc in los["los"].items()}
        path = out_dir / f"{area}.json"
        path.write_text(json.dumps(out, separators=(",", ":")))
        paths.append(path)
    return paths


def compare_file(city_dir: Path, areas: dict, keep: set[str], countries: dict[str, str], literature: dict | None = None) -> list[Path]:
    """Writes ``<city_dir>/results/compare_<area>.json``, what the statistics of another place read to compare with this one (``frontend/compare.js``): the rows of its own statistics (a sample) with
    the columns in ``keep``, the level of service under both baked scorings, the correlations and the density curve.

    Args:
        city_dir: Folder of the place.
        areas: ``{area: {column: list}}`` as the page reads them (``results/stats_data.json``).
        keep: Columns another place has too (:func:`shared_columns`).
        countries: Country of every place, by folder name. Places of one country also share the names of that country, others only the worldwide ones.
        literature: ``{area: correlation}`` under the literature scoring.

    Returns:
        The files.
    """
    from ..map.col_select import column_tier, world_names
    paths, world, own = [], world_names(), Path(city_dir).name
    always = ("h3_cell", "population", "level_of_service", "level_of_service_literature")
    for area, a in areas.items():
        if not isinstance(a, dict) or not isinstance(a.get("h3_cell"), list):
            continue
        out = {k: [float(f"{x:.4g}") if isinstance(x, float) else x for x in v] for k, v in a.items() if isinstance(v, list) and (k in always or k in keep)}
        out.update({k: a[k] for k in ("correlation", "equity_curve") if a.get(k)})
        out["same_country"] = sorted(k for k, v in countries.items() if k != own and v == countries.get(own))
        out["not_worldwide"] = {c: t for c in sorted(k for k in out if k in keep and k not in always) if (t := column_tier(c, world)) != "world"}
        if (literature or {}).get(area):
            out["correlation_literature"] = literature[area]
        paths.append(Path(city_dir) / "results" / f"compare_{area}.json")
        paths[-1].write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    return paths
