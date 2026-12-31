"""The description of a country, everything the steps of a nation-wide map need to know about it."""
from __future__ import annotations

import functools
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Collection, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from ..access.items import SPEED_CLIP

if TYPE_CHECKING:
    from transitlos.access import core

if TYPE_CHECKING:      # the fits' interpreter has no geopandas
    import geopandas as gpd


@dataclass(frozen=True, eq=False)
class CountrySpec:
    """One country.

    Args:
        country: Key of the country in pyCensus (``spain``); names of the levels and ISO code come from there.
        root: Folder of the study.
        first_level: Name of the first level unit (region, community, state) of every processing unit, ``{unit id: name}``. A country with a single level gives every unit its own name.
        season: First and last day looked at for the usual weekday of a feed (ISO dates).
        metric_crs: EPSG code in metres that fits the whole country.
        center: ``(lon, lat)`` the page opens at.
        zoom: Zoom it opens at.
        levels: Names of the four levels of the tables, coarse to fine: first level, processing unit, municipality, census section.
        section_digits: ``{"municipality": 5, "district": 7}``: how many characters of a section's id are the id of its municipality and of its district. Leave a level out when the ids do not say it:
            the tables then need a column of that name.
        unit_digits: How many characters of a municipality's or section's id are the id of its unit; None: the ``unit`` column of the tables.
        units_folder: Folder of the units inside ``root``.
        speed_clip: Lowest and highest speed counted by mode (0 bus, 1 tram, 2 rail), km/h.
        reach_m: Search reach of a station (m).
        long_reach_m: Reach of the stations with long-distance lines (m).
        far_m: Distance (m) beyond which few services are kept.
        headway_max: Services with a longer headway (min) count nothing in the browser's scoring.
        unit_res: Where the first level, the unit, the municipality, the district and the section sit among the H3 resolutions, by the size of their areas.
        street_simplify_m: Distance (m) within which street nodes are merged.
        codes: Short codes of first level units that are not their first three letters.
        names_file: Table ``GEOID, name`` of the municipalities (optional).
        iso3: ISO 3166-1 alpha-3 code, for the building sources of ``pygeofeatures``.
        water_files: Files with the polygons (``kind`` = water, sea) of its lakes, rivers and sea (``transitlos.country.landuse.extract_areas``): hexagons in them get no level of service.
        buildings_cache: Cache folder of the building footprints (``pycensus`` gba); None = the shared cache.
        metro_cache: Cache folder of the UN metropolitan areas and urban cores (``pycensus``); None = the shared cache.
        official_metro: The metropolitan areas are the official ones of the country (Europe: functional urban areas of Eurostat) and not those of the UN.
        countries_cache: Cache folder of the outlines of the other countries (``pycensus`` Natural Earth), where route lines end; None = the pycensus cache.
        may_compete: From a feed folder to its route ids that may have competitors by law, a function of a module (``pyGTFSHandler.feed.Feed``); None: every route.
    """

    country: str
    root: Path
    first_level: Mapping[str, str]
    season: Tuple[str, str]
    metric_crs: int = 3035
    center: Tuple[float, float] = (0.0, 0.0)
    zoom: float = 5.2
    levels: Sequence[str] = ("region", "subregion", "municipality", "section")
    section_digits: Mapping[str, int] = field(default_factory=dict)
    unit_digits: Optional[int] = None
    units_folder: str = "units"
    speed_clip: Mapping[int, Tuple[float, float]] = field(default_factory=lambda: dict(SPEED_CLIP))
    reach_m: float = 5000.0
    long_reach_m: float = 50000.0
    far_m: float = 2000.0
    headway_max: float = 240.0
    unit_res: Sequence[float] = (2.5, 3.5, 6.4, 7.4, 8.4)
    street_simplify_m: float = 0.0
    codes: Mapping[str, str] = field(default_factory=dict)
    names_file: Optional[Path] = None
    metro_cache: Optional[Path] = None
    official_metro: bool = False
    water_files: Sequence[Path] = ()
    iso3: str = ""
    buildings_cache: Optional[Path] = None
    countries_cache: Optional[Path] = None
    may_compete: Optional[Callable[[str], Collection[str]]] = None

    # -- folders ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
    @property
    def data(self) -> Path:
        """Folder of the country's shared data."""
        return Path(self.root) / "data"

    @property
    def feeds(self) -> Path:
        """One folder per unpacked feed."""
        return self.data / "gtfs_dirs"

    @property
    def scoring(self) -> Path:
        """Stations, profiles and the service day of every feed."""
        return self.data / "scoring"

    @property
    def geometry_file(self) -> Path:
        """``GEOID, name, geometry`` of the processing units."""
        own = Path(self.root) / "additional_data" / "province_geometry.geoparquet"
        return own if own.is_file() else self.data / "unit_geometry.geoparquet"

    @property
    def web(self) -> str:
        """Folder of the browser's data inside the map folder."""
        return f"web/{self.country}"

    def unit(self, code: str) -> Path:
        """Folder of one unit."""
        return Path(self.root) / self.units_folder / code

    def downloads(self, code: str) -> Path:
        """The tables of a unit (``h3_res<r>.parquet``, ``census_<level>.parquet``)."""
        return self.unit(code) / "results" / "metro" / "downloads"

    # -- units --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
    def finished(self, only: Optional[Sequence[str]] = None) -> List[str]:
        """Ids of the units whose tables exist."""
        folder = Path(self.root) / self.units_folder
        codes = sorted(p.name for p in folder.iterdir() if (self.downloads(p.name) / "h3_res11.parquet").is_file())
        return [c for c in codes if not only or c in set(only)]

    def polygons(self) -> gpd.GeoDataFrame:
        """The processing units (EPSG:4326), by id, with their ``name``."""
        return _polygons(str(self.geometry_file))

    def groups(self, codes: Sequence[str]) -> Dict[str, List[str]]:
        """``{first level name: its units}``."""
        out: Dict[str, List[str]] = {}
        for c in codes:
            out.setdefault(self.first_level[c], []).append(c)
        return dict(sorted(out.items()))

    def unit_of(self, table: pd.DataFrame) -> np.ndarray:
        """The processing unit of every row of a census table (``GEOID``)."""
        return table["GEOID"].astype(str).str[:self.unit_digits].to_numpy(object) if self.unit_digits else table["unit"].astype(str).to_numpy(object)

    def parent_of(self, sections: pd.Series, level: str, table: Optional[pd.DataFrame] = None) -> pd.Series:
        """The municipality or district of census sections, given by id.

        Args:
            sections: Section ids.
            level: ``municipality`` or ``district``.
            table: Section table with a column ``level`` (needed when ``section_digits`` lacks it).
        """
        n = self.section_digits.get(level)
        if n:
            return sections.str[:n]
        if table is None or level not in table:
            return pd.Series([None] * len(sections), index=sections.index, dtype=object)
        return sections.map(dict(zip(table["GEOID"].astype(str), table[level])))

    def names(self) -> dict:
        """``{municipality id: name}`` from ``names_file``."""
        f = self.names_file
        return dict(pd.read_parquet(f).assign(GEOID=lambda t: t["GEOID"].astype(str)).values) if f and Path(f).is_file() else {}

    # -- service --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
    def feed_days(self, only: Optional[Sequence[str]] = None) -> Dict[str, str]:
        """``{feed: service day}`` the scoring measured every feed on."""
        import json

        d = json.loads((self.scoring / "feed_days.json").read_text())
        return {k: str(v)[:10] for k, v in sorted(d.items()) if not only or k in only}

    def config(self) -> core.Config:
        """The search configuration (``transitlos.access.core.Config``)."""
        from transitlos.access import core

        return core.Config(max_walk_m=self.reach_m, far_m=self.far_m)

    def station_reach(self, long_distance: np.ndarray) -> np.ndarray:
        """Search reach (m) of every station; ``long_distance``: True for those with a long-distance line."""
        return np.where(np.asarray(long_distance, bool), self.long_reach_m, self.reach_m).astype(np.float32)


@functools.lru_cache(maxsize=4)
def _polygons(path: str) -> gpd.GeoDataFrame:
    import geopandas as gpd

    g = gpd.read_parquet(path).to_crs(4326)
    g = g.assign(GEOID=g["GEOID"].astype(str))
    width = g["GEOID"].str.len().max()
    return g.assign(GEOID=g["GEOID"].str.zfill(width) if g["GEOID"].str.isdigit().all() else g["GEOID"]).set_index("GEOID")
