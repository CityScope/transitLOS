"""Lean tiles of the finest census level: the most informative columns stay, the rest is written in buckets found by the id's crc32."""
import json
import zlib

import numpy as np
import pandas as pd

from transitlos.map.build.census_attrs import bucket_of, is_lean, lean_fields, write_attr_buckets


def _frame(n=6000):
    rng = np.random.default_rng(1)
    s = rng.normal(size=n)
    return pd.DataFrame({"GEOID": [str(i) for i in range(n)], "score": s, "population": rng.integers(1, 100, n), "a": 2 * s + rng.normal(size=n) * 0.1,
                         "b": rng.normal(size=n), "c": -s + rng.normal(size=n)})


def test_most_correlated_columns_are_kept():
    d = _frame()
    d["dens"] = d["population"] * 3.0 + np.random.default_rng(2).normal(size=len(d)) * 0.1
    d["e"] = d["dens"] * 2 + 1
    got = lean_fields(d, ["score", "population", "a", "b", "c", "dens", "e"], ["score", "population"], "score", "population", "dens", per=2)
    assert got[:2] == ["score", "population"] and set(got[2:4]) == {"a", "c"} and "e" in got[4:] and len(got) == 6


def test_buckets_hold_the_other_columns(tmp_path):
    d = _frame()
    e = write_attr_buckets(d, "GEOID", ["b"], tmp_path, "census_block")
    assert e["buckets"] >= 2 and is_lean(len(d)) and not is_lean(10)
    row = json.loads((tmp_path / "results" / "census_attrs" / "census_block" / f"{zlib.crc32(b'42') % e['buckets']}.json").read_text())["42"]
    assert abs(row["b"] - d.loc[42, "b"]) < 1e-3 and bucket_of("42", e["buckets"]) == zlib.crc32(b"42") % e["buckets"]
