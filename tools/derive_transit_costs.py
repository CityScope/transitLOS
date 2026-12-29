"""Recompute `src/transitlos/costs/data/*.json` from the public sources (see docs/guide/costs-sources.md); needs network and pycensus.

    python tools/derive_transit_costs.py

The downloaders and the fits live in pycensus (`pycensus.transport.transitcosts`): the Transit Costs Project construction table (country factors, unit costs by
structure, cost per station), the US National Transit Database (operating cost by mode); the World Bank price level and income come from `pycensus.economy`. This script only writes what
transitlos needs from them next to the package, so that it runs without a network. The raw tables are never copied here.
"""
from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "transitlos" / "costs" / "data"
NTD_YEAR = 2023
COUNTRIES = ("USA", "CAN", "MEX", "CHL", "ESP", "DEU", "ISR", "AND", "FRA", "ITA", "GBR", "NLD", "PRT", "AUT", "BEL", "CHE", "SWE", "NOR", "DNK", "FIN", "IRL", "POL", "CZE",
             "HUN", "GRC", "ROU", "BGR", "HRV", "SVK", "SVN", "LTU", "LVA", "EST", "LUX", "MLT", "CYP", "TWN")


def main() -> None:
    """Write the four derived tables."""
    from pycensus.transport.transitcosts.regions.usa.ntd import operating_costs
    from pycensus.transport.transitcosts.worldwide.transit_costs_project import construction_costs
    from pycensus.economy.income.worldwide.world_bank import income
    from pycensus.economy.prices.worldwide.world_bank import price_level

    OUT.mkdir(parents=True, exist_ok=True)
    tables = {"construction": construction_costs, "operations_us": lambda: operating_costs(NTD_YEAR), "price_level": lambda: price_level(COUNTRIES),
              "income": lambda: {"country": income(COUNTRIES), "source": "World Bank NY.GNP.PCAP.PP.CD"}}
    for name, fn in tables.items():
        (OUT / f"{name}.json").write_text(json.dumps(fn(), indent=1, sort_keys=True))
        print("wrote", name)


if __name__ == "__main__":
    main()
