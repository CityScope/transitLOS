"""The sample of cells behind the statistics panel of a nation-wide map, and the two analyses of every area.

The sample is stratified by the terciles of the cells' population in every unit, so the sparse cells that make up most of a country's area are represented as well as the dense ones; each stratum's count
columns are rescaled so that the totals of the sample equal those of the unit (rates stay as they are).
"""
from __future__ import annotations

import gzip
import json
import shutil
from functools import partial
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Optional, Sequence

import geopandas as gpd
import h3
import pandas as pd
import shapely

from .spec import CountrySpec
from .tables import cells

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union

LOS = "level_of_service"
KEYS = ("correlation", "equity_curve")
MARKED = "equity_areas"      # potential_areas


def is_count(col: str) -> bool:
    """Whether a column is a count, so it is rescaled."""
    from pycensus import resample

    return resample.is_count(col) is True or col in ("population", "census_residents", "area_m2")   # only what the schemas call a count is rescaled; a column no schema knows is a rate


def unit_sample(spec: CountrySpec, code: str, res: int = 9, per_stratum: int = 1200) -> pd.DataFrame:
    """The stratified sample of a unit's populated cells."""
    df = cells(spec, code, res)
    pop = pd.to_numeric(df["population"], errors="coerce").fillna(0.0)
    df = df[pop > 0].reset_index(drop=True)
    pop = pd.to_numeric(df["population"], errors="coerce")
    num = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and c not in ("h3_cell",)]
    counts = [c for c in num if is_count(c)]
    strata = pd.qcut(pop.rank(method="first"), 3, labels=False)
    parts = []
    for s in range(3):
        d = df[strata == s]
        if not len(d):
            continue
        k = min(per_stratum, len(d))
        pick = d.sample(k, random_state=s)
        whole, part = d[counts].sum(), pick[counts].sum()
        pick = pick.copy()
        pick[counts] = pick[counts].astype("float64") * (whole / part).where(part > 0, len(d) / k)   # the stratum's totals, column by column
        parts.append(pick)
    return pd.concat(parts, ignore_index=True)


def national(spec: CountrySpec, codes: Sequence[str], res: int = 9, per_stratum: int = 1200) -> gpd.GeoDataFrame:
    """The samples of the units together, as hexagons."""
    t = pd.concat([unit_sample(spec, c, res, per_stratum) for c in codes], ignore_index=True)
    ll = [h3.cell_to_boundary(c) for c in t["h3_cell"]]
    geoms = [shapely.Polygon([(lon, lat) for lat, lon in b]) for b in ll]
    return gpd.GeoDataFrame(t, geometry=geoms, crs=4326)


def shrink(spec: CountrySpec, out: Union[str, Path]) -> int:
    """The national statistics the page opens with (``results/stats_data.js`` and its column files) with the rows of the country's sample (``stats_chunks/Nation.json.gz``);
    what is not a column stays."""
    from transitlos.map.lazy_stats import run_dir

    res = Path(out) / "results"
    f = res / "stats_data.js"
    text = f.read_text(encoding="utf-8")
    start = text.index("window.__statsData = ") + len("window.__statsData = ")
    data, end = json.JSONDecoder().raw_decode(text[start:])
    rest = text[start + end:].split("(function(){\nif (window.__installLazyStats)")[0]   # what the page builder put after the data
    old, n = data["metro"], len(data["metro"]["level_of_service"])
    nation = json.loads(gzip.decompress((Path(out) / "stats_chunks" / "Nation.json.gz").read_bytes()))
    data["metro"] = {**{k: v for k, v in old.items() if v is not None and not (isinstance(v, list) and len(v) == n)}, **nation}
    f.write_text("window.__statsData = " + json.dumps(data, separators=(",", ":")).replace("NaN", "null") + rest, encoding="utf-8")
    shutil.rmtree(res / "cols", ignore_errors=True)
    run_dir(res, spec.country)
    return len(nation["h3_cell"])


def page_labels(page: Path) -> dict:
    """Resolution label of the columns of a page, from its column texts."""
    from transitlos.map.build.native_resolution import column_labels

    text, mark = Path(page).read_text(encoding="utf-8"), "window.__columnMeta = "
    meta = json.JSONDecoder().raw_decode(text, text.index(mark) + len(mark))[0]
    return column_labels({"column": c, "resolution": m.get("resolution"), "native_levels": m.get("level")} for c, m in meta.items())


def units_of(spec: CountrySpec) -> dict:
    """The unit of the country (a province) of every inhabited res-7 hexagon."""
    parts = []
    for code in spec.finished():
        f = spec.unit(code) / "scoring" / "own_cells.parquet"
        t = pd.read_parquet(f)["h3_cell"].astype(str)
        parts.append(pd.DataFrame({"cell": [h3.cell_to_parent(c, 7) for c in t]}).value_counts("cell").rename("n").reset_index().assign(code=code))
    t = pd.concat(parts).sort_values("n").drop_duplicates("cell", keep="last")
    return dict(zip(t["cell"], t["code"]))


def analyse(f: Path, hexes: Optional[Path] = None, levels: Sequence[str] = (), labels: Optional[dict] = None, units: Optional[dict] = None) -> str:
    """Adds the two analyses of the statistics panel to an area's table: what goes with the level of service beside density, and the density the potential reads.
    With ``hexes`` (the country's hexagons, ``potential_areas.hexagons``; the table of the whole country) also the curves between density and level of service, one model for every place, and the areas it marks.
    ``units`` (:func:`units_of`): an area of several provinces compares each only with itself; the page needs them too, in the column ``province``."""
    from transitlos.map.build.stats_payload import correlation_payload, density_field, equity_curve

    from . import potential_areas

    f = Path(f)
    data = {k: v for k, v in json.loads(gzip.decompress(f.read_bytes())).items() if isinstance(v, list)}
    t = pd.DataFrame(data)
    num = [c for c in t.columns if c not in ("h3_cell", "place", "province") and not c.startswith(LOS)]
    t[num] = t[num].apply(pd.to_numeric, errors="coerce")
    said, name, places = [], f.name[:-8], None
    data.pop("province", None)
    if units:
        found = pd.Series([units.get(h3.cell_to_parent(c, 7) if h3.get_resolution(c) >= 7 else h3.cell_to_center_child(c, 7), "") for c in t["h3_cell"]])
        if found.nunique() > 1:
            places, data["province"] = found.to_numpy(), found.tolist()
    field = {"field": density_field(t)} if density_field(t) else None
    if hexes is not None:
        h = pd.read_parquet(hexes)
    for tail in ("", "_literature"):
        if LOS + tail not in t:
            continue
        g = t.assign(**{LOS: pd.to_numeric(t[LOS + tail], errors="coerce")})
        for key, value in zip(KEYS, (correlation_payload(g, num, labels, places), equity_curve(g) if hexes is not None else field)):
            if value is not None:
                data[key + tail] = json.loads(json.dumps(value, default=float).replace("NaN", "null").replace("Infinity", "null"))
            if key == "equity_curve" and value is not None and hexes is not None:
                data[MARKED + tail] = potential_areas.of_table(t, value["field"], LOS + tail, h, levels)
                if not tail:
                    data[MARKED]["rows"] = potential_areas.rows_of(t, h, levels)
            said.append(f"{key}{tail}: {len(value.get('variables', value)) if value else 'none'}")
    f.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), 6))
    return f"{name}: {len(t)} rows, " + ", ".join(said)


def analyses(spec: CountrySpec, out: Path, workers: int = 5) -> None:
    """The correlations of every area, and the country's model of the potential with the areas it marks, under the fitted scoring and, with the suffix ``_literature``, the literature one."""
    from ..map.build.stats_payload import BUFFER_FIELD, WORKPLACES_BUFFER_FIELD, OWN_DENSITY
    from . import packs, potential_areas

    files = [f for f in sorted((Path(out) / "stats_chunks").glob("*.json.gz"))]
    columns = ["population", LOS, f"{LOS}_literature", "unbuildable_share", BUFFER_FIELD, WORKPLACES_BUFFER_FIELD, *(c for own in OWN_DENSITY.values() for c in own)]
    hexes = Path(out) / "tmp_potential_hexagons.parquet"
    pd.concat([potential_areas.hexagons(spec, c, packs.MARKER_RES, columns) for c in spec.finished()], ignore_index=True).to_parquet(hexes)
    whole, labels, units = next(f for f in files if f.name == "Nation.json.gz"), page_labels(Path(out) / "map.html"), units_of(spec)
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        first = pool.submit(analyse, whole, hexes, spec.levels, labels, units)
        for line in pool.map(partial(analyse, labels=labels, units=units), [f for f in files if f != whole], chunksize=4):
            print(line, flush=True)
        print(first.result(), flush=True)
    hexes.unlink()
