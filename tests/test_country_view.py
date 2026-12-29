import pytest

from pycensus import levels
from transitlos.map.country_view import country_view, short_codes


@pytest.mark.skipif(not (levels.ROOT / "luxembourg").is_dir(), reason="country not installed")
def test_names_of_any_country():
    v = country_view("LUX")
    assert (v["country"], v["nation_name"]) == ("lu", "Luxembourg")
    assert (v["labels"]["county"], v["labels"]["place"]) == ("Canton", "Commune")
    assert country_view("ESP")["labels"]["state"] == "Autonomous community"
    us = country_view("us", labels={"place": "Place", "congressional": "Congressional district"})
    assert us["labels"]["county"] == "County" and us["labels"]["place"] == "Place" and us["labels"]["congressional"]


def test_codes_are_different():
    names = ["Castilla y León", "Castilla-La Mancha", "Cataluña", "New York", "New Mexico", "North Carolina", "North Dakota", "Å", "Uri", "Île-de-France"]
    c = short_codes(names, {"Cataluña": "CAT"})
    assert len(set(c.values())) == len(names) and c["Cataluña"] == "CAT" and c["Uri"] == "URI" and c["Île-de-France"] == "ILE"
    assert all(1 <= len(v) <= 3 for v in c.values())
