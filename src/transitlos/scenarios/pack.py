"""The stop profiles of the scenarios of a city (the headway change of every route; more can follow under other names): what the page needs to score another
city's cells under a scenario with the Custom scoring (``rank_pack.bin`` holds the base profiles).

Layout: uint32 header length, JSON header ``{S, P, names}``, then for each name in turn ``md int8[S*P]``, ``hh float32[S*P]``, ``vv float32[S*P]``, ``np int32[S]``.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np


def write(path: Path, profiles: dict) -> dict:
    """Write ``profiles`` {name: Profiles (md, hh, vv, np_ of shape (S, P) / (S,))}; returns the header."""
    first = next(iter(profiles.values()))
    hdr = {"S": int(first.md.shape[0]), "P": int(first.md.shape[1]), "names": list(profiles)}
    head = json.dumps(hdr).encode()
    head += b" " * (-len(head) % 4)
    with open(path, "wb") as f:
        f.write(np.uint32(len(head)).tobytes())
        f.write(head)
        for p in profiles.values():
            for a, t in ((p.md, np.int8), (p.hh, np.float32), (p.vv, np.float32), (p.np_, np.int32)):
                f.write(np.ascontiguousarray(a, t).tobytes())
    return hdr
