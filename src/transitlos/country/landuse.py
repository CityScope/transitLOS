"""The land use of a country in the tables of its units (``pygeofeatures.landuse``): ``landuse``, a share per class and ``unbuildable_share`` (the land that cannot take housing)."""
from __future__ import annotations

import itertools
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

import geopandas as gpd
import pandas as pd
import pyarrow.parquet as pq

from .spec import CountrySpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union


def extract_areas(pbf: Union[str, Path], folder: Union[str, Path], with_protected: bool = True) -> Path:
    """The land use areas and the sea of an OpenStreetMap extract, read once and kept in ``folder``; ``with_protected=False`` leaves the protected areas to a national registry."""
    from pygeofeatures.landuse.worldwide.osm import coastline, load, sea

    f = Path(folder) / f"{Path(pbf).name.split('.')[0]}{'' if with_protected else '_osm'}_uses.parquet"   # files without "_uses" lack the classes that take housing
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


def columns(shares: pd.DataFrame) -> dict:
    """The land use columns of :func:`~pygeofeatures.landuse.worldwide.osm.cell_shares` as written into tables."""
    from pygeofeatures.landuse.worldwide.osm import SHARE_COLUMNS

    return {**{c: shares[c].to_numpy("float32") for c in (*SHARE_COLUMNS, "unbuildable_share")}, "landuse": shares["landuse"].to_numpy(object)}


def add_to_table(f: Path, areas: gpd.GeoDataFrame) -> Optional[pd.DataFrame]:
    """Writes the land use columns into a table of hexagons (``h3_cell``) or of polygons (safe to repeat); returns it, None without the file."""
    from pygeofeatures.landuse.worldwide.osm import area_shares, cell_shares

    if not f.is_file():
        return None
    hexagons = f.stem.startswith("h3_")
    geo = b"geo" in (pq.read_schema(f).metadata or {})   # a table with geometries stays one
    t = gpd.read_parquet(f) if geo else pd.read_parquet(f)
    shares = cell_shares(areas, t["h3_cell"].astype(str).tolist()) if hexagons else area_shares(areas, t.geometry)
    t = t.assign(**columns(shares))
    part = f.with_suffix(".part")
    t.to_parquet(part) if geo else t.to_parquet(part, index=False)
    part.rename(f)
    return t


def by_group(frame: gpd.GeoDataFrame, key: str) -> pd.DataFrame:
    """The land use of groups of polygons: shares averaged by area, ``landuse`` the largest; indexed by ``key``, empty without the columns."""
    from pygeofeatures.landuse.worldwide.osm import SHARE_COLUMNS, majority

    cols = [c for c in (*SHARE_COLUMNS, "unbuildable_share") if c in frame.columns]
    if not cols or "landuse" not in frame.columns:
        return pd.DataFrame()
    area = frame.geometry.to_crs(6933).area.to_numpy()
    v = frame[cols].to_numpy(float)
    known = np.isfinite(v) * area[:, None]
    keys = frame[key].to_numpy()
    total = pd.DataFrame(known, columns=cols).groupby(keys).sum()
    out = pd.DataFrame(np.nan_to_num(v) * area[:, None], columns=cols).groupby(keys).sum() / total.where(total > 0)
    out["landuse"] = majority(out)
    return out


def empty_shares(spec: CountrySpec, code: str, res: int, have: pd.Series, areas: gpd.GeoDataFrame) -> None:
    """``landuse_empty_res<res>.parquet``: the land use of the unit's drawn hexagons without people."""
    from pygeofeatures.landuse.worldwide.osm import cell_shares

    from . import empty_cells

    rows = empty_cells.rows(spec, code, res, have)
    f = spec.downloads(code) / f"landuse_empty_res{res}.parquet"
    if not len(rows):
        f.unlink(missing_ok=True)
        return
    ids = rows["h3_cell"].astype(str).tolist()
    pd.DataFrame({"h3_cell": ids, **columns(cell_shares(areas, ids))}).to_parquet(f, index=False)


def fill(spec: CountrySpec, code: str, files: Iterable[Path]) -> str:
    """Writes the land use into every hexagon and census table of a unit (safe to repeat); returns a line to log."""
    from .packs import H3_LEVELS

    x0, y0, x1, y1 = spec.polygons().loc[[code]].total_bounds
    box = (x0 - 0.1, y0 - 0.1, x1 + 0.1, y1 + 0.1)
    areas = pd.concat([gpd.read_parquet(f, bbox=box) for f in files], ignore_index=True)
    said = ""
    for res in H3_LEVELS:
        t = add_to_table(spec.downloads(code) / f"h3_res{res}.parquet", areas)
        if t is None:
            continue
        empty_shares(spec, code, res, t["h3_cell"], areas)
        if res == 9 and "population" in t:
            no = t["unbuildable_share"] >= 0.5
            said = f"{no.mean():.0%} of the hexagons, {t['population'][no].sum() / max(t['population'].sum(), 1):.1%} of the people on land that cannot take housing"
    for f in sorted(spec.downloads(code).glob("census_*.parquet")):
        add_to_table(f, areas)
    return f"{code} {len(areas)} areas: {said}"


def write(spec: CountrySpec, files: Iterable[Path], only: Optional[Iterable[str]] = None, workers: int = 4) -> None:
    """:func:`fill` for the finished units."""
    codes = spec.finished(only)
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as ex:
        for line in ex.map(fill, itertools.repeat(spec), codes, itertools.repeat(list(files))):
            print(line, flush=True)
