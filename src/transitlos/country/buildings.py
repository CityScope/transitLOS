"""Building footprints and heights of a country as map tiles, for the "Buildings" geometry and the 3D view (``web/frontend/score_3d.js``).

Each unit is tiled on its own, then all become one archive per zoom range in ``tiles/buildings/``; the page reads them by view from zoom 12.
Terrain is read from public elevation tiles. The buildings carry the scores of their H3 cell.
"""
from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Optional, Sequence

import geopandas as gpd
import pandas as pd

from .spec import CountrySpec

if TYPE_CHECKING:
    from typing import Union

log = logging.getLogger(__name__)
NAMES = ("buildings", "buildings_lo")
SCORES = ("level_of_service", "level_of_service_literature")
CELL_RES = 11
FOLDER = "tiles/buildings"


def cell_scores(spec: CountrySpec, code: str) -> Optional[pd.DataFrame]:
    """The scores of the unit's res-11 cells, the empty ones among them; None without a table."""
    from . import tables

    g = tables.hex_frame(spec, code, CELL_RES)
    if g is None:
        return None
    return g.drop_duplicates("h3_cell").set_index("h3_cell")[[c for c in SCORES if c in g.columns]]


def tile_unit(spec: CountrySpec, code: str, out: Union[str, Path], sources: Optional[list] = None) -> int:
    """Tiles the buildings of one unit (most local source); returns their number.

    Args:
        spec: The country.
        code: Unit code.
        out: Map folder.
        sources: Sources of ``pygeofeatures.buildings``; None = the country's.
    """
    from fancymaps.tiles.buildings import write_building_tiles
    from pygeofeatures import buildings

    polygon = spec.polygons().loc[code, "geometry"]
    aoi = gpd.GeoDataFrame(geometry=[polygon], crs=4326)
    found = buildings.load_buildings(spec.iso3, aoi, cache_dir=spec.buildings_cache, sources=sources)
    if not len(found):
        return 0
    write_building_tiles(found, Path(out) / "building_units" / code, res=CELL_RES, min_zoom=14, cell_values=cell_scores(spec, code))
    return len(found)


def merge(out: Union[str, Path]) -> dict:
    """The units' archives as one per name in ``tiles/buildings``; returns ``{name: bytes}``."""
    from fancymaps.tiles.merge import merge_pmtiles

    sizes = {}
    for name in NAMES:
        parts = sorted((Path(out) / "building_units").glob(f"*/{name}.pmtiles"))
        if parts:
            sizes[name] = merge_pmtiles(parts, Path(out) / FOLDER / f"{name}.pmtiles").stat().st_size
    return sizes


def build(spec: CountrySpec, out: Union[str, Path], codes: Sequence[str], sources: Optional[list] = None) -> dict:
    """Tiles every unit and merges them; the units' own archives are deleted.

    Args:
        spec: The country.
        out: Map folder.
        codes: Unit codes.
        sources: Sources of ``pygeofeatures.buildings``.

    Returns:
        ``{name: bytes}`` of the merged archives.
    """
    shutil.rmtree(Path(out) / "building_units", ignore_errors=True)   # the scores in them are of an earlier build
    for code in codes:
        log.info(f"buildings {code}: {tile_unit(spec, code, out, sources):,}")
    sizes = merge(out)
    shutil.rmtree(Path(out) / "building_units", ignore_errors=True)
    return sizes


def dress(page: str, out: Union[str, Path]) -> str:
    """The page with the 3D view where the map folder has building tiles; safe to repeat."""
    if not (Path(out) / FOLDER / f"{NAMES[0]}.pmtiles").is_file() or "js/score_3d.js" in page:
        return page
    conf = {"buildings": FOLDER, "buildingsLo": (Path(out) / FOLDER / f"{NAMES[1]}.pmtiles").is_file()}
    head, sep, tail = page.rpartition("</body>")
    return f'{head}<script>window.VIEW3D_CFG = {json.dumps(conf)};</script><script src="js/score_3d.js"></script>\n{sep}{tail}'
