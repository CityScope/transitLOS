"""The data of the live R2 of the Custom scoring for a compared city: one row per res-9 cell of the city's areas, in the order of the group ids of its ``rank_pack.bin`` (``rank_pack.write`` returns the
cells as ``parents``), then the cells of the areas that pack has no group for. The page scores the rank pack's cells with the Custom curves, averages them by group, and feeds these rows to the same correlation code it uses for its own city.

Layout: uint32 header length, JSON header ``{n, areas, density, columns, lo, hi}``, then ``areas uint8[n]`` (bits of ``rank_pack.AREA_BITS``), ``pop float32[n]``, ``dens float32[n]`` (density, the field ``density`` of the
potential), ``dens_cor float32[n]`` (people per km2 within 3 km, what the correlation holds constant), ``blocks uint16[A*n]`` (the spatial block of the cell in each of the ``A`` areas of the header, 65535 = not in the area), ``cols uint8[C*n]`` (each census column scaled between its ``lo`` and ``hi`` to
0..254, 255 = no value).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from transitlos.map.build.stats_payload import CORRELATION_DENSITY
from transitlos.web.rank_pack import AREA_BITS

NOVALUE = 255


def write(path: Path, rows: list, area_rows: dict, pop: dict, dens: dict, columns: dict, density_name: str, blocks: dict, cor: dict, published: dict | None = None, share: dict | None = None) -> dict:
    """Write the pack and return its header.

    Args:
        path: Output file.
        rows: The res-9 cells in the order of the rank pack's group ids.
        area_rows: {area: set of the cells of the area}.
        pop: {cell: people}.
        dens: {cell: density of the potential}.
        columns: {name: {cell: value}} the census columns to keep.
        density_name: Name of the density column.
        blocks: {area: {cell: spatial block}} (``transitlos.stats.correlation.spatial_groups`` of the area's cells, as integers).
        cor: {cell: density the correlation holds constant}.
        published: {area: people-weighted level of service of the area under the default scoring}: the page scales a Custom score by the factor that makes the default scoring give it back.
    """
    n = len(rows)
    areas = [a for a in AREA_BITS if a in area_rows]
    bits = np.zeros(n, np.uint8)
    blk = np.full((len(areas), n), 65535, np.uint16)
    for ai, a in enumerate(areas):
        for i, c in enumerate(rows):
            if c in area_rows[a]:
                bits[i] |= AREA_BITS[a]
                blk[ai, i] = blocks[a].get(c, 65535)
    names, lo, hi, cols = [], [], [], []
    for k, vals in columns.items():
        v = np.array([vals.get(c, np.nan) for c in rows], float)
        f = np.isfinite(v)
        if f.sum() < 0.5 * max(1, int((bits > 0).sum())):
            continue   # a column most cells lack is of no use to a compare
        a, b = float(v[f].min()), float(v[f].max())
        q = np.full(n, NOVALUE, np.uint8)
        q[f] = np.round((v[f] - a) / (b - a or 1.0) * 254).astype(np.uint8)
        names.append(k); lo.append(a); hi.append(b); cols.append(q)
    hdr = {"n": n, "areas": areas, "density": density_name, "columns": names, "lo": lo, "hi": hi, "pub": published or {}, "share": share}
    head = json.dumps(hdr).encode()
    head += b" " * (-len(head) % 4)
    with open(path, "wb") as f:
        f.write(np.uint32(len(head)).tobytes())
        f.write(head)
        for arr, t in ((bits, np.uint8), (np.array([pop.get(c, 0.0) for c in rows]), np.float32), *((np.array([d.get(c, np.nan) for c in rows]), np.float32) for d in (dens, cor)), (blk, np.uint16)):
            f.write(np.ascontiguousarray(arr, t).tobytes())
        for q in cols:
            f.write(q.tobytes())
    return hdr


def from_compare(city_dir: Path, parents: list, wanted: list, path: Path, density: str | None = None, share: dict | None = None) -> dict | None:
    """Write the custom pack of a city from its ``compare/<area>.json`` files (``page_data.compare_packs``). ``parents``: the rank pack's res-9 cells in group order (the cells of the areas it lacks follow them); ``wanted``: the census columns to keep; ``density``: the density column of the city's potential (``equity_curve.field`` of its statistics), by default the people within 3 km."""
    import pandas as pd

    from transitlos.stats.correlation import spatial_groups

    area_rows, pop, dens, cor, cols, blocks, dname, pub = {}, {}, {}, {}, {k: {} for k in wanted}, {}, None, {}
    for a in AREA_BITS:
        f = Path(city_dir) / "compare" / f"{a}.json"
        if not f.is_file():
            continue
        d = json.loads(f.read_text())
        ids = d["h3_cell"]
        df = pd.DataFrame({k: v for k, v in d.items() if isinstance(v, list) and len(v) == len(ids) and k != "h3_cell"}).apply(pd.to_numeric, errors="coerce")
        field = density or CORRELATION_DENSITY
        if field not in df.columns:
            continue
        dname = field
        area_rows[a] = set(ids)
        los = (d.get("los") or {}).get("Fit", {}).get("base")
        if los and "population" in df.columns:
            y, w = pd.to_numeric(pd.Series(los), errors="coerce").fillna(0.0).to_numpy(float), df["population"].fillna(0).to_numpy(float)
            pub[a] = float((y * w).sum() / w.sum()) if w.sum() > 0 else 0.0
        for i, c in enumerate(ids):
            pop[c] = float(df["population"].iat[i]) if "population" in df.columns else 0.0
            dens[c] = float(df[field].iat[i])
            cor[c] = float(df[CORRELATION_DENSITY if CORRELATION_DENSITY in df.columns else field].iat[i])
            for k in wanted:
                if k in df.columns:
                    cols[k][c] = float(df[k].iat[i])
        pw, dv = df["population"].to_numpy(float) if "population" in df.columns else np.zeros(len(ids)), df[field].to_numpy(float)
        g = spatial_groups(ids, valid=np.isfinite(pw) & (pw > 0) & np.isfinite(dv) & (dv > 0))
        blocks[a] = {} if g is None else {c: int(b) for c, b, gg in zip(ids, pd.factorize(g)[0], g) if gg != ""}
    if not area_rows:
        return None
    have = set(parents)
    rows = list(parents) + sorted(c for rs in area_rows.values() for c in rs if c not in have)   # cells of the areas with people but no populated page cell: after the pack's groups (no station reaches them)
    rows = list(dict.fromkeys(rows))
    return write(path, rows, area_rows, pop, dens, cols, dname, blocks, cor, pub, share)
