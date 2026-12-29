from pathlib import Path

import geohierarchy.cache as ghc

from transitlos.cache import get_cache_dir, get_osm_dir


def test_shared_root(monkeypatch, tmp_path):
    monkeypatch.setattr(ghc, "_root", None)
    monkeypatch.setenv(ghc.CACHE_ENV_VAR, str(tmp_path))
    assert get_cache_dir("streets", create=False) == tmp_path / "transitlos" / "streets"
    assert get_osm_dir(create=False) == tmp_path / "osm"   # shared with urbanaccessanalyzer
    assert get_osm_dir(tmp_path / "x", create=False) == Path(tmp_path / "x")
