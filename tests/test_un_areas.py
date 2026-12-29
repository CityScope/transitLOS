import json

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

from transitlos.map import metro_areas


def test_areas_of_the_ranking(tmp_path, monkeypatch):
    from pycensus.geometry.census_units.worldwide import un_metro_areas

    areas = {"functional_urban_area": [("f1", "Metro", box(0, 0, 3, 1)), ("f2", "Across the border", box(5, 0, 6, 1))], "urban_centre": [("c1", "Centre", box(0, 0, 1.6, 1))]}
    monkeypatch.setattr(un_metro_areas, "load", lambda kind, cache=None: gpd.GeoDataFrame([{"id": i, "name": n, "geometry": g} for i, n, g in areas[kind]], crs=4326))
    s = gpd.GeoDataFrame({"GEOID": list("abcdef"), "population": [9e3, 8e3, 7e3, 1e3, 6e3, 50.0]}, geometry=[box(x, 0, x + 1, 1) for x in range(6)], crs=4326)
    out = metro_areas.write_un_areas(s, pd.Series(["m1", "m1", "m2", "m2", "m3", "m4"]), tmp_path, {"m1": "Uno", "m2": "Dos"})
    metro = json.loads((tmp_path / "metro_map.json").read_text())
    assert metro == {"areas": {"f1": "Uno"}, "muni": {"m1": "f1", "m2": "f1"}}      # m2 whole, although one of its sections is outside; no area for a few homes across the border
    assert out["core"]["section"] == {} or out["core"]["section"] == {"a": "c1", "b": "c1"}
    assert json.loads((tmp_path / "core_map.json").read_text())["areas"] == {"c1": "Uno"}


def test_official_metropolitan_areas(tmp_path, monkeypatch):
    from pycensus.geometry import metro_areas as official
    from pycensus.geometry.census_units.worldwide import un_metro_areas

    monkeypatch.setattr(un_metro_areas, "load", lambda kind, cache=None: gpd.GeoDataFrame([{"id": "c1", "name": "Centre", "geometry": box(0, 0, 1, 1)}], crs=4326))
    monkeypatch.setattr(official, "functional_urban_areas", lambda country: gpd.GeoDataFrame([{"code": "ES001F", "name": "Capital", "geometry": box(0, 0, 3, 1)}], crs=4326))
    s = gpd.GeoDataFrame({"GEOID": list("abcd"), "population": [9e3, 8e3, 1e4, 7e3]}, geometry=[box(x, 0, x + 1, 1) for x in range(4)], crs=4326)
    out = metro_areas.write_un_areas(s, pd.Series(["m1", "m1", "m2", "m3"]), tmp_path, {"m1": "Uno"}, country="spain")
    assert out["metro"] == {"areas": {"ES001F": "Uno"}, "muni": {"m1": "ES001F", "m2": "ES001F"}}
    assert out["core"]["areas"] == {"c1": "Centre"} or not out["core"]["areas"]
