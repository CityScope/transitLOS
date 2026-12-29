# transitLOS

Transit level-of-service scores, fits and maps.

```bash
pip install "transitlos @ git+https://github.com/CityScope/transitLOS.git"
```

## Try it

Nothing to install: each notebook installs the package and downloads its data on Google Colab.

| Notebook | |
|---|---|
| Transit level of service | [![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/CityScope/transitLOS/blob/main/examples/transit_level_of_service.ipynb) |
| Transit equity | [![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/CityScope/transitLOS/blob/main/examples/transit_equity.ipynb) |
| Fit your own transit score | [![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/CityScope/transitLOS/blob/main/examples/fit_your_own_score.ipynb) |
| Statistics of a score | [![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/CityScope/transitLOS/blob/main/examples/statistics.ipynb) |

Documentation and API reference: https://cityscope.github.io/transitLOS/

---

`transitLOS` computes a **transit level of service (LOS)** accessibility score by tying
together three previously separate pieces of infrastructure in the AccessibilityMIT /
City Scope project family:

- **[geohierarchy](https://github.com/CityScope/geohierarchy)** — nested geographic unit
  hierarchies (e.g. block/tract/place, or H3 cells) used to aggregate and join spatial
  data consistently.
- **[pyCensus](https://github.com/CityScope/pyCensus)** — common-schema loaders for
  national census/population sources, keyed to a `geohierarchy.GeoHierarchy`.
- **[pyGTFSHandler](https://github.com/CityScope/pyGTFSHandler)** — GTFS transit feed
  parsing, giving stop locations, frequencies, and schedule/reliability data.
- **[UrbanAccessAnalyzer](https://github.com/CityScope/UrbanAccessAnalyzer)** —
  street-network routing and walk-distance/walk-time accessibility analysis.

Combining these, `transitLOS` produces a single **0-1 transit accessibility score** per
location/population unit, based on: (1) the quality of nearby transit stops (mode/speed,
frequency, reliability) and (2) the walking accessibility of those stops from the street
network. It also renders the results as an interactive MapLibre map (`transitlos.map`)
with hexagon/circle/census layers, a stats panel (distribution, regression, ANOVA,
place-rank), and a what-if scenario editor.

The scoring formulas and their default constants are in `src/transitlos/scoring/` (`defaults.py`); see [docs/guide/package-layout.md](docs/guide/package-layout.md) for the package layout.

## Processes

**** (`transitlos.scoring`) is the default process: scores are fitted per place from the transit stops, the street network and the census, and the map lets a reader change the curves.

## Install

```bash
uv sync
```

During development this package depends on `geohierarchy`, `pyCensus`, `pyGTFSHandler`,
and `UrbanAccessAnalyzer` as local editable path dependencies (see
`[tool.uv.sources]` in `pyproject.toml`) — check those repos out as sibling directories.
Once all four are published, `transitLOS` can instead depend on their git URLs directly.

## Usage

See `examples/transit_level_of_service.ipynb` for computing a transit LOS
score for a real area, and `examples/transit_equity.ipynb` for the
equity/demographic breakdown of accessibility results.

## Tests

```bash
uv run pytest
```

## Structure

- `src/transitlos/` — scoring pipeline (`scoring/`) and map rendering (`map/`).
- `examples/` — runnable notebooks.
- `tests/` — unit tests.

## Use as a library

transitlos never writes into the current working directory. `prepare_street_network(aoi, cache_dir=...)` /
`level_of_service(..., cache_dir=...)` persist the simplified street network only when `cache_dir` is given
(`None` = no caching). `transitlos.cache.get_cache_dir(namespace, cache_dir=None)` resolves a cache folder:
explicit argument, else `<cache root>/transitlos/<namespace>`. The cache root is shared by all the packages (pycensus, pyGTFSHandler, urbanaccessanalyzer): `geohierarchy.set_cache_root(path)`, else `$PTLOS_CACHE_DIR`, else `<tempdir>/ptlos-cache`. `transitlos.cache.set_cache_dir(path)` or `$TRANSITLOS_CACHE_DIR` moves only this package (and `osm/`); a setting in the program beats the variables.

```python
from transitlos.access.street_network import prepare_street_network
net = prepare_street_network(aoi, cache_dir="/data/my_project/cache/streets", pbf_path="region.osm.pbf")
```

OSM street extracts (`.osm.pbf`) use the `osm` namespace (`transitlos.cache.get_osm_dir()`); when `pbf_path` is omitted the extract is downloaded there.


## Statistics for studies

`transitlos.stats` (built on `pycensus.stats`; `pip install ".[stats]"`): `share_skill` (R2, skill and calibration of predicted transit shares by service class, also where transit is small), `stability` (are fitted curves the same from different starts, places and data sizes), `service_features` (stop-list summaries per cell and unit). `transitlos.stats.share_models` benchmarks the curves with held-out boosting of the transit share (`".[stats-boosting]"`). See `examples/statistics.ipynb`.

## Scoring

`transitlos.scoring` recomputes the scores after processing, with other parameters, curve shapes or aggregation, on the server or in the browser: see [docs/guide/scoring.md](docs/guide/scoring.md).

## Large files

A pre-commit hook (`tools/check_large_files.py`, installed with `python3 tools/check_large_files.py --install`) refuses a commit with a file over 10 MB once: run the same commit again to keep it. Files over 49 MB are never committed.

## Local files

This repository is public. API keys (`api_keys.json`, `.env`), notes about a particular machine or its processes (hosting, uploads,
local paths) and upload scripts are never committed: keep notes as `*.local.md` or under `local/`, which `.gitignore` excludes.

Licence: [EUPL-1.2](LICENSE)
