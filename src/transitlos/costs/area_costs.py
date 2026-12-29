"""The costs of a city's transit network by area and mode, written to ``<city>/results/network_costs.json`` for the Place-rank tab and the editor.

Per area (``metro``, ``core``, ``official``, ``municipality``) and mode (``bus``, ``brt``, ``tram``, ``metro``, ``rail`` and ``all``): the vehicle km offered per year
and the operating, construction and annual value in real money, price adjusted and income adjusted (``transitlos.costs.network``). ``rates`` holds what a page needs
to cost an edit (a line added or deleted, a headway changed). Prices and incomes are those of the region (state or province, never smaller) or the country.
A day of service becomes a year with ``YEAR_FACTOR`` (weekday-equivalents of a year; assumed: 255 weekdays plus 110 weekend days at 60 % of a weekday).
"""
from __future__ import annotations

from typing import Any

import json
from pathlib import Path
from typing import Dict, Optional

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union

YEAR_FACTOR = {"weekday": 255 + 110 * 0.6}
DEFAULT_YEAR_FACTOR = 365 * 0.7


def _finite(x: Any) -> Any:
    """Nested dicts and lists with NaN and infinite numbers replaced by null."""
    import math

    if isinstance(x, dict):
        return {k: _finite(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_finite(v) for v in x]
    return None if isinstance(x, float) and not math.isfinite(x) else x


def write_network_costs(city_dir: Union[str, Path], service: Dict[str, Dict[str, Dict[str, float]]], country: str, region: str = "", day_type: str = "weekday", alignments: Optional[Dict[str, dict]] = None) -> dict:
    """Write ``results/network_costs.json`` from the per-day service of each area and mode.

    Args:
        city_dir: City folder.
        service: ``{area: {mode: {"vehicle_km", "vehicle_hours", "route_km", "stops", "vehicles"}}}`` per day (``vehicles``: running at the busiest moment).
        country: ISO country code of the city.
        region: State or province of the city (the level of the income table); empty = the country.
        day_type: ``weekday``, ``saturday`` or ``sunday``: how many days of the year a day of this type stands for.
        alignments: ``{area: {mode: {"line", "stations", "basis"}}}``: where the tracks run (``transitlos.transit.track_alignment``); without it the usual mix of each mode.

    Returns:
        The written dictionary.
    """
    from .network import ModeService, client_rates, network_costs

    k = YEAR_FACTOR.get(day_type, DEFAULT_YEAR_FACTOR)
    out = {"country": country, "region": region, "year_factor": k, "unit": {"real": "million USD 2023, market exchange rate", "price": "million USD 2023, purchasing power parity",
                                                                              "income": "mean yearly incomes of the region", "offer": "vehicle km per year"},
           "rates": client_rates(country, region, (alignments or {}).get("metro")), "alignment": alignments or {}, "areas": {}}
    for area, modes in service.items():
        services = {m: ModeService(vehicle_km=v["vehicle_km"] * k, vehicle_hours=v["vehicle_hours"] * k, route_km=v["route_km"], stops=v["stops"], vehicles=v.get("vehicles"),
                                    alignment=(alignments or {}).get(area, {}).get(m, {}).get("line"), station_alignment=(alignments or {}).get(area, {}).get(m, {}).get("stations")) for m, v in modes.items()}
        if services:
            out["areas"][area] = network_costs(services, country, region)
    path = Path(city_dir) / "results" / "network_costs.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    out = _finite(out)   # NaN is not JSON: the page's parser rejects the whole file (a country without a table income gave `mean_income: NaN`)
    path.write_text(json.dumps(out, indent=1))
    return out
