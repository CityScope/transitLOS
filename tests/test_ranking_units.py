"""The ranking tables and the area selector of a country without anything written for it."""
import gzip
import json

import pandas as pd
import pytest

from pycensus import levels
from transitlos.map import ranking_units as ru
from transitlos.map.ranking_tab import build_ranking_table
from transitlos.map.scope_panel import inject_scope_into_saved_html


def test_parents_by_code():
    assert ru.parents_by_code(["2807901", "0800102", "5006301"], ["28079", "08001"]) is None          # two of three: no hierarchy
    many = [f"28079{i:02d}" for i in range(40)]
    assert ru.parents_by_code([*many, "5006301"], ["28079"])["5006301"] == "50063"                    # a parent missing in the list
    assert ru.parents_by_code(["A1", "B2"], ["X"]) is None
    assert ru.parents_by_code([], ["X"]) is None


def country(tmp_path):
    """Two regions with one canton and two communes each; the section codes say nothing about their commune."""
    chunks = tmp_path / "stats_chunks"
    states, n = [], 0
    for s in ("Nord", "Sud"):
        (chunks / "section_data" / s).mkdir(parents=True)
        (chunks / "rank_cells").mkdir(exist_ok=True)
        places = [{"id": f"{s[0]}{i}", "name": f"{s} ville {i}", "c": 0} for i in (1, 2)]
        states.append({"key": s, "name": s, "counties": [{"id": "K" + s[0], "name": "Canton " + s}], "places": places})
        with gzip.open(chunks / f"{s}.json.gz", "wt") as fh:
            json.dump({"h3_cell": ["a", "b"], "level_of_service": [40.0, 20.0], "population": [100, 300], "county": [0, 0], "place": [0, 1]}, fh)
        sec = [f"{n + 7001}", f"{n + 9002}"]
        n += 1
        pd.DataFrame({"GEOID": sec, "population": [100, 300], "level_of_service": [40.0, 20.0]}).to_parquet(chunks / "section_data" / s / "section.geoparquet")
        pd.DataFrame({"population": [100, 200, 100], "u_section": [sec[0], sec[1], sec[1]], "u_place": [places[0]["id"], places[1]["id"], places[0]["id"]], "u_county": ["K" + s[0]] * 3}).to_parquet(
            chunks / "rank_cells" / f"{s}.parquet")
    (chunks / "index.json").write_text(json.dumps({"states": states}))
    return chunks


def test_sections_find_their_commune_from_the_cells(tmp_path):
    lv = json.load(open(build_ranking_table(str(country(tmp_path)), "luxembourg")))["levels"]
    assert [(r["muni"], r["prov"]) for r in lv["section"]] == [("N1", "KN"), ("N2", "KN"), ("S1", "KS"), ("S2", "KS")]
    assert lv["section"][1]["name"] == "Nord ville 2 - section 9002"
    assert all(r["prov"] in ("KN", "KS") for r in lv["place"]) and "cbsa" not in lv


@pytest.mark.skipif(not (levels.ROOT / "luxembourg").is_dir(), reason="country not installed")
def test_page_uses_the_names_of_the_country(tmp_path):
    country(tmp_path)
    page = tmp_path / "map.html"
    page.write_text('<html><body><div id="statsAreaBtnRow"></div></body></html>')
    inject_scope_into_saved_html(str(page), {"dir": "stats_chunks", "country": "LUX", "min_zoom": 5, "address_zoom": 6, "dev_min_zoom": 8})
    html = page.read_text()
    assert html.count('"county": "Canton"') == 2 and html.count('"place": "Commune"') == 2 and html.count('"nation_name": "Luxembourg"') == 1 and '"nation": "Luxembourg"' in html
    assert '"NOR"' in html and "United States" not in html and "Spain" not in html
