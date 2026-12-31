"""score_money.js: the currency of a column and the conversion."""
import json
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
JS = Path(__file__).parents[1] / "src" / "transitlos" / "web" / "frontend" / "score_money.js"
RATES = json.loads(JS.read_text(encoding="utf-8").split("/*RATES*/")[1].split("/*END*/")[0])


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except sync_api.Error:
            pytest.skip("no chromium")
        yield b
        b.close()


def page(browser, currency: str):
    p = browser.new_page()
    p.set_content("<p></p>")
    p.evaluate(f"window.NATION_CFG = {{currency: {json.dumps(currency)}}}")
    p.add_script_tag(content=JS.read_text(encoding="utf-8"))
    return p.evaluate


def test_each_figure_is_converted_from_its_own_currency(browser):
    run = page(browser, "EUR")
    assert run("__money.currency") == "EUR"
    assert run("__columnText('incomePerCapitaMean', 22050)") == "€22.1k"
    assert run("__money.convert(1000, 'USD')") == pytest.approx(1000 * RATES["EUR"])
    run("__money.setCurrency('USD')")
    assert run("__money.convert(1000, 'EUR')") == pytest.approx(1000 / RATES["EUR"])
    assert run("__columnText('statcan_medianHouseholdIncome', 139811)") == "$100k"
    assert run("__money.fmt(2500000)") == "$2.5M"


def test_shares_and_counts_are_not_money(browser):
    run = page(browser, "USD")
    for name in ("acs5_rentBurdened", "acs5_incomeGini", "acs5_incomeHouseholds10kTo25k", "ine_incomeSourceSalaryShare", "ine_incomeP80P20Ratio", "ushs_rent_burden_median", "population", "renter_households_share"):
        assert run(f"__money.columnCurrency('{name}')") is None, name
    for name, code in (("medianHouseholdIncome", "USD"), ("ine_serpavi_rent_m2_median_vc_2024", "EUR"), ("acs5_homeValueMedian", "USD"), ("cbs_employeesMedianAnnualWage", "ILS"), ("destatis_rentPerM2Mean", "EUR")):
        assert run(f"__money.columnCurrency('{name}')") == code, name
