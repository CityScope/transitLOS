"""What the page needs to work out the transit share under any scoring or edited service (``national_share.js``): ``web/<country>/share.bin.gz``.

The model is that of :mod:`.share_model`: the share of a place depends on its own level of service, that of its res-8 hexagon and of the hexagons around it, and on the density and census of the hexagon, which
do not change with the service. The page has the level of service of every place (the national sample); here are the hexagons' means under the baked scorings (``Fit``, ``Literature``).
Layout: the length of the header (uint32, padded to 8 bytes), the header (JSON: models, ``arrays`` as [name, type, length]), then every array at a multiple of 8 bytes.
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np
import polars as pl

from geohierarchy.h3_vector import cell_ids, cell_text, parents

from ..scoring import share_link
from . import share_model as M
from .spec import CountrySpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union

MODELS = {"Fit": "fit", "Literature": "literature"}


def arrays(spec: CountrySpec, fit: dict, cells: Union[str, Path]) -> tuple:
    """The header and the arrays of the file. ``cells``: path of ``cells.parquet`` (:mod:`.fit_data`)."""
    codes = sorted(p.parents[1].name for p in (Path(spec.root) / spec.units_folder).glob("*/scoring/fit_cells_national.parquet"))
    scoring = lambda c: spec.unit(c) / "scoring"   # noqa: E731
    d = pl.concat([pl.scan_parquet(scoring(c) / "fit_cells_national.parquet").join(pl.scan_parquet(scoring(c) / "scores_default.parquet").select(pl.col("h3").cast(pl.String), "los"), on="h3", how="left", maintain_order="left") for c in codes]).collect()
    score = {"Fit": d["los_fit"].cast(pl.Float64).to_numpy() / 100, "Literature": d["los"].cast(pl.Float64).fill_null(0).to_numpy() / 100}
    ids, pop = cell_ids(d["h3"]), d["pop"].to_numpy()
    c8, X = M.modifiers(fit, cells, ids)
    at = np.searchsorted(c8, parents(ids, 8))
    people = np.bincount(at, pop, len(c8))
    keep = np.flatnonzero(people > 0)
    i, j = M.grid(cell_text(c8[keep]), spec.center)
    A = {"id": c8[keep], "i": i, "j": j, "pop": people[keep].astype(np.float32)}
    for name, key in MODELS.items():
        A[f"score_{name}"] = (np.bincount(at, pop * score[name], len(c8))[keep] / people[keep]).astype(np.float32)
        A[f"moved_{name}"] = (X[keep] @ np.array(fit[key]["b"])).astype(np.float32)
    numbers = ("k", "m", "near", "disk", "moved_line", "level", "tilt")
    return {"wide": max(fit[k]["disk"] for k in MODELS.values()), "limits": [share_link.UP, share_link.DOWN, share_link.FULL], "models": {name: {k: fit[key][k] for k in numbers} for name, key in MODELS.items()}}, A


def build(spec: CountrySpec, out_dir: Union[str, Path], fit: dict, cells: Union[str, Path]) -> int:
    """Writes ``<web>/share.bin.gz`` of a map (after its scoring pack); returns the number of hexagons."""
    head, A = arrays(spec, fit, cells)
    head["arrays"] = [[k, v.dtype.name, len(v)] for k, v in A.items()]
    pad = lambda b: b + b" " * (-len(b) % 8)   # noqa: E731
    h = pad(json.dumps(head).encode())
    raw = np.array([len(h), 0], np.uint32).tobytes() + h + b"".join(pad(v.tobytes()) for v in A.values())
    f = Path(out_dir) / spec.web / "share.bin.gz"
    f.write_bytes(gzip.compress(raw, 9, mtime=0))
    print(f"{len(A['id']):,} hexagons, {f.stat().st_size / 1e6:.1f} MB")
    return len(A["id"])
