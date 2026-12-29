import pandas as pd

from transitlos.transit.route_attributes import attach_route_attributes


def test_unique_values_over_the_routes_of_each_stop_group():
    stops = pd.DataFrame({"source_feed": ["1", "1", "2"], "route_ids": ["a;b", "c", "a"]})
    routes = pd.DataFrame({"feed_id": [1, 1, 1, 2], "route_id": ["a ", "b", "c", "a"], "route_level": ["local", "interregional", "local", "regional"],
                           "authority_level": ["local", "national", "local", "regional"]})
    out = attach_route_attributes(stops, routes)
    assert out["route_levels"].tolist() == ["interregional; local", "local", "regional"]     # feed 2's route a is not feed 1's route a
    assert out["authority_levels"].tolist() == ["local; national", "local", "regional"]


def test_unknown_routes_give_empty_text():
    out = attach_route_attributes(pd.DataFrame({"source_feed": ["1"], "route_ids": ["zz"]}), pd.DataFrame({"feed_id": ["1"], "route_id": ["a"], "route_level": ["local"]}))
    assert out["route_levels"].tolist() == [""]
