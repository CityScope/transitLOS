"""The address search looks in the study area first and then in its country, never elsewhere."""
import json

import pytest

from transitlos.map.scope_panel import address_js
from transitlos.map.build.city_map_steps import _country_code


def test_bbox_and_country_are_in_the_script():
    js = address_js(15, "f", "i", "m", "es", [-2.5, 43.0, -1.5, 43.6])
    assert "DEF_BBOX = [-2.5, 43.0, -1.5, 43.6]" in js and "DEF_COUNTRY = 'es'" in js
    assert "bounded=1" in js and "countrycodes=" in js


def test_country_codes():
    assert _country_code("ESP") == "es" and _country_code("US") == "us" and _country_code("CHN") == "cn" and _country_code(None) == ""


def test_script_parses():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"chromium is not available: {e}")
        assert browser.new_page().evaluate("(c) => { new Function(c); return true; }", address_js(15, "f", "i", "m", "es", [0, 1, 2, 3]))
        browser.close()
