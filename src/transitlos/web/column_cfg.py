"""What "Color by" and the overlay control of a map page read: every census column with its kind, and the scripts that use it (``window.COLUMN_CFG``)."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Iterable, Mapping, Optional, Union

SCRIPTS = ("colorcols.js", "overlay.js")
_HIDDEN = re.compile(r"(_universe$|^u_|^_|^h3|^GEOID|^area_m2$|^level_of_service$|(^|_)resolution$)")
_OUTLINE = "'visibility', g === curGroup ? 'visible' : 'none'"
LANDUSE_COLOURS = {"water": "#4a90d9", "sea": "#1f5fa8", "forest": "#1b6b34", "park": "#8fd175", "protected": "#3fa58a", "farmland": "#e3cf6b", "residential": "#e8845c",
                   "commercial": "#d3455b", "industrial": "#8e5bb5", "public": "#c98bbd", "other": "#b9b9b9"}
_TAG = re.compile(r"<script>window\.COLUMN_CFG = .*?</script>(<script src=\"js/(fm_colorby|colorcols|overlay)\.js\"></script>)*", re.S)


def visible_columns(*lists: Iterable[str]) -> list:
    """The columns a control offers: every one of ``lists`` once, without universes and internal columns."""
    return [c for c in dict.fromkeys(c for names in lists for c in names) if not _HIDDEN.search(c)]


def _index(folder: Path) -> dict:
    f = folder / "index.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def config(folder: Union[str, Path], cells: str = "results/popup9/", attrs: str = "results/census_attrs/",
           outlines: Optional[Mapping[str, dict]] = None, area_stats: Optional[str] = None, extra: Iterable[dict] = ()) -> dict:
    """``window.COLUMN_CFG`` of the page in ``folder``.

    Args:
        folder: Folder of the page.
        cells: Cell tables (:func:`transitlos.map.popup_cells.write_popup_cells`), relative to the page.
        attrs: Census attribute files, relative to the page.
        outlines: ``{id: {"label", "url", "key", "value", "stats"}}`` outline layers: the features of the GeoJSON ``url`` whose property ``key`` is ``value``.
        area_stats: JSON ``{outline id: {area name: {column: value}}}``, relative to the page.
        extra: ``{"id", "label", "url"}`` geometries that the census view does not offer.
    """
    from pycensus.resample import CATEGORIES, kind_of
    from pygeofeatures.landuse.worldwide.osm import CLASSES, SHARE_COLUMNS

    folder = Path(folder)
    ix = _index(folder / cells)
    late = [c for level in _index(folder / attrs).values() for c in level.get("q", {})]
    cols = visible_columns(ix.get("cols", []), late)
    coarse = sorted(int(d.name[1:]) for d in (folder / cells).glob("r*") if d.name[1:].isdigit())
    landuse = {"landuse": "categorical", "unbuildable_share": "share", **dict.fromkeys(SHARE_COLUMNS, "share")}
    classes = {"landuse": [[k, CATEGORIES["landuse"][k], LANDUSE_COLOURS[k]] for k in CLASSES]} if "landuse" in cols else {}
    return {"cells": cells, "attrs": attrs, "coarse": coarse, "cols": cols, "kinds": {c: k for c in cols if (k := landuse.get(c) or kind_of(c))}, "classes": classes,
            "outlines": dict(outlines or {}), "areaStats": area_stats, "extra": list(extra)}


def dress(page: str, conf: dict) -> str:
    """The page with the configuration and the scripts before ``</body>``; safe to repeat."""
    tags = f"<script>window.COLUMN_CFG = {json.dumps(conf, ensure_ascii=False, separators=(',', ':'))};</script>" + "".join(
        f'<script src="js/{f}"></script>' for f in ("fm_colorby.js", *SCRIPTS))
    page = _TAG.sub("", page).replace(_OUTLINE, _OUTLINE.replace("curGroup ?", "curGroup && !window.__aoOff ?"))   # the overlay control switches the page's own outlines
    head, sep, tail = page.rpartition("</body>")
    return head + tags + sep + tail if sep else page + tags


def copy_scripts(js: Union[str, Path]) -> None:
    """Copies the scripts of :func:`dress` into the folder ``js``."""
    import fancymaps

    from .export import copy_script

    js = Path(js)
    js.mkdir(exist_ok=True)
    shutil.copy2(Path(fancymaps.__file__).parent / "frontend" / "colorby.js", js / "fm_colorby.js")
    for f in SCRIPTS:
        copy_script(f, js)


def _outline(label: str, url: str, key: str, value: str, stats: str) -> dict:
    return {"label": label, "url": url, "key": key, "value": value, "stats": stats}


def un_outline(url: str, key: str) -> dict:
    """The one overlay of the UN metropolitan areas (solid) and urban cores (``dashed``), features of ``url`` told apart by ``key``."""
    return {**_outline("UN metro area and core", url, key, "UN metro area", "metro"), "dashed": "UN urban core"}


CITY_OUTLINES = {"metro": un_outline("results/area_lines_un.geojson", "name"),
                 **{k: _outline(v, "results/area_lines_official.geojson", "name", v, k) for k, v in (("official", "Region"), ("municipality", "Municipality"))}}
