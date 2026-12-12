# Transit costs (`transitlos.costs`)

Building, stations, vehicles, infrastructure maintenance and operation of **bus, BRT, tram, metro and regional rail**, by alignment (underground, overground, bridge, mixed traffic) and country. Sources and the status of every number: [Sources](COSTS_SOURCES.md).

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
| `annual_cost` | All of it per year, with construction and vehicles spread over their lives at 5 % |

Rebuild the tables with `python tools/derive_transit_costs.py` (downloads the public data through `pycensus.transport.transitcosts`, which also serves other studies: construction cost tables of the Transit Costs Project, US operating costs by mode, price level and income by country, in `pycensus.economy`).

## Network costs, the ranking and the editor

* **Network** (`transitlos.costs.network`): per area and mode, the vehicle km offered per year and three measures: **operating** (operation plus maintenance per year), **construction** (what it costs to build what exists, once: infrastructure, stations, vehicles) and **annual value** (construction spread over the life of each asset plus operating). Each one in **real** money (market USD of the region), **price adjusted** (PPP USD) and **income adjusted** (mean yearly incomes of the region). Regions are states or provinces, never smaller; without a regional table (`data/region_income.json`) the country values apply. For maps of several countries every place uses its own country's prices and income.
* **From a feed**: `transitlos.service_modes.service_by_mode` gives vehicle km, hours, route km and stops per mode; `studytools.vehicle_km.compute_vehicle_km(..., country=)` writes `results/network_costs.json`. The alignment of the routes (underground, bridge, at grade) is not in GTFS: `params.DEFAULT_ALIGNMENT` is assumed per mode and can be set per place.
* **Ranking tab**: *Mode*, *Offer / cost*, *Money* and *Per* (total, 1,000 population or any count column) set the column that shows the offer or cost; *Rank by* orders the list by level of service, population, that column, transit share or any census column, so the places with the most value per resident can be compared with their level of service.
* **Editor**: deleting or adding a line and changing headway, speed, mode or stops shows the change in operating cost, construction and annual value (`flex_web/<city>/costs_rates.json`, written by `transitlos.costs.network.client_rates`).
