# Combining services

**Best option, not sum.** Frequencies of different stops or patterns are not added at the cell. A cell takes the maximum over its stations and their patterns of stop score times walk factor (`access.core.recompute_cells_fast`, C `cell_value`).

**Lines at one station.** Stops within 150 m are one station. The departures of the lines that are kept are merged, then the headway is taken per direction and the better direction counts (`access.headway_core.HeadwayNet`, C `station_value`; `transit.retime.candidates`).

**Which lines to keep** (`transit.profiles`, `transit.retime.candidates`). Candidates cross three mode tiers (all, tram and rail, rail) with a minimum speed in steps of 5 km/h. Dropping slow lines can raise the speed more than it costs in frequency. Speed of a candidate is \(\sum\) distance / \(\sum\) time.

`transit.direction_subset` and `scoring.best_subset` keep only the best candidate. `scoring.best_subset` takes the per-route headways of pyGTFSHandler and combines them by harmonic sum, \(1/\sum_i 1/h_i\), per direction.

**Dominance and cap** (`access.core.select_profiles`, `access.cells.compute_cell_stops`). An option is dropped if another is at least as good in every attribute. A diverse subset is kept when there are too many. Both are safe only if the score is monotone: better mode, speed, headway and distance never lower it.

**Walking distance.** A multi-label shortest-path search on the street network (Dijkstra, one label per station) gives each cell its nearest useful stations. The cell radius (66 m, `access.core.Config.cell_radius_m`) is added.

**Surroundings** (`fit.evidence.with_around`, `fit.national.Model.cells`, `fit.cities.Areas.cells`). A trip also needs service at its other end:

\[ S_i = s_i + a\,\bar s_{\text{around }i} \]

\(\bar s\) is the people-weighted mean within a disk. The weight \(a\) (possibly 0) and the radius are estimated, see [Fitting](fitting.md).
