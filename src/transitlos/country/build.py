"""The page of a nation-wide map, all steps in order: ``build(spec, codes, out, presets, ...)``.

Heavy levels (H3 7-11, census sections) are tiled one unit at a time and loaded lazily by the page.
"""
from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Callable, Optional, Sequence

import geopandas as gpd

from . import buildings, chunks, editor, lines, network_costs, packs, sample, tables
from .spec import CountrySpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union

log = logging.getLogger(__name__)
MERGED = ("h3_7", "h3_8", "h3_9")   # levels seen over many units at once: one archive each
PAINTED = ("level_of_service", "level_of_service_literature", "population", "population_density", "transit_share", "landuse")   # their tile properties; other columns come from the cell tables


def open_at(html_path: Union[str, Path], center: Sequence[float], zoom: float) -> None:
    """Makes the page open at ``center`` (lon, lat): islands far away would stretch the bounds."""
    from ..map.buildstamp import write_stamped

    path = Path(html_path)
    text = re.sub(r"center: \[[^\]]*\],(\s*)zoom: [0-9.]+,", rf"center: [{center[0]}, {center[1]}],\1zoom: {zoom},", path.read_text(encoding="utf-8"), count=1)
    write_stamped(path, text)


def build(spec: CountrySpec, codes: Sequence[str], out: Union[str, Path], presets: list, make_writers: Callable, tag: str = "national", ranking: Optional[Callable] = None, after_scoring: Sequence[Callable] = (),
          design: Optional[Callable] = None) -> str:
    """Builds the map folder.

    Args:
        spec: The country.
        codes: Units to include.
        out: Folder of the map.
        presets: The scorings of the page (:func:`.packs.scoring_pack`).
        make_writers: The tile writers of the heavy levels, ``make_writers(codes, h3=..., census=..., h3_resolutions=...)``.
        tag: Name of the fit in the units' folders.
        ranking: ``ranking(chunk_dir)``: what the study adds to the ranking (observed shares).
        after_scoring: Steps ``f(out)`` that need the scoring pack (the study's share model).
        design: ``design(html_path)``: scripts and look of the page.

    Returns:
        Path of the page.
    """
    from ..map.build import build_city_map
    from ..map.build.route_tiles import add_straight
    from ..map.lazy_stats import run_dir
    from fancymaps.tiles import merge

    out, codes = Path(out), list(codes)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    inputs = tables.assemble(spec, codes)
    log.info(f"assembled {len(codes)} units in {time.time() - t0:.0f}s")
    writers = make_writers(codes, h3=lambda c, r, circles: tables.hex_frame(spec, c, r, circles), census=lambda c, level: tables.census_frame(spec, c, level), h3_resolutions=tables.EXTERNAL_H3,
                           census_levels=(spec.levels[3],))
    writers.update({k: merge.merged(w, PAINTED) for k, w in writers.items() if k[1] in MERGED})
    scope = chunks.build(spec, codes, out)
    edges = gpd.GeoDataFrame({"level_of_service": []}, geometry=[], crs=4326)
    html = build_city_map(tiles_dir=str(out / "tiles"), out_html=str(out / "map.html"), edges_gdf=edges, include_streets=False, external_tile_writers=writers, stats_scope_cfg=scope, **inputs)
    add_straight(out, tables.straight_chunks(spec, codes))
    lines.times(spec, out)
    if spec.iso3:
        buildings.build(spec, out, codes)
    open_at(html, spec.center, spec.zoom)
    run_dir(out / "results", spec.country)      # one file per census column, read the first time it is needed
    (out / "results" / "stats_data.json").unlink(missing_ok=True)      # the page does not use the full copy
    log.info(f"tiles, statistics and page in {time.time() - t0:.0f}s")
    return finish(spec, out, presets, tag, ranking, after_scoring, design)


def finish(spec: CountrySpec, out: Union[str, Path], presets: list, tag: str = "national", ranking: Optional[Callable] = None, after_scoring: Sequence[Callable] = (), design: Optional[Callable] = None) -> str:
    """The second half of :func:`build`, on a folder whose tiles, statistics and page are written: ranking, scorings, shares, costs, editor and look."""
    out, t0 = Path(out), time.time()
    html = str(out / "map.html")
    if ranking:
        ranking(out / chunks.DIRNAME)
    sample.analyses(spec, out)
    log.info(f"statistics of the country: {sample.shrink(spec, out)} rows")
    packs.scoring_pack(spec, out, presets, tag)
    packs.share_levels(spec, out)
    for step in after_scoring:
        step(out)
    if (network_costs.folder(spec) / "network.parquet").is_file():      # computed on its own: network_costs.compute
        network_costs.add_to_map(spec, out)
    editor.build(spec, out)
    packs.markers(spec, out)
    if design:
        design(html)
    log.info(f"wrote {html} in {time.time() - t0:.0f}s")
    return html
