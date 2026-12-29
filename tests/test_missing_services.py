import h3
import numpy as np
import pandas as pd

from transitlos.transit.missing_services import mapped, service_flags, without_trips


def _feed(path, stops, used):
    path.mkdir()
    (path / "stops.txt").write_text("stop_id,stop_lat,stop_lon\n" + "".join(f"{k},{a},{b}\n" for k, (a, b) in stops.items()), encoding="utf-8")
    (path / "stop_times.txt").write_text("trip_id,stop_id\n" + "".join(f"t,{k}\n" for k in used), encoding="utf-8")
    return path


def _cells(points):
    return pd.DataFrame({"id": [int(h3.latlng_to_cell(a, b, 11), 16) for a, b in points], "unit": range(len(points)), "pop": 1.0})


def test_people_beside_stops_without_trips(tmp_path):
    A, B = (65.0, 20.0), (65.0, 20.1)      # 4.7 km apart
    feed = _feed(tmp_path / "f", {"a": A, "b": B}, ["a"])
    alone, idle = without_trips(_cells([A, B]), 2, [feed])
    assert alone.tolist() == [0, 1] and idle.tolist() == [0, 1]
    other = _feed(tmp_path / "g", {"x": B}, ["x"])      # another feed runs there: nothing is missing
    assert without_trips(_cells([A, B]), 2, [feed, other])[0].tolist() == [0, 0]


def _on_map(n, **kw):
    return pd.DataFrame({"near_line": 0.0, "lines_gone": 0.0, "stops_gone": 0.0, "stops": 0, "stops_idle": 0, **kw}, index=range(n))


def _flags(people, any90, bus60, on_map, town=True):
    n = len(people)
    return dict(service_flags(np.array(people, float), np.array(any90), np.array(bus60), np.zeros(n), np.zeros(n), on_map, town))


def test_a_town_and_a_part_of_a_city():
    f = _flags([60e3, 60e3], [0.9, 0.9], [0.1, 0.1], _on_map(2, lines_gone=[0.4, 0.4]), np.array([True, False]))
    assert f["little service"].tolist() == [True, False]


def test_buses_that_leave_together_are_not_missing_services():
    f = _flags([51e3], [0.75], [0.0], _on_map(1, near_line=0.84, lines_gone=0.28))      # 40 buses a day with gaps of more than an hour, most mapped lines in the feeds
    assert not f["little service"].any() and not f["hardly any service"].any()


def test_thin_service_with_every_mapped_line_is_not_missing():
    f = _flags([60e3], [0.4], [0.4], _on_map(1, near_line=0.95))
    assert not f["little service"].any()


def test_a_mapped_line_without_a_line_in_the_feeds():
    lat = 65.0 + np.arange(5) * 0.004      # stops 445 m apart
    stops = pd.DataFrame({"id": range(10), "lat": np.r_[lat, lat], "lon": np.r_[np.full(5, 20.0), np.full(5, 20.1)]})
    calls = pd.DataFrame({"line": [1] * 5 + [2] * 5 + [3] * 5, "stop": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0, 1, 2, 3, 4]})
    cells = _cells(list(zip(stops["lat"], stops["lon"]))).assign(unit=[0] * 5 + [1] * 5)
    feed = pd.DataFrame({"lat": lat, "lon": 20.0005, "line": "a"})      # follows lines 1 and 3, a few metres aside; nothing follows line 2
    m = mapped(cells, 2, stops, calls, feed)
    assert m["lines_gone"].tolist() == [0, 1] and m["stops_gone"].tolist() == [0, 1] and m["stops_idle"].tolist() == [0, 5]
    crossing = pd.concat([feed.assign(line=f"x{k}").iloc[[k]] for k in range(5)])      # every stop has some line, none of them follows the mapped ones
    m = mapped(cells, 2, stops, calls, crossing)
    assert m["lines_gone"].tolist() == [1, 1] and m["stops_gone"].tolist() == [0, 1]
    assert mapped(cells, 2, stops, calls, feed.iloc[:0])["lines_gone"].tolist() == [1, 1]      # a place without any feed


def test_reasons_do_not_need_a_survey():
    f = _flags([500.0, 500.0, 500.0], [0.9] * 3, [0.9] * 3, _on_map(3, lines_gone=[0.6, 0.1, 0.6], stops_idle=[8, 8, 2]))
    assert f["mapped lines not in the feeds"].tolist() == [True, False, False]      # one hamlet with two stops is no evidence
