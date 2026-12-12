# Transit costs: sources

The downloaders and the fits of the three public data sets live in pycensus (`pycensus.transport.transitcosts`: `worldwide.transit_costs_project`, `regions.usa.ntd`; price level and income by country are under `pycensus.economy` (`prices`, `income`)); `tools/derive_transit_costs.py` writes what transitlos needs from them. Every number of `transitlos.costs` has a **basis**: **derived** (computed from a published table by `tools/derive_transit_costs.py`, which downloads the table), **sourced** (read from a published figure) or **assumed** (an engineering judgement, to be replaced when a source is found). Money is 2023 US dollars at purchasing power parity.

## Used

| Id | What | Used for | Basis |
|---|---|---|---|
| `tcp-data` | Levy, A., Goldwyn, E., Ensari, E., Chitti, M. (2025). *Construction costs of urban rail projects worldwide* [data set]. NYU. [doi:10.58153/9wnjp-kez15](https://doi.org/10.58153/9wnjp-kez15). Transit Costs Project, Marron Institute. CC BY-NC 4.0: the raw table is not kept in this repository. | Cost per km of tunnel, elevated and at-grade line, cost per station, the **country cost factor** (observed cost level of a country's own projects for the same structure, not a price index: Spain comes out at about 0.4 of the world level, the US at about 2.7), regional rail ratio. 517 projects in 56 countries. | derived |
| `tcp-report` | [Transit Costs Project final report](https://transitcosts.com/transit-costs-study-final-report/) and [data page](https://transitcosts.com/new-data/) | Cross-check of the derived values (global weighted average about 240 million USD per km, US about 609) | sourced |
| `ntd` | US Federal Transit Administration, [National Transit Database](https://www.transit.dot.gov/ntd), report year 2023: [Operating Expenses by function (`dkxx-zjd6`)](https://data.transportation.gov/d/dkxx-zjd6) and [Service by mode and time period (`wwdp-t4re`)](https://data.transportation.gov/d/wwdp-t4re) on data.transportation.gov | Operating expense per vehicle hour and km by mode, the cost function (hours, km and a fixed cost per operator, fitted across the agencies of each mode), the split by function, facility maintenance per route km, revenue hours per vehicle per day, speed | derived |
| `wb-ppp` | World Bank, [PPP conversion factor (`PA.NUS.PPP`)](https://data.worldbank.org/indicator/PA.NUS.PPP) over the [official exchange rate (`PA.NUS.FCRF`)](https://data.worldbank.org/indicator/PA.NUS.FCRF), latest year of 2021-2023 | Price level of a country against the US, applied to operating and maintenance cost (labour). Not applied to construction: see below. | derived |
| `eno-bus` | Eno Center for Transportation and CALSTART, [Transit Bus Procurement Explorer](https://enotrans.org/transit-bus-procurement-explorer): median price of 1,627 US contracts 2015-2025 in 2023 dollars (diesel 591 thousand USD, CNG 657 thousand; a 60 ft articulated bus costs 60-80 % more) | Bus prices | sourced |
| `brookings-bus` | Brookings (2025), [*Paying less for public transit buses*](https://www.brookings.edu/wp-content/uploads/2025/09/Paying-Less-for-Public-Transit-Buses.pdf): electric bus 897 thousand USD | Electric bus price | sourced |
| `itdp-brt-guide` | ITDP, [BRT Planning Guide, costs](https://brtguide.itdp.org/branch/master/guide/why-brt/costs): BRT 5 to 20 million USD per km, rising with the separation of the right of way | BRT cost per km by separation level (the levels inside the range are assumed) | assumed within a sourced range |
| `wilbrink-2018` | Wilbrink, G.J. (2018), University of Twente graduation project on tram, light rail and metro maintenance costs: underground metro maintenance up to 80 % above the metro average | Maintenance factor of underground infrastructure | sourced (factor 1.8) |

## Assumed (no public table found)

These are in `transitlos/costs/params.py`, each with a comment:

* Vehicle prices of tram (3.8 million USD per car), metro car (2.8) and regional rail car (3.2): inflated purchase prices (a 2004 light rail purchase at 2.0 million USD per car, MIT 1.258J lecture notes) and judgement. **Low confidence; replace with procurement data.**
* Station cost of tram stops, BRT stations and bus stops; station cost of metro and rail above ground relative to underground; regional rail station at half a metro station.
* Tram in mixed traffic at half the at-grade cost; metro and rail at grade at 1.2 times (full segregation); busway civil works at half the rail civil works.
* Asset lives (tunnel 100 years, elevated 80, at grade 50, station 60, bus and BRT vehicle 14, tram 30, metro and rail 35; the FTA useful life benchmarks of the Transit Asset Management rule are the document to check these against) and the 5 % discount rate.
* Maintenance of a busway: 2 % of its construction cost per year.

## Limits to keep in mind

* **Construction costs follow the country's own projects, not its price level.** Price-level scaling would make Spain look like the US at a lower price; the observed costs say it builds the same structures several times cheaper. The country factor is shrunk towards the world level for countries with few projects (Mexico and Chile have two each, Andorra none: it takes the mean of Spain and France).
* The Transit Costs Project table covers urban rail (metro, light rail, regional rail); BRT and bus costs are not in it.
* **Operating cost** is a US cost function scaled by price level. Operating efficiency differs between countries as construction does, but no public table gives it; `operating_cost(..., efficiency=)` takes the operator's own factor.
* Maintenance per route km is the US facility maintenance expense per directional route km (it includes depots and stations); bus figures are not infrastructure maintenance and are not used.
* Costs are the cost of the works. Financing, land, insurance, operating subsidies and fares are not included (the Transit Costs Project excludes them too).
