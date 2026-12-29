"""The metro and the suburban trains of one station, in two feeds, are one symbol whose card lists the lines of both."""
import pandas as pd

from transitlos.country.stops import add_lines


def test_lines_of_the_other_feed():
    drawn = pd.DataFrame({"stop_lat": [40.416866, 40.5], "stop_lon": [-3.702876, -3.7], "mode_category": ["rail", "bus"], "route_info": ["C3~#952585~#FFFFFF~rail~1", "ALSA_-_712~#1~#2~bus~1"]}, index=["sol", "stop"])
    near = pd.DataFrame({"stop_lat": [40.416867, 40.5001], "stop_lon": [-3.70326, -3.7], "mode_category": ["rail", "bus"], "route_info": ["1~#2DBEF0~#FFFFFF~rail~1;C3~#952585~#FFFFFF~rail~1", "712~#1~#2~bus~1"]})
    assert add_lines(drawn, near) == {"sol": ["1~#2DBEF0~#FFFFFF~rail~0"]}
