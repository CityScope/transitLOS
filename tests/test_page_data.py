"""The stops and routes of a page in files of their own."""
import json
from pathlib import Path

from transitlos.web.page_data import externalise

HEAD = '<head><script src="https://unpkg.com/maplibre-gl"></script></head><script>\n(function() {\n  if (!map) return;\n  '
STOPS = 'var stopsData = {"records": [{"stop_id": "a", "lon": 1.0, "lat": 2.0}]};\n  use();\n})();</script>'


def test_page_without_route_lines(tmp_path: Path) -> None:
    """The stops leave the page and the routes file says that no line has a shape."""
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "routes_lines.json").write_text('[{"old": 1}]')
    page = externalise(HEAD + STOPS, tmp_path)
    assert "var stopsData = window.__transit.stops;" in page and "__transitReady.then(function()" in page
    assert json.loads((tmp_path / "data" / "routes.json").read_text()) == {"type": "FeatureCollection", "features": [], "none": True}
    assert (tmp_path / "data" / "routes_lines.json").read_text() == "[]"


def test_page_with_route_lines(tmp_path: Path) -> None:
    """The lines go to their own file; ``routes.json`` keeps the rest."""
    page = externalise(HEAD + 'var routesFC = {"type": "FeatureCollection", "features": [{"id": 1}]};\n  ' + STOPS, tmp_path)
    assert "var routesFC = window.__transit.routes;" in page
    assert json.loads((tmp_path / "data" / "routes_lines.json").read_text()) == [{"id": 1}]
    assert "none" not in json.loads((tmp_path / "data" / "routes.json").read_text())


def test_page_without_stops_is_unchanged(tmp_path: Path) -> None:
    """Nothing to move, nothing written."""
    assert externalise("<head></head>", tmp_path) == "<head></head>" and not (tmp_path / "data").exists()
