"""Transit costs: the model follows the derived tables and the order of the costs is the right one."""
import pytest

from transitlos.costs import (
    annual_cost,
    construction_cost,
    country_factor,
    infrastructure_maintenance,
    operating_cost,
    service_hours_per_day,
    station_unit_cost,
    unit_cost_per_km,
    vehicle_cost,
)


def test_structure_order():
    c = {a: unit_cost_per_km("metro", a, "US") for a in ("underground", "bridge", "overground")}
    assert c["underground"] > c["bridge"] and c["underground"] > c["overground"]
    assert unit_cost_per_km("tram", "mixed", "US") < unit_cost_per_km("tram", "overground", "US")


def test_efficient_countries_build_cheaper_than_the_us_at_any_price_level():
    assert country_factor("ES") < 0.5 * country_factor("US")
    assert unit_cost_per_km("metro", "underground", "ES") < 0.25 * unit_cost_per_km("metro", "underground", "US")


def test_brt_rises_with_separation():
    costs = [unit_cost_per_km("brt", "overground", "US", s) for s in ("mixed", "lane", "separated", "busway")]
    assert costs == sorted(costs)


def test_totals_add_up():
    c = construction_cost("metro", "underground", 10, 9, "DE")
    assert c["total_musd"] == pytest.approx(c["line_musd"] + c["stations_musd"])
    assert c["line_musd"] == pytest.approx(10 * unit_cost_per_km("metro", "underground", "DE"))
    assert c["stations_musd"] == pytest.approx(9 * station_unit_cost("metro", "underground", "DE"))


def test_andorra_has_no_projects_and_takes_its_neighbours():
    assert country_factor("AD") == pytest.approx((country_factor("ES") + country_factor("FR")) / 2)
    assert country_factor("ZZ") == 1.0


def test_operation_and_maintenance():
    assert operating_cost("bus", 1000, 18000, "US") > 0
    assert operating_cost("metro", 1000, 0, "US", fixed=False) < operating_cost("metro", 1000, 0, "US", fixed=True)
    assert infrastructure_maintenance("metro", "underground", 1, "US") > infrastructure_maintenance("metro", "overground", 1, "US")
    assert 5 < service_hours_per_day("bus") < 20


def test_annual_cost_has_every_part():
    a = annual_cost("tram", "overground", 10, 18, 12, 12 * 12 * 365, country="ES")
    assert a["total"] == pytest.approx(sum(v for k, v in a.items() if k != "total"))
    assert vehicle_cost("bus", "electric", 2) == pytest.approx(1.8)


def test_wrong_inputs_are_refused():
    with pytest.raises(ValueError):
        unit_cost_per_km("monorail", "underground")


def test_network_costs_money_bases():
    from transitlos.costs.network import ModeService, network_costs
    from transitlos.costs import price_level
    o = network_costs({"bus": ModeService(5e6, 3e5, 400, 900), "metro": ModeService(4e6, 1.5e5, 60, 50)}, "ES", "", 1.2e6)
    a = o["all"]
    assert a["offer"] == pytest.approx(9e6)
    for k in ("operating", "construction", "annual"):
        assert a[k]["real"] == pytest.approx(a[k]["price"] * price_level("ES"))      # market money = PPP money x price level
        assert a[k]["real"] == pytest.approx(o["bus"][k]["real"] + o["metro"][k]["real"])
        assert a[k]["income"] > 0
    assert a["annual"]["price"] < a["construction"]["price"]                        # spread over the lives
    assert a["per_1000"]["offer"] == pytest.approx(9e6 / 1.2e6 * 1000)


def test_client_rates_cover_every_mode():
    from transitlos.costs.network import client_rates
    r = client_rates("ES")
    assert set(r["modes"]) == {"bus", "brt", "tram", "metro", "rail"}
    assert r["modes"]["metro"]["build_km"] > r["modes"]["tram"]["build_km"] > 0
    assert r["modes"]["bus"]["op_hour"] > 0 and r["mean_income"] > 0


def test_goals_default_and_override():
    from transitlos import goals

    assert goals.default_goals() == [15, 30, 45, 55, 65]
    goals.set_goals([10, 25, 40, 50, 60])
    try:
        assert goals.default_goals() == [10, 25, 40, 50, 60]
        assert '"goal": 60' in goals.classes_json()
        with pytest.raises(ValueError):
            goals.set_goals([1, 2, 3])
    finally:
        goals.set_goals(None)
    assert goals.default_goals() == [15, 30, 45, 55, 65]


def test_goals_state_shares_and_headway():
    from transitlos import goals

    assert goals.default_shares() == [5, 7, 10, 14, 18]
    assert goals.DEFAULT_HEADWAY_X == 0.5
    t = goals.state_script()
    assert "window.__goals" in t and '"share": 18' in t
