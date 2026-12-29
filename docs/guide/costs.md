# Transit costs (`transitlos.costs`)

Building, stations, vehicles, infrastructure maintenance and operation of **bus, BRT, tram, metro and regional rail**, by alignment (underground, overground, bridge, mixed traffic) and country. Sources and the status of every number: [Sources](costs-sources.md).

```python
from transitlos.costs import construction_cost, annual_cost, operating_cost

construction_cost("metro", "underground", length_km=10, stations=9, country="ES")
# {'line_musd': 1054, 'stations_musd': 316, 'total_musd': 1370, 'per_km_musd': 137}

annual_cost("tram", "overground", length_km=10, stations=18, vehicles=12, vehicle_hours=12 * 12 * 365, country="ES")
operating_cost("bus", vehicle_hours=100_000, vehicle_km=1_800_000, country="MX")
```

## Country cost levels

Construction cost follows what each country's own projects cost for the same structure (Transit Costs Project data), **not its price level**: Spain builds far cheaper than the US. Million USD 2023 (PPP) per km, and per station.

| Country | Factor | Metro underground | Metro elevated | Tram own right of way | BRT separated | Metro station | Price level |
|---|---|---|---|---|---|---|---|
| United States | 2.66 | 769 | 228 | 186 | 21.3 | 256 | 1.00 |
| Canada | 1.16 | 334 | 99 | 81 | 9.3 | 111 | 0.84 |
| Mexico | 1.11 | 321 | 95 | 77 | 8.9 | 107 | 0.55 |
| Chile | 0.56 | 161 | 48 | 39 | 4.5 | 54 | 0.52 |
| Spain | 0.36 | 105 | 31 | 25 | 2.9 | 35 | 0.60 |
| Germany | 0.77 | 223 | 66 | 54 | 6.2 | 74 | 0.76 |
| Israel | 0.73 | 211 | 62 | 51 | 5.8 | 70 | 0.94 |
| Taiwan | 1.34 | 386 | 114 | 93 | 10.7 | 129 | 1.00 |
| Andorra | 0.54 | 155 | 46 | 37 | 4.3 | 52 | 0.65 |

Taiwan has no World Bank price level (1 is used); Andorra has no projects and takes the mean of Spain and France.

## What is in it

| Function | Gives |
|---|---|
| `unit_cost_per_km`, `station_unit_cost`, `construction_cost` | Cost of the line and its stations |
| `vehicle_cost` | Purchase price of buses, trams, metro and rail cars |
| `infrastructure_maintenance` | Annual maintenance of track, structures and stations |
| `operating_cost` | Annual operating cost: hours, km and a fixed cost per operator (fitted on the US National Transit Database), scaled by price level |
| `service_hours_per_day` | Hours a vehicle works per day |
| `annual_cost` | All of it per year, with construction and vehicles spread evenly over their lives (no interest) |

Rebuild the tables with `python tools/derive_transit_costs.py` (downloads the public data through `pycensus.transport.transitcosts`, which also serves other studies: construction cost tables of the Transit Costs Project, US operating costs by mode, price level and income by country, in `pycensus.economy`).

## Network costs, the ranking and the editor

* **Network** (`transitlos.costs.network`): per area and mode, the vehicle km offered per year and three measures: **operating** (operation plus maintenance per year), **construction** (what it costs to build what exists, once: infrastructure, stations, vehicles) and **annual value** (construction spread over the life of each asset plus operating). Each one in **real** money (market USD of the region), **price adjusted** (PPP USD) and **income adjusted** (mean yearly incomes of the region). Regions are states or provinces, never smaller; without a regional table (`data/region_income.json`) the country values apply. For maps of several countries every place uses its own country's prices and income.
* **From a feed**: `transitlos.transit.service_modes.service_by_mode` gives vehicle km, hours, route km and stops per mode; `transitlos.transit.area_service.compute_vehicle_km(..., country=, pbf=)` writes `results/network_costs.json`. The alignment of the routes (underground, bridge, at grade) is not in GTFS: with an OpenStreetMap extract (`pbf`), `transitlos.transit.track_alignment` takes it from the tracks that lie along the lines (`pygeofeatures.transport.railways.worldwide.osm`), for the line and for the stations; where the tracks follow less than half of a mode's lines, and without an extract, `params.DEFAULT_ALIGNMENT` is assumed per mode.
* **A whole country**: `transitlos.country.network_costs.compute(spec, pbf)` measures every municipality once, from all feeds together, each on its own day (a line, track or station that two feeds share counts once). Trains, metros and trams are put on the tracks of
  OpenStreetMap, which give their route km and vehicle km too: a feed without route shapes would draw straight lines beside the real ones. The underground, bridge and at-grade shares are those of each city of more than `CITY_PEOPLE` (50,000) people, and of the rest of each
  unit without those cities. `add_to_map(spec, out)` writes the figures into the ranking and the top bar (every larger area is the sum of its municipalities); `country.build` does it when the table exists. Prices are national unless the country has regional ones.
* **Ranking tab**: *Mode*, *Offer / cost*, *Money* and *Per* (total, 1,000 population or any count column) set the column that shows the offer or cost; *Rank by* orders the list by level of service, population, that column, transit share or any census column, so the places with the most value per resident can be compared with their level of service.
* **Editor**: deleting or adding a line and changing headway, speed, mode or stops shows the change in operating cost, construction and annual value (`web/<city>/costs_rates.json`, written by `transitlos.costs.network.client_rates`).
