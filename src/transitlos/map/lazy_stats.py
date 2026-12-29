"""Splits the big column groups of a city's stats files into one file per column, loaded the first time a column is read.

    python -m transitlos.map.lazy_stats RESULTS_DIR [...]      # rewrites <city>/results/stats_<area>.js and stats_data.js, writes <city>/results/cols/<area>/<n>.json

A city page starts with `results/stats_data.js` (the first area) and loads the other areas on demand (`stats_<area>.js`, see `buildstamp.externalize_stats`). On the large cities
a few sources have hundreds of census columns (Toronto: 400 of 493) that take most of that file, and a visitor reads a handful of them. Every column of a source with at least
`MIN_GROUP` columns (the source is the name's prefix before the first underscore) moves to its own file; the area object gets a getter for it that fetches the file synchronously
the first time the value is read and then replaces itself by the array. The column names stay in the object (enumerable), so code that lists the columns keeps working.
What the page asks of many columns at once is worked out here and kept with the names (`facts`), so that opening the statistics loads no column for it: `same`, the columns that
carry the same data under another name (weighted correlation of 0.995 or more), and `sum`, the votes behind each party column.
Running it again on an already split file only adds missing facts.
"""
import hashlib
import json
import re
import sys
import warnings
from collections import Counter
from pathlib import Path

import numpy as np

MIN_GROUP = 40
RUNTIME = """(function(){
if (window.__installLazyStats) return;
window.__statsLazy = window.__statsLazy || {};
window.__installLazyStats = function(area) {
  var L = (window.__statsLazy || {})[area], o = (window.__statsData || {})[area], B = window.__statsBase || ''; if (!L || !o) return; if (L.facts) Object.defineProperty(o, '__facts', {value: L.facts, configurable: true});   // B: the folder of the place when several share one page
  Object.keys(L.map).forEach(function(name) {
    var fix = function(v) { Object.defineProperty(o, name, {value: v, writable: true, configurable: true, enumerable: true}); return v; };
    Object.defineProperty(o, name, {configurable: true, enumerable: true, set: fix, get: function() {
      var x = new XMLHttpRequest(); x.open('GET', B + L.dir + L.map[name] + '?v=' + L.v, false);
      try { x.send(); } catch (e) { return fix(null); }
      return fix(x.status === 200 ? JSON.parse(x.responseText) : null);
    }});
  });
};
})();
"""


#: the columns the page reads at once (the cells, the level of service, the people and the area): they stay in the file
CORE = {"h3_cell", "level_of_service", "population", "area_m2"}


def _lazy_of(a: dict) -> dict:
    return {k: v for k, v in a.items() if isinstance(v, list) and k not in CORE and len(v) > 200}


PARTY = re.compile(r"elec_(?:national|state|municipal)_\d{4}[A-Za-z]*_party_.+?_(votes|share)$")   # as PARTY_RE of transitlos.map.col_select


def _facts(a: dict) -> dict:
    """What the page would otherwise read whole columns for; ``a`` is the area with every column."""
    w = a.get("population")
    if not isinstance(w, list):
        return {}
    step, n = max(1, len(w) // 4000), len(w)   # the rows stats_correlation.js looks at
    num = lambda v: np.array([x if isinstance(x, (int, float)) else np.nan for x in v], dtype=float)
    names = [v["name"] for v in (a.get("correlation") or {}).get("variables", []) if isinstance(a.get(v["name"]), list) and len(a[v["name"]]) == n]
    names = list(dict.fromkeys(names))
    same: dict = {}
    if len(names) > 1:
        X = np.stack([num(a[k][::step]) for k in names])
        ww = np.nan_to_num(num(w[::step]))
        ok = np.isfinite(X) & (ww > 0)
        X = np.where(ok, X, 0.0)
        m = X.sum(1, keepdims=True) / np.maximum(ok.sum(1, keepdims=True), 1)
        s = np.where(ok, X - m, 0.0)
        s /= np.maximum(np.abs(s).max(1, keepdims=True), 1e-300)
        k = ok.astype(float)
        W, sx, sxy, sxx = (k * ww) @ k.T, (s * ww) @ k.T, (s * ww) @ s.T, (s * s * ww) @ k.T   # over the rows both columns have
        with warnings.catch_warnings(), np.errstate(all="ignore"):
            r = (sxy - sx * sx.T / W) / np.sqrt((sxx - sx ** 2 / W) * (sxx.T - sx.T ** 2 / W))
        for i, j in zip(*np.where(np.isfinite(r) & (np.abs(r) >= 0.995) & (k @ k.T >= 10))):
            if i != j:
                same.setdefault(names[i], []).append(names[j])
    people, tot = num(w), {}
    for c, v in a.items():
        p = PARTY.search(c)
        if p and isinstance(v, list) and len(v) == n:
            x = num(v)
            tot[c] = float(np.nansum(x if p[1] == "votes" else x * np.where(np.isfinite(people), people, 1.0)))
    return {"same": same, "sum": {c: round(t, 3) for c, t in tot.items()}}


def _add_facts(js: Path, res: Path, text: str) -> bool:
    """The facts of a file split before they existed, from its column files."""
    m = re.search(r"window\.__statsLazy\[(\"(?:[^\"\\]|\\.)*\")\] = ", text)
    reg, n = json.JSONDecoder().raw_decode(text[m.end():])
    if "facts" in reg:
        return False
    area, i = json.loads(m[1]), text.index("{", text.index("window.__statsData")) if js.name == "stats_data.js" else None
    if i is None:
        key = f"window.__statsData[{json.dumps(area)}] = "
        i = text.index(key) + len(key)
    data, _ = json.JSONDecoder().raw_decode(text[i:])
    a = dict(data[area] if js.name == "stats_data.js" else data)
    for k, f in reg["map"].items():
        a[k] = json.loads((res.parent / reg["dir"] / f).read_bytes())
    reg["facts"] = _facts(a)
    js.write_text(text[:text.rindex("(function(){\nif (window.__installLazyStats) return;", 0, m.start())] + _tail(area, reg), encoding="utf-8")
    return True


def _write_cols(lazy: dict, area: str, cols: Path) -> dict:
    d = cols / area
    d.mkdir(parents=True, exist_ok=True)
    mp, h = {}, hashlib.sha1()
    for j, (k, v) in enumerate(lazy.items()):
        b = json.dumps(v, separators=(",", ":")).encode()
        (d / f"{j}.json").write_bytes(b)
        h.update(b[:4096])
        mp[k] = f"{j}.json"
    return {"dir": f"results/cols/{area}/", "map": mp, "v": h.hexdigest()[:10]}


def _tail(area: str, reg: dict) -> str:
    return RUNTIME + f"window.__statsLazy[{json.dumps(area)}] = " + json.dumps(reg) + f";\nwindow.__installLazyStats({json.dumps(area)});\n"


def run_dir(res: Path, city: str = "") -> None:
    """Splits every stats_<area>.js of the results folder ``res`` (its column files go to ``res/cols``)."""
    for js in sorted(res.glob("stats_*.js")):
        text = js.read_text(encoding="utf-8")
        if "__installLazyStats(" in text:
            print(city, js.name, "facts added" if _add_facts(js, res, text) else "already split")
            continue
        if js.name == "stats_data.js":   # window.__statsData = {"first": {...}};  window.__statsAreaFiles = ...
            i = text.index("{", text.index("window.__statsData"))
            data, n = json.JSONDecoder().raw_decode(text[i:])
            area = next(iter(data))
            a, head, mid, rest = data[area], text[:i], None, text[i + n:]
        else:   # window.__statsData = window.__statsData || {}; window.__statsData["area"] = {...};
            area = js.stem[len("stats_"):]
            key = f'window.__statsData[{json.dumps(area)}] = '
            i = text.index(key) + len(key)
            a, n = json.JSONDecoder().raw_decode(text[i:])
            head, data, rest = text[:i], None, text[i + n:]
        lazy = _lazy_of(a)
        if not lazy:
            continue
        reg = _write_cols(lazy, area, res / "cols")
        reg["facts"] = _facts(a)
        core = {k: (None if k in lazy else v) for k, v in a.items()}
        if data is not None:
            data[area] = core
            out = head + json.dumps(data, separators=(",", ":")) + rest
        else:
            out = head + json.dumps(core, separators=(",", ":")) + rest
        js.write_text(out + ("" if out.endswith("\n") else "\n") + _tail(area, reg), encoding="utf-8")
        print(city, js.name, len(lazy), "columns split off")


if __name__ == "__main__":
    for c in sys.argv[1:]:
        run_dir(Path(c), Path(c).parent.name)
