# Package layout

transitLOS is organised by topic. Every module lives in the package of the thing it does; there is one process: the cells and their stations are computed once, then the score is applied (and can be changed or fitted afterwards).

| Package | Topic | Modules |
|---|---|---|
| `transitlos.transit` | The transit service: GTFS feeds to stops and station profiles | `stops` (feed to stop table), `stop_table` (one row per stop), `profiles` (up to P mode / headway / speed combinations per station), `retime` (change route headways), `feed_select` (feeds that serve an area), `day_check` (typical day of a feed), `service_modes`, `vehicle_km`, `direction_subset` (best stop score per direction) |
| `transitlos.access` | Reaching the stations: street network, cells and their stations | `street_network`, `cells` (stations of every H3 cell), `land_cells` (which hexagons count and their longest straight line to a street), `core` + `search_core.c` (compiled search), `chunks` (big areas piece by piece), `catchment` (who each stop serves), `city_net`, `level_of_service`, `distance_matrix`, `h3_resample`, `neighbourhood`, `population`, `grid_rules` |
| `transitlos.scoring` | Turning service and walking into a score | the formulas (`mrc`, `speed`, `frequency`, `walk_access`, `stop_score`, `accessibility_score`), `defaults` (default parameters), `params` (the parameter object `ScoreParams`, curves, numpy functions), `shapes` and `curve_specs` (curve families), `xp_scoring` and `backend` (GPU or CPU), `stop_scores` (apply to a table), `share_fit` (score to transit share) |
| `transitlos.fit` | Fitting the score to observed transit use (needs torch; `docs/guide/fitting.md`) | `evidence` (curves, bands, tests), `spatial` (errors of neighbours), `relation` (level of service to share), `national` (a country), `cities` and `cities_data` (several cities), `invented` (invented curves to judge the fit) |
| `transitlos.scenarios` | What changes if service or goals change | `headway` (scenarios in numpy), `pack` (stop profiles of the scenarios), `goals` (level-of-service goals by degree of urbanization) |
| `transitlos.stats` | Statistics on top of the scores | `correlation`, `potential`, `share_skill`, `stability`, `service_features`, `equity`, `share_models` |
| `transitlos.web` | The files and scripts of the browser page | `export`, `page_data`, `rank_pack`, `custom_pack`, `frontend/` (the JavaScript that rescored the page in the browser) |
| `transitlos.map` | The map itself (tiles, panels, popups) | see the module list in the API reference |
| `transitlos.country` | A nation-wide map of any country, one unit at a time | `spec` (`CountrySpec`: the description of the country), `run`, `tables`, `columns`, `chunks`, `sample`, `ranking`, `share_points`, `lines`, `editor`, `packs`, `page`, `build` |
| `transitlos.costs` | Transit costs | `model`, `network`, `params` |
| `transitlos.cache`, `transitlos.api` | Cache folder and the short public API | |

## Where things were

| Old | New |
|---|---|
| `transitlos..<module>` | the package of its topic (table above); `scoring.scoring` is `scoring.params` |
| `transitlos.stops`, `stop_table`, `day_check`, `service_modes`, `vehicle_km` | `transitlos.transit` |
| `transitlos.network` | `transitlos.access.street_network` |
| `transitlos.level_of_service`, `population`, `neighbourhood`, `h3_resample`, `grid_rules` | `transitlos.access` |
| `transitlos.stop_scores` | `transitlos.scoring.stop_scores` |
| `transitlos.goals` | `transitlos.scenarios.goals` |
| `transitlos.equity` | `transitlos.stats.equity` |
| `transitlos.scoring.parameters` | `transitlos.scoring.defaults` |
| `transitlos.scoring.distance_matrix` | `transitlos.access.distance_matrix` |
| `transitlos.scoring.direction_subset` | `transitlos.transit.direction_subset` |
| `transitlos.scoring.share_models` | `transitlos.stats.share_models` |
| `transitlos..frontend` | `transitlos.web.frontend` |

`transitlos.scoring` imports `Curve`, `ScoreParams` and `DEFAULT` on first use, so the pure formulas still need only the standard library.

## Cache

Nothing is written into the working folder. Order of the cache folder: argument `cache_dir`; `transitlos.cache.set_cache_dir(path)`; `$TRANSITLOS_CACHE_DIR`; `geohierarchy.set_cache_root(path)`; `$GEOHIERARCHY_CACHE_ROOT`; `<temporary folder>/geohierarchy-cache`. OpenStreetMap extracts go into its `osm` folder (`transitlos.cache.get_osm_dir()`).
