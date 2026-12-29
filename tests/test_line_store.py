from transitlos.web.line_store import pack_lines, read_lines, unpack_lines, write_lines


def test_round_trip(tmp_path):
    fc = {"features": [{"properties": {"r": 3}, "geometry": {"coordinates": [[121.16371, 30.10083], [121.53266, 29.86463], [121.53266, 29.86463], [121.0, 30.0]]}},
                       {"properties": {"r": 0}, "geometry": {"coordinates": [[-71.05, -42.3], [-71.05, -42.3]]}}]}
    write_lines(tmp_path / "lines.json", fc)
    a, b = read_lines(tmp_path / "lines.json")["features"]
    assert a["properties"]["r"] == 3 and a["geometry"]["coordinates"] == [[121.16371, 30.10083], [121.53266, 29.86463], [121.0, 30.0]]
    assert b["geometry"]["coordinates"] == [[-71.05, -42.3]] * 2
    assert unpack_lines({"features": []}) == {"features": []} and pack_lines({"features": []}) == {"v": 2, "l": []}
    assert read_lines(tmp_path / "none.json")["features"] == []
