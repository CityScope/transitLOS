# Contributing to transitLOS

## 1. What goes here

| In | Out |
|---|---|
| transit service, stations per cell, scores, fits, scenarios, costs, statistics, map pages, country maps | feed reading (pyGTFSHandler), street routing (UrbanAccessAnalyzer), census loaders (pyCensus), generic maps (fancymaps), resampling (geohierarchy), code for one study or place |

```
geohierarchy < pygeofeatures | fancymaps < pyCensus | pyGTFSHandler < UrbanAccessAnalyzer < transitLOS < TransitLOSStudies
```
* Never import upward or sideways.
* Shared code goes in the lowest layer that needs it; search the lower layers before writing it.
* Check `pyproject.toml` before adding a dependency.

## 2. Structure

| Folder or file | What |
|---|---|
| `src/transitlos/transit/` | feeds to stops and station profiles |
| `access/` | streets, cells and their stations (`search_core.c`) |
| `scoring/` | formulas, parameters, curves |
| `fit/` | fits to observed transit share (torch) |
| `scenarios/` | headway changes and goals |
| `stats/` | statistics of scores |
| `costs/` | costs and `data/*.json` |
| `country/` | nation-wide maps |
| `web/`, `web/frontend/` | browser data and scripts |
| `map/` | map build (`build/`), `js/`, `templates/`, `route_editor/` |
| `i18n/texts.csv` | every page text |
| `api.py`, `cache.py` | public API, cache |
| `tests/` | pytest |
| `examples/` | notebooks (default area: Cambridge, MA); git keeps them without outputs |
| `docs/` | guides, theory, `gen_api.py` (API pages) |
| `tools/check_large_files.py` | large-file check |
| `tools/docs_outputs.py` | outputs of the notebooks and result pages, kept in the release `docs-outputs` |
| `.github/workflows/` | `docs.yml` (Pages from `main`), `large_files.yml` |

Modules per package: [docs/guide/package-layout.md](docs/guide/package-layout.md).

## 3. Set up and test

```bash
uv sync --extra stats
uv run pytest
uv run --with quickjs --with playwright pytest   # also the browser-code tests
uv run --no-project --with-requirements docs/requirements.txt mkdocs build --strict
python3 tools/check_large_files.py --untracked   # over 10 MB refused once, over 49 MB always
python3 tools/check_large_files.py --install     # as git pre-commit hook
```

* Tests needing `torch`, `playwright` or `quickjs` are skipped without them: check the skip list.
* A sibling checkout: `uv pip install -e <path>`, then `uv run --no-sync`.

## 4. Standards

### Only in this package

- Order inside the package: `transit`, `access`, `scoring` < `fit`, `scenarios`, `stats`, `costs` < `map`, `web` < `country`. Some old imports go the other way: add none.
- `scoring` formulas, `access/search_core.c` and `web/frontend/score.js` must give the same numbers.
- A browser script has one subject and shares through `window.__name`, documented in its first lines. Texts only through `i18n/texts.csv`.
- Fit curves come from data; no rule or literature value is forced. Compare each fit with the literature score.

<!-- shared standards: the same text in every repository -->

### Organising modules

- One folder per topic, one purpose per file. A name says what is inside: `h3_convolution.py`, not `helpers2.py`.
- Folders inside a package are layers too: general modules never import the specific ones, and no two modules import each other.
- `__init__.py` is the facade: a docstring that lists the modules, the public imports and `__all__`. No logic.
- Public functions first in the file, private helpers (`_name`) next to the function that uses them. Another module never imports a `_name`: make it public or move it.
- Keep apart: reading and downloading, computing, drawing, writing. Computing functions take tables and return tables.
- Country, city or source differences are data (a schema, a table, a settings object), not `if country == ...` in general code.
- A file near 1,000 lines becomes a folder with one file per topic and the same public names.
- New module: code file, its line in the facade, its test file, its docs. Then its row in *Structure* above.

### Code

| Topic | Practice |
|---|---|
| Size | files under about 1,000 lines, functions under about 100; a function does one thing |
| Names | full words in `snake_case`, classes in `CamelCase`, constants in `UPPER_CASE`; the unit at the end: `radius_m`, `headway_min`, `area_km2` |
| Types | on every argument and return value |
| Arguments | explicit, with safe defaults; more than about 6: a dataclass; never a mutable default |
| State | no global that changes; no environment variable, file or network read at import |
| Errors | fail early with a message that names the value and what was expected; never `except: pass`; catch only the error you expect |
| Missing data | absent or null, never 0 and never invented |
| Tables | Polars first, lazy or by columns; pandas only where a library needs it (GeoDataFrames); no Python loop over rows |
| Geometry | the coordinate system is explicit; distances and areas in a metric one, never in degrees |
| Buffers on cells | convolution on H3 (`geohierarchy.h3_convolution`), not geometric buffers |
| Speed | measure before optimising; GPU and compiled code optional, with a CPU path that gives the same numbers |
| Memory | process by chunks; write a table to a temporary name and rename it, so an interrupted run leaves no broken file |
| Randomness | a fixed seed as an argument |
| Messages | `logging` or `warnings` in library code; `print` only in scripts |
| Reuse | search this package and the ones below first; one implementation of each thing |
| Refactors | same results before and after; change every caller, leave no alias, wrapper or commented-out code |
| Paths and cache | `pathlib`; cache folder from an argument, an environment variable or a temporary folder; nothing hard-coded |
| Web | at least 0.5 s between calls, cached, with retries; stop when a site refuses |
| Dependencies | in `pyproject.toml`, heavy or rare ones as an extra imported inside the function; `uv.lock` updated |

Check: `uvx ruff check --select E9,F <changed files>` gives no new error.

### Docstrings and comments

Every module, class and public function has a Google docstring; private ones, one line.

```python
def walk_time(distance_m: float, speed_kmh: float = 5.0) -> float:
    """Minutes to walk a distance.

    Args:
        distance_m: Distance along the street, in metres.
        speed_kmh: Walking speed, in km/h.

    Returns:
        Time in minutes.

    Raises:
        ValueError: ``speed_kmh`` is not positive.
    """
    if speed_kmh <= 0:
        raise ValueError(f"speed_kmh must be positive, got {speed_kmh}")
    return 60 * distance_m / (1000 * speed_kmh)
```

- First line: what it does, in one sentence. Then only what the name and the types do not say: units, columns of a table, files written, a method's reference.
- For tables: the required columns and the ones returned.
- Comments give the reason for something unexpected. No dates, authors, history, or repetition of the code.

### Files

| Kind | Where |
|---|---|
| code, docs, small settings, small test data | tracked |
| downloads | the cache, never the repository |
| results, maps, figures, logs | untracked output folders |
| keys, passwords, server names, local paths | never, not even in a notebook output |
| private notes | `*.local.md`, ignored by git |

UTF-8, LF line ends, lower-case names without spaces. Over 10 MB a commit is refused once, over 49 MB always.

### Documentation

Markdown in `docs/`, built with Material for MkDocs.

| Page | Content |
|---|---|
| `README.md` | one line of purpose, install, table of Colab examples, link to the docs |
| `docs/index.md` | what the package is for, where to start |
| `docs/getting-started/` | installation, first result in a few lines |
| `docs/guide/` | how to do one thing per page, with code that runs |
| `docs/theory/` | formulas, meaning of each symbol, assumptions, defaults, references (`references.md`) |
| API reference | written by `docs/gen_api.py` from the docstrings; never by hand |
| `examples/*.ipynb` | Colab badge, install cell, **Area**, **Parameters**, one short text per step with its table or plot, map, download; runs by default in Cambridge, Massachusetts; run it before the upload of its outputs |

Git keeps the notebooks without outputs; the outputs and result pages are in the release `docs-outputs`, which the docs are built from.

```bash
uv tool install nbstripout && nbstripout --install   # once per clone: outputs stay on your disk, not in git
python3 tools/docs_outputs.py fetch                  # outputs of the release, to build the docs
python3 tools/docs_outputs.py upload                 # after running a notebook (needs `gh auth login`), before the push
```

A new page goes in `nav` of `mkdocs.yml`.

- Plain words, short sentences, tables, one idea per line. What it does now, not how it came to be. No praise, no repetition.
- A change of behaviour, argument or column changes its docs in the same pull request.
- Every link, path and command in the docs has been tried. `mkdocs build --strict` passes without warnings.

### Tests

- One `tests/test_<module>.py` per module, on small synthetic data whose right answer you can work out by hand.
- No network and no untracked file. A test that needs the network is marked and skipped by default.
- A bug fix comes with the test that failed before it. Test the edges: empty table, one row, nulls, border of the area.
- Slow tests are split so that they can run in parallel. A skipped test says why.

### Git

- Branch from `main`, one subject per pull request, a title that says what changes for the user.
- Do not mix a refactor with a change of results.

<!-- end of the shared standards -->

## 5. How to add things

### A curve or score term

1. Formula in `scoring/` (`mrc.py`, `speed.py`, `frequency.py`, `walk_access.py`, `stop_score.py`); defaults in `defaults.py`, parameter in `params.py` (`ScoreParams`).
2. A curve family: a `kind` in `scoring/curve_specs.py` (`_values`, module docstring) or a preset in `shapes.py`.
3. Same formula in `web/frontend/score.js` and, if it is used there, `access/search_core.c`.
4. Test in `tests/test_scoring.py` and `tests/test_score_js.py` (Python and browser agree).

```python
# curve_specs._values: 1 at spec["ref"], flat on the near side
if k == "mykind":
    return ...
```

### A fit test

* A test compares evidence with and without the effect, never a set threshold on the curve: see `base_test` and `surroundings` in `fit/evidence.py`.
* Run it inside `estimate`, report it in the result, check recovery with `fit/invented.py`.
* Test in `tests/test_fit_evidence.py`. Method: [docs/guide/fitting.md](docs/guide/fitting.md).

### A scenario kind
| Step | File |
|---|---|
| goals and classes | `scenarios/goals.py` |
| headway changes, costs (numpy) | `scenarios/headway.py` |
| one city | `scenarios/city.py` (`scenarios`) |
| a country | `country/scenarios.py`, `country/scenario_grid.py` |
| stored profiles | `scenarios/pack.py` |
| page | `web/frontend/scenarios.js`, `score_scenarios.js`, `national_scenarios.js` |

Test in `tests/test_city_scenarios.py`, `tests/test_country_scenarios.py` or `tests/test_scenario_grid.py`.

### A country in the cost tables

1. Add the ISO3 code to `COUNTRIES` in `tools/derive_transit_costs.py`.
2. `python tools/derive_transit_costs.py` (network) rewrites `costs/data/*.json`; do not edit them by hand.
3. Country without projects: `COUNTRY_ALIAS` in `costs/params.py`; vehicle prices: `VEHICLE_USD`.
4. Record the source in `docs/guide/costs-sources.md`; test in `tests/test_costs.py`.

### A country map

* Needs pyCensus loaders, GTFS feeds, OSM extracts. The study holds the `CountrySpec` and run scripts; general code goes in `country/`.

```python
from transitlos.country.spec import CountrySpec

NORWAY = CountrySpec(
    country="norway",                      # pyCensus key
    root=Path(__file__).resolve().parents[1],
    first_level={"U1": "Vest"},            # processing unit -> region
    season=("2026-09-01", "2026-12-01"),   # days searched for the usual weekday
    metric_crs=25833,
)
```


| Step (`transitlos.country`) | Module |
|---|---|
| streets, cells and stations per unit | `run` |
| unit tables, same columns at every level | `tables`, `columns` |
| statistics sample, ranking, transit share | `sample`, `ranking`, `share_model` |
| page (`build.build`; `build.finish` redoes its second half) | `build` |
| scenarios | `scenarios` (`compute`, `add_to_map`) |

* Study layout: `README.md`, `code/`, `run*.py`, `fit/` or `scoring/`, `tests/`, untracked `additional_data/` (feeds in `gtfs/`).
* Test on a tiny invented country (`tests/test_country_module.py`).

### A browser file

A file in `web/frontend/` reaches a page only if listed:
| Page | List |
|---|---|
| country map | `MODULES`, `SCORING`, `EDITOR`, `TABLE` in `country/page.py` (load order) |
| standalone viewer | `publish_frontend` in `web/export.py`, script tag in `viewer.html` |
| a study's page | the study's own copy list |

* `map/js/` is read by `map/build/js_files.py` (long scripts: ordered parts in `<name>.js.d/`). Code shared with other maps goes in fancymaps `frontend/shared/`.

### A text

1. Write it in English in the code.
2. `python -m transitlos.map.texts --add` (plus a folder for study page code).
3. Fill every language column of `i18n/texts.csv` (`same_as` for shared texts, `=` for names and units).
4. `tests/test_translations.py` passes; for a built page `python -m transitlos.map.translation_check <page>`.
Census column names are translated in pyCensus. Details: [docs/guide/translations.md](docs/guide/translations.md).

A new module gets an API page by itself; list it under a topic in `mkdocs.yml` (`extra.api`).

## 6. Checklist before a pull request

- [ ] Code is in the lowest layer that needs it; no duplicate.
- [ ] `uv run pytest` passes and a test covers the change.
- [ ] Docstrings and docs updated; strict docs build passes.
- [ ] Python, C and JavaScript scores agree.
- [ ] No missing translations.
- [ ] Pages opened in a browser, desktop and phone.
- [ ] A refactor gives the same results before and after.
- [ ] Large-file check passes; nothing private in `git status`.
