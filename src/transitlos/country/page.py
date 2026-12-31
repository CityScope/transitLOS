"""The look and the cards of a nation-wide page: control panel, statistics panel, stop / line / area cards, phone layout, translations, the scoring and the map editor (the modules of ``web/frontend``)
and the R2 table of the Scoring tab."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Mapping, Optional

import numpy as np

from . import buildings
from .packs import MARKER_COLUMNS
from .spec import CountrySpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union

MODULES = ("i18n.js", "mobile.js", "panel.js", "statsui.js", "cliptext.js", "mapcards.js", "opfill.js")   # in this order at the end of the page
TABLE = ("score_donut.js", "nation_r2.js")   # written by :func:`r2_table`
SCORING = ("modesplit.js", "score.js", "sample_db.js", "sdb_scoring.js", "score_config.js", "corlive.js", "national_scoring.js", "national_share.js", "national_share_view.js", "dotcard.js", "share_response.js", "share_curves.js", "score_money.js", "score_rank.js", "score_scn_cfg.js", "national_grid.js", "scenarios_tab.js", "national_scenarios.js")   # the baked scorings and Custom, from the national sample
EDITOR = ("edit.js", "score_costs.js", "national_edit.js", "score_edit_ui.js", "score_edit.js", "potcells.js", "potflags.js")   # the map editor and the potential markers under every scoring
MIN_UNITS = 10
CSS = "<style id='nationDesign'>.ptlos-mobile #routeEditToggleBtn{top:92px !important;left:8px !important}.ptlos-mobile #route-toolbar{top:136px !important;left:8px !important}.ptlos-mobile .maplibregl-ctrl-top-left{left:44px !important}html.ptlos-mobile{--tl-left:0px !important}</style>"
JS = """(function () {
  const rows = __ROWS__, name = {}; rows.forEach((r) => { name[r.city] = r.name; });
  function build() {
    const p = document.getElementById('statsTab_discretization'); if (!p || document.getElementById('scoreR2')) return;
    const d = document.createElement('div'); d.id = 'scoreR2'; d.style.margin = '0 0 14px'; p.insertBefore(d, p.firstChild); window.__scoreR2Table(d, rows, '__CODE__', (c) => name[c] || c, null, null, {all: false, columns: __COLUMNS__});
  }
  new MutationObserver(build).observe(document.documentElement, {childList: true, subtree: true}); build();
})();
"""


def config(spec: CountrySpec, columns: Optional[Mapping[str, str]] = None, built: str = "Literature", points: bool = False, share_year: str = "") -> dict:
    """What the scripts need to know about the country (``window.NATION_CFG``).

    Args:
        spec: The country.
        columns: The column of the tables with every baked scoring, ``{scoring: column}``.
        built: The scoring the development potentials of the tables were made with.
        points: Whether the map has the survey areas of :mod:`.share_points`.
        share_year: Years of the surveys, as text.
    """
    first, unit, municipality, section = spec.levels
    return {"area": spec.web + "/", "presets": "presets.json", "stats": spec.web + "/stats/", "columns": dict(columns or {"Fit": "level_of_service", "Literature": "level_of_service_literature"}),
            "units": {"state": first, "county": unit, "place": municipality, "district": "district", "section": section, "metro": municipality, "core": section},
            "editor": {"built": built}, "markers": MARKER_COLUMNS, "points": points, "shareYear": share_year,
            "currency": {"spain": "EUR"}.get(spec.country, "USD")}


def dress(page: str, conf: dict, table: bool = True) -> str:
    """The page with the shared modules' script tags, the hooks of the cards and the current controls; safe to repeat."""
    from ..map.build.restyle_controls import restyle_controls
    from ..map.cell_popup import refresh_popup
    from ..scenarios import goals

    page = restyle_controls(refresh_popup(page))
    tags = "".join(f'<script src="js/{m}"></script>' for m in (*MODULES, *(TABLE if table else ()), *SCORING, *EDITOR) if f'src="js/{m}"' not in page)
    if "window.__urbanClasses = " not in page:
        tags = goals.state_script() + tags
    text = f"<script>window.NATION_CFG = {json.dumps(conf)};</script>"
    page, had = re.subn(r"<script>window\.NATION_CFG = .*?</script>", lambda _: text, page)   # it stays before the scripts that read it
    if not had:
        tags = text + tags
    page = re.sub(r"<style id='nationDesign'>.*?</style>", "", page)
    page = page.replace('<select id="opacitySelect" style', '<select id="opacitySelect" data-first="transit_share" style', 1)      # what the opacity switch turns on
    return page.replace("</body>", tags + CSS + "\n</body>", 1)


def write(html_path: Union[str, Path], conf: dict, table: bool = True) -> None:
    """Copies the modules next to the page and adds them to it.

    Args:
        html_path: The page.
        conf: :func:`config`.
        table: Whether :func:`r2_table` was written.
    """
    import fancymaps

    from ..map import translations
    from ..map.buildstamp import write_stamped
    from ..web import column_cfg
    from ..web.export import copy_script

    path = Path(html_path)
    js = path.parent / "js"
    js.mkdir(exist_ok=True)
    shutil.copy2(Path(fancymaps.__file__).parent / "frontend" / "sampledb.js", js / "sample_db.js")   # the sample store of the browser
    for m in (*MODULES, *SCORING, *EDITOR, *(TABLE[:1] if table else ())):
        if m != "sample_db.js":
            copy_script(m, js)
    translations.write(path.parent / "i18n")
    outlines = {"metro": {**column_cfg.un_outline("stats_chunks/un_areas.geojson", "kind"), "value": "metro", "dashed": "core"}}
    columns = column_cfg.config(path.parent, cells="stats_chunks/popup9/", outlines=outlines, area_stats="stats_chunks/un_area_stats.json")
    column_cfg.copy_scripts(js)
    copy_script("score_3d.js", js)
    write_stamped(path, buildings.dress(column_cfg.dress(dress(path.read_text(encoding="utf-8"), conf, table), columns), path.parent))


def r2(mu: np.ndarray, y: np.ndarray, w: np.ndarray) -> float:
    """Weighted R2 of ``mu`` against ``y``, 4 decimals."""
    return round(float(1 - (w * (y - mu) ** 2).sum() / (w * (y - np.average(y, weights=w)) ** 2).sum()), 4)


def r2_rows(spec: CountrySpec, units: Mapping[str, np.ndarray], models: Mapping[str, tuple], code: str, name: str) -> list:
    """How much of the transit share each model explains on survey units left out of its fit: one row for the country, every first level unit and every processing unit with at least ``MIN_UNITS`` of them.

    Args:
        spec: The country.
        units: ``place`` (processing unit), ``y`` (share), ``w`` (weight) and ``<model>_<column>`` (prediction) of every survey unit.
        models: ``{model: its columns}``.
        code: Short code of the country.
        name: Name of the country.
    """
    place, y, w = units["place"].astype(str), units["y"], units["w"]
    names, first = spec.polygons()["name"].to_dict(), np.array([spec.first_level.get(p, "") for p in units["place"].astype(str)])
    areas = [(code, name, np.ones(len(y), bool))] + [("C:" + c, c, first == c) for c in sorted(set(first) - {""})]
    many = {c for c in set(first) if len(set(place[first == c])) > 1}   # a first level unit of one processing unit is listed once
    areas += sorted((("P:" + p, names.get(p, p), place == p) for p in set(place) if spec.first_level.get(p) in many), key=lambda a: a[1])
    out = []
    for key, label, m in areas:
        k = m & (w > 0)
        if k.sum() >= MIN_UNITS:
            out.append({"city": key, "name": label, "n_areas": int(k.sum()), "r2": {g: {c: r2(units[f"{g}_{c}"][k], y[k], w[k]) for c in cols} for g, cols in models.items()}})
    return out


def r2_table(out_dir: Union[str, Path], rows: list, columns: Mapping[str, str]) -> None:
    """The R2 table of the Scoring tab, drawn by ``score_donut.js``.

    Args:
        out_dir: Folder of the map.
        rows: :func:`r2_rows`; the first one is the country.
        columns: Titles of the columns that are not the standard ones.
    """
    js = Path(out_dir) / "js"
    js.mkdir(exist_ok=True)
    text = JS.replace("__ROWS__", json.dumps(rows, ensure_ascii=False)).replace("__CODE__", rows[0]["city"]).replace("__COLUMNS__", json.dumps(dict(columns)))
    (js / TABLE[1]).write_text(text, encoding="utf-8")
