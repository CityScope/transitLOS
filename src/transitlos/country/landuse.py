"""The land of a country that cannot take housing (parks, water, sea, protected areas, forest) as ``unbuildable_share`` in the hexagon tables of its units (``pygeofeatures.landuse``)."""
from __future__ import annotations

import itertools
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Iterable, Optional

import geopandas as gpd
import pandas as pd

from .packs import H3_LEVELS
from .spec import CountrySpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union


def extract_areas(pbf: Union[str, Path], folder: Union[str, Path], with_protected: bool = True) -> Path:
    """The unbuildable areas and the sea of an OpenStreetMap extract, read once and kept in ``folder``; ``with_protected=False`` leaves the protected areas to a national registry."""
    from pygeofeatures.landuse.worldwide.osm import coastline, load, sea

    f = Path(folder) / f"{Path(pbf).name.split('.')[0]}{'' if with_protected else '_osm'}.parquet"
    if not f.is_file():
        f.parent.mkdir(parents=True, exist_ok=True)
        a = load(str(pbf))
        if not with_protected:
            a = a[a["kind"] != "protected"]
        keep(pd.concat([a, sea(coastline(str(pbf)))], ignore_index=True), f)
    return f


def keep(areas: gpd.GeoDataFrame, f: Path) -> Path:
    """Areas (``kind``, geometry in degrees) in a file that can be read by box."""
    part = f.with_suffix(".part")
    gpd.GeoDataFrame(areas[["kind", "geometry"]], crs=4326).to_parquet(part, write_covering_bbox=True)
    part.rename(f)
    return f


def fill(spec: CountrySpec, code: str, files: Iterable[Path]) -> str:
    """Writes ``unbuildable_share`` into every hexagon table of a unit (safe to repeat); returns a line to log."""
    from pygeofeatures.landuse.worldwide.osm import cell_shares

    x0, y0, x1, y1 = spec.polygons().loc[[code]].total_bounds
    box = (x0 - 0.1, y0 - 0.1, x1 + 0.1, y1 + 0.1)
    areas = pd.concat([gpd.read_parquet(f, bbox=box) for f in files], ignore_index=True)
    said = ""
    for res in H3_LEVELS:
        f = spec.downloads(code) / f"h3_res{res}.parquet"
        if not f.is_file():
            continue
        t = pd.read_parquet(f)
        s = cell_shares(areas, t["h3_cell"].astype(str).tolist())["unbuildable_share"].to_numpy("float32")
        t["unbuildable_share"] = s
        t.to_parquet(f.with_suffix(".part"), index=False)
        f.with_suffix(".part").rename(f)
        if res == 9 and "population" in t:
            said = f"{(s >= 0.5).mean():.0%} of the hexagons, {t['population'][s >= 0.5].sum() / max(t['population'].sum(), 1):.1%} of the people on land that cannot take housing"
    return f"{code} {len(areas)} areas: {said}"


def write(spec: CountrySpec, files: Iterable[Path], only: Optional[Iterable[str]] = None, workers: int = 6) -> None:
    """:func:`fill` for the finished units."""
    codes = spec.finished(only)
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as ex:
        for line in ex.map(fill, itertools.repeat(spec), codes, itertools.repeat(list(files))):
            print(line, flush=True)
