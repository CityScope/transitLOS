from shapely.geometry import box

from transitlos.transit.feed_select import feeds_for_area


def _feed(root, name, pts):
    d = root / name
    d.mkdir()
    for f in ("routes.txt", "trips.txt", "stop_times.txt"):
        (d / f).write_text("x\n")
    (d / "stops.txt").write_text("stop_id,stop_lat,stop_lon\n" + "".join(f"{i},{la},{lo}\n" for i, (lo, la) in enumerate(pts)))
    return d


def test_nationwide_feed_joins_each_state_it_has_stops_in(tmp_path):
    ne = _feed(tmp_path, "ne", [(-71, 41), (-70.5, 41.5)])
    sw = _feed(tmp_path, "sw", [(-100, 35), (-99.5, 36)])
    wide = _feed(tmp_path, "amtrak", [(-120, 35), (-71.2, 41.1), (-99.7, 35.5)])
    got = feeds_for_area([tmp_path], box(-72, 40, -70, 42), dedupe=False)
    assert got == [wide, ne] or sorted(got) == sorted([wide, ne])
    assert sorted(feeds_for_area([tmp_path], box(-101, 34, -98, 37), dedupe=False)) == sorted([sw, wide])
    assert feeds_for_area([tmp_path], box(-90, 30, -88, 32), dedupe=False) == []
