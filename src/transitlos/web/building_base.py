"""Level of service of the cells under the buildings in small chunks (one per res-7 hexagon), which the page draws until the arrays of the whole city have loaded: ``<folder>/<res-7 cell>.bin.gz``.

A chunk: 8 bytes n, n H3 ids (uint64, little endian), n scores (uint8, 0-255 = 0-100). Cells of resolution 11 (a building's cell), 10 and 8 (farther cells) are in the chunk of their res-7 parent.
"""
from __future__ import annotations

from typing import Sequence

import gzip
from pathlib import Path

import numpy as np
from geohierarchy.h3_vector import cell_ids, cell_text, parents

CHUNK_RES = 7


def write(folder: Path, cells: Sequence, score: Sequence[float]) -> int:
    """Replaces the chunks of ``folder``; returns how many.

    Args:
        folder: Where they go.
        cells: H3 ids (text or numbers) of resolution ``CHUNK_RES`` or finer.
        score: Their level of service (0-100).
    """
    ids, folder = cell_ids(cells), Path(folder)
    value = np.clip(np.round(np.asarray(score, float) * 2.55), 0, 255).astype(np.uint8)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.bin.gz"):
        old.unlink()
    up = parents(ids, CHUNK_RES)
    order = np.argsort(up, kind="stable")
    names, start = np.unique(up[order], return_index=True)
    for name, i in zip(cell_text(names), np.split(order, start[1:])):
        (folder / f"{name}.bin.gz").write_bytes(gzip.compress(np.uint64(len(i)).tobytes() + ids[i].astype("<u8").tobytes() + value[i].tobytes(), 6, mtime=0))
    return len(names)
