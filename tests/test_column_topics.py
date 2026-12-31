"""One box per column selector: the topics are tabs of its dropdown."""
import pytest
from fancymaps.basemap.maplibre import _custom_select_js

from transitlos.map.col_select import COLUMN_TYPE_JS


def test_topics_are_tabs_of_the_list():
    sync = pytest.importorskip("playwright.sync_api")
    values = ["level_of_service"] + [f"a{i}_share" for i in range(6)] + [f"a{i}_density" for i in range(6)]
    options = "".join(f'<option value="{v}">{v}</option>' for v in values)
    page = f'<body><select id="colorBySelect">{options}</select>{_custom_select_js()}<script>{COLUMN_TYPE_JS}</script></body>'
    with sync.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except sync.Error:
            pytest.skip("no browser")
        pg = browser.new_page()
        pg.set_content(page)
        shown = "[...document.querySelectorAll('.__csel-item')].filter(e => e.style.display !== 'none').map(e => e.textContent)"
        pg.click(".__csel-btn")
        assert pg.locator(".__csel-tab").all_inner_texts() == ["Share", "Density", "Score"]
        assert pg.evaluate(shown) == ["level_of_service"]
        pg.click(".__csel-tab >> text=Density")
        assert len(pg.evaluate(shown)) == 6
        pg.fill(".__csel-filter", "a1_")
        assert pg.evaluate(shown) == ["a1_share", "a1_density"]
        pg.fill(".__csel-filter", "")
        pg.click(".__csel-item >> text=a2_density")
        assert pg.evaluate("document.getElementById('colorBySelect').value") == "a2_density"
        assert pg.locator("select").count() == 1
        browser.close()
