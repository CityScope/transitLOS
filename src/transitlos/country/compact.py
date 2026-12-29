"""Shrink a finished area folder (a US county, a Spanish province): rewrite downloads/h3_res*.parquet as zstd with 32-bit floats and no geometry (a merge or map rebuilds the
cell outlines from `h3_cell`), then delete the copies and rebuildable inputs (``h3_grid``, ``streets``, ``gtfs``). Results, core, census and access edges stay."""
from __future__ import annotations

import shutil
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


def size(folder: Path) -> int:
    """Bytes of all files under ``folder``."""
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())


def compact(folder: Path, drop: tuple = ("streets", "gtfs")) -> int:
    """Compact one area folder; returns the bytes freed.

    Args:
        folder: Area folder with ``results/metro/downloads``.
        drop: Folders of the area removed afterwards (rebuilt from the shared caches).
    """
    folder = Path(folder)
    before = size(folder)
    res = folder / "results"
    for f in (res / "metro" / "downloads").glob("h3_res*.parquet"):
        t = pq.read_table(f)
        if "geometry" in t.column_names:
            t = t.drop(["geometry"])
        t = t.cast(pa.schema([pa.field(x.name, pa.float32() if pa.types.is_float64(x.type) else x.type) for x in t.schema]))
        tmp = f.with_suffix(".tmp")
        pq.write_table(t, tmp, compression="zstd", compression_level=9)
        tmp.replace(f)
    (res / "metro" / "h3_grid.parquet").unlink(missing_ok=True)   # the same cells as downloads/h3_res*, wider
    for d in drop:
        shutil.rmtree(folder / d, ignore_errors=True)
    return before - size(folder)
