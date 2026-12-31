"""The steps of a nation-wide map on a made-up country unlike the first one: far north, ids that say nothing about their parents, no districts, own names of the levels."""
import dataclasses
import gzip
import json

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import pytest
import shapely

from transitlos.country import chunks, columns, page, ranking, sample, tables
from transitlos.country.spec import CountrySpec

LEVELS = ("landsdel", "fylke", "kommune", "krets")


def _box(i, j=0, w=0.2, h=0.2):
    return shapely.box(10 + i * w, 60 + j * h, 10 + (i + 1) * w, 60 + (j + 1) * h)


@pytest.fixture(scope="module")
def country(tmp_path_factory):
    """Two units side by side, each of one municipality of four sections; the tables of a unit also hold its neighbour (the margin)."""
    root = tmp_path_factory.mktemp("norway")
    (root / "data").mkdir()
    units = gpd.GeoDataFrame({"GEOID": ["U1", "U2"], "name": ["West", "East"]}, geometry=[_box(0), _box(1)], crs=4326)
    units.to_parquet(root / "data" / "unit_geometry.geoparquet")
    muni = gpd.GeoDataFrame({"GEOID": ["m-x", "m-y"], "name": ["Xvik", "Ydal"], "unit": ["U1", "U2"], "population": [0.0, 0.0], "level_of_service": 0.0}, geometry=[_box(0), _box(1)], crs=4326)
    sec = gpd.GeoDataFrame([{"GEOID": f"s{k}", "unit": "U1" if k < 4 else "U2", "municipality": "m-x" if k < 4 else "m-y", "population": 100.0 * (k + 1), "level_of_service": 0.0,
                             "geometry": _box(2 * (k // 4) + k % 2, k % 4 // 2, 0.1, 0.1)} for k in range(8)], crs=4326)
    everywhere = h3.LatLngPoly([(60, 10), (60, 10.4), (60.2, 10.4), (60.2, 10)])
    rng = np.random.default_rng(1)
    top = {r: sorted(h3.h3shape_to_cells(everywhere, r)) for r in (5, 7, 8, 9)}
    spec = CountrySpec(country="norway", root=root, first_level={"U1": "Vest", "U2": "Øst"}, season=("2026-09-01", "2026-12-01"), metric_crs=25833, levels=LEVELS)
    for code in ("U1", "U2"):
        d = spec.downloads(code)
        d.mkdir(parents=True)
        for r in (5, 7, 8, 9, 10, 11):
            c = top.get(r) or [h3.cell_to_center_child(x, r) for x in top[9]]
            pd.DataFrame({"h3_cell": c, "population": rng.uniform(1, 50, len(c)), "level_of_service": rng.uniform(0, 100, len(c))}).to_parquet(d / f"h3_res{r}.parquet")
        sec.to_parquet(d / "census_krets.parquet")
        muni.to_parquet(d / "census_kommune.parquet")
    return spec


def test_every_cell_and_area_belongs_to_one_unit(country):
    assert country.finished() == ["U1", "U2"]
    a, b = (set(tables.cells(country, c, 9)["h3_cell"]) for c in ("U1", "U2"))
    assert a and b and not a & b
    assert list(tables.census_frame(country, "U2", "krets")["GEOID"]) == ["s4", "s5", "s6", "s7"]


def test_coarse_levels_have_the_names_of_the_country(country):
    muni = pd.concat([tables.census_frame(country, c, "kommune").assign(population=10.0) for c in ("U1", "U2")])
    up = tables.upper_levels(country, ["U1", "U2"], gpd.GeoDataFrame(muni, crs=4326))
    assert list(up) == ["landsdel", "fylke"] and list(up["fylke"]["name"]) == ["West", "East"]
    assert set(up["landsdel"]["GEOID"]) == {"Vest", "Øst"}


def test_sample_keeps_the_people(country):
    whole = tables.cells(country, "U1", 9)["population"].sum()
    assert sample.unit_sample(country, "U1", per_stratum=20)["population"].sum() == pytest.approx(whole)


def test_scores_reach_every_level(country):
    f = country.unit("U1") / "scoring"
    f.mkdir()
    c = pd.read_parquet(country.downloads("U1") / "h3_res11.parquet")["h3_cell"].iloc[:-5]
    pd.DataFrame({"h3": c, "pop": 1.0, "los_fit": 40.0, "share_fit": 0.2}).to_parquet(f / "fit_cells_t.parquet")
    pd.DataFrame({"h3": c, "los": 30.0}).to_parquet(f / "scores_default.parquet")
    columns.apply_scores(country, "U1", "t")
    s = pd.read_parquet(country.downloads("U1") / "census_krets.parquet", columns=["level_of_service", "level_of_service_literature", "predicted_transit_share"])
    assert s["level_of_service"].tolist() == pytest.approx([40.0] * 8) and s["level_of_service_literature"].iloc[0] == pytest.approx(30.0) and s["predicted_transit_share"].iloc[0] == pytest.approx(0.2)
    assert (pd.read_parquet(country.downloads("U1") / "h3_res11.parquet")["level_of_service"].tail(5) == 0).all()      # nobody can walk to a station there


def test_ranking_of_the_country(country, tmp_path, monkeypatch):
    from transitlos.map.ranking_tab import build_ranking_table

    monkeypatch.setattr(chunks, "metro_map", lambda spec, codes, out: (out / "metro_map.json").write_text('{"muni": {}}'))
    cfg = chunks.build(country, ["U1", "U2"], tmp_path)
    assert cfg["country"] == "norway"
    d = tmp_path / "stats_chunks"
    places = {p["name"] for s in json.loads((d / "index.json").read_text())["states"] for p in s["places"]}
    assert places == {"Xvik", "Ydal"}
    build_ranking_table(str(d), "norway")
    f = d / "ranking.json"
    table = json.loads(f.read_text())
    assert {r["id"] for r in table["levels"]["section"]} == {f"s{k}" for k in range(8)} and not table["levels"].get("district")
    (d / "ranking_cols").mkdir(exist_ok=True)
    (d / "ranking_cols" / "columns.json").write_text(json.dumps({"columns": ["predicted_transit_share"]}))
    for level, rows in table["levels"].items():
        (d / "ranking_cols" / level).mkdir(exist_ok=True)
        with gzip.open(d / "ranking_cols" / level / "0.json.gz", "wt") as fh:
            json.dump([0.25] * len(rows), fh)
    people = pd.DataFrame({"unit": ["a"] * 4, "section": ["s0", "s1", "s2", "s3"], "pop": 100.0, "share": 0.3, "commute": False})
    ranking.add_shares(country, d, people, {"m-x"})
    rows = {level: {str(r["state"] if level == "state" else r["id"]): r for r in v} for level, v in json.loads(f.read_text())["levels"].items()}
    assert rows["place"]["m-x"]["transit_share"] == 0.3 and rows["place"]["m-x"]["missing"] == 1 and "transit_share" not in rows["place"]["m-y"]
    assert rows["county"]["U1"]["transit_share"] == 0.3 and rows["state"]["Vest"]["transit_share"] == 0.3
    assert "transit_share" not in rows["section"]["s0"]      # the value of a larger survey area is not given to its parts


def test_the_page_knows_the_levels(country):
    c = page.config(country)
    assert c["area"] == "web/norway/" and c["units"]["state"] == "landsdel" and c["units"]["metro"] == "kommune"
    assert page.config(dataclasses.replace(country, country="spain"))["currency"] == "EUR"


def test_dots_of_the_share_graph(country, tmp_path):
    from transitlos.country import share_points
    from transitlos.scoring import share_groups
    kinds = share_groups.main_class([0, 0, 0, 1], [10, 30, 25, 5], [30, 21, 30, 13], 3)
    assert kinds[:2].tolist() == [30, 13] and np.isnan(kinds[2])
    areas = pd.DataFrame({"unit": ["U2", "U1", "U1", "U1"], "share": [0.2, 0.1, np.nan, 0.3], "people": [50.0, 10, 10, 0], "converted": [True, False, False, False], "smod": [30, 11, 13, 13], "weight": [3.0, 1, 1, 1], "fit": [130.0, 0, 5, 5]})
    (tmp_path / country.web).mkdir(parents=True)
    assert share_points.write(country, tmp_path, areas, {"Fit": "fit"}, "Fylke") == 2   # no share or nobody living there: no dot
    d = json.loads((tmp_path / country.web / share_points.FILE).read_text(encoding="utf-8"))
    assert d["areas"] == {"share": [0.2, 0.1], "people": [50, 10], "weight": [1.5, 0.5], "converted": [1, 0], "los": {"Fit": [100.0, 0.0]}}
    unit, kind = d["by"]
    assert unit["name"] == "Fylke" and [unit["names"][i] for i in unit["of"]] == ["East", "West"]
    assert [kind["names"][i] for i in kind["of"]] == ["Urban centre", "Mostly uninhabited"] and len(kind["colors"]) == 2


def test_a_coarser_survey_fills_what_is_left():
    cells = pd.DataFrame({"unit": ["city", "none", "none", "none"], "section": ["s0", "s1", "s2", "s3"], "pop": [100.0, 100.0, 200.0, 50.0], "share": [0.3, None, None, None], "commute": False})
    muni = pd.Series(["A", "A", "B", "C"])
    d = ranking.with_coarse(cells, muni.map({"A": "z", "B": "z"}), {"z": 0.15}, False)
    assert d["share"].tolist()[:3] == pytest.approx([0.3, 0.1, 0.1]) and pd.isna(d["share"].iloc[3])      # 0.3 x 100 + 0.1 x 300 = 0.15 x 400
    whole = ranking.observed(d, pd.Series(["R"] * 3 + ["Q"]))
    assert whole["R"][0] == pytest.approx(0.15) and "Q" not in whole
    parts = ranking.observed(d, muni)      # the rest of the zone lies in two municipalities: neither gets its value
    assert "B" not in parts and "A" not in parts
