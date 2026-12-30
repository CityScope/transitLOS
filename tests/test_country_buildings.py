"""The 3D view of a country's page."""
from transitlos.country import buildings


def test_view_only_with_building_tiles(tmp_path):
    page = "<html><body></body></html>"
    assert buildings.dress(page, tmp_path) == page
    (tmp_path / buildings.FOLDER).mkdir(parents=True)
    (tmp_path / buildings.FOLDER / "buildings.pmtiles").write_bytes(b"x")
    out = buildings.dress(page, tmp_path)
    assert '"buildingsLo": false' in out and "js/score_3d.js" in out
    assert buildings.dress(out, tmp_path) == out
