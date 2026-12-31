"""Source, schema and metadata of the map's columns."""
from __future__ import annotations


from typing import Iterable

import re
from html import escape
from typing import Dict, List, Optional, Tuple
import geopandas as gpd
import numpy as np
from ..col_describe import describe_column as _describe_column, is_weak as _description_is_weak  # noqa: E402

from .fields import (
    _FIELD_EXCLUDE,
    _global_twins,
    field_label,
    field_unit_suffix,
    is_relative_field,
)
from .sources import (
    BARE_COLUMN_SOURCE_PREFIX,
    _METADATA_SOURCE_INFO,
    _PIPELINE_DERIVED_DESCRIPTIONS,
    _infer_bare_prefix,
    _load_bare_sources,
    _metadata_source_for,
    strip_source_prefix,
)
from .native_resolution import label_rows, level_labels
from .origins import _ALIASES, Origins
from .universe import Columns
from ..col_select import TEMPLATE_TOPICS, column_topic
from .zoom_levels import (
    _derived_native_levels,
)




def plain(text: str) -> str:
    """The text without names of the shared schema: `(povertyPopulation)` goes, `povertyBelow100` reads "poverty below 100"."""
    text = re.sub(r" \((?:[a-z][a-z0-9]*(?:[A-Z_]\w*)+)\)", "", text or "")
    return re.sub(r"\b[a-z]+(?:[A-Z][a-z]*\d*)+\b", lambda m: re.sub(r"(?<=[a-z])(?=[A-Z\d])", " ", m[0]).lower(), text)


def _info_only_meta(fields: Iterable[str], metadata_rows: Optional[List[dict]], facts: Optional[Columns] = None) -> Dict[str, Dict[str, str]]:
    """Info-button metadata for every map field that has no metadata row (shares folded into their count's row, derived rates)."""
    have = {r.get("column") for r in metadata_rows or []}
    out: Dict[str, Dict[str, str]] = {}
    fields = list(fields)
    facts = facts or Columns(list(fields) + [str(c) for c in have])
    for col in fields:
        if col in have:
            continue
        logical = strip_source_prefix(col)
        source = _metadata_source_for(col)[0] or ("WorldPop" if col.startswith("worldpop_") else "Derived by this study")
        label = field_label(col)
        desc = _description(facts, col, label, source, logical)
        out[col] = {"name": label, "source": source, "level": "", "description": desc, "unit": facts.unit(col, field_unit_suffix(col).strip(" ()")), "original": facts.original(col)}
    return out


def _description(facts: Columns, col: str, label: str, source: str, logical: str) -> str:
    """One or two sentences: what is counted and among whom. The study's own text, else the source's definition, else one from the name."""
    own = _PIPELINE_DERIVED_DESCRIPTIONS.get(logical)
    if own and not facts.feature(col)[1]:
        return own
    universe = facts.universe(col)
    among = "" if universe in ("", "none") else universe.split(" (")[0].lower()
    text = facts.definition(col)
    if _description_is_weak(text, label):
        text = _describe_column(col, label, source, logical)
    text = re.sub(r"\s*Source: [^.]*(\([^)]*\))?\.?$", "", text).strip()
    if text.startswith(("Percentage in the category", "Number of")) and among and not among.startswith("all ") and among not in text.lower():
        text = f"{text.rstrip('.')}; counted among {among}."
    return text


def _derived_column_rows(census_by_level: Optional[Dict[str, gpd.GeoDataFrame]], country: Optional[str], gdf: gpd.GeoDataFrame, h3_by_resolution: Dict[int,
        gpd.GeoDataFrame], order: List[str], rows_by_col: Dict[str, Dict[str, object]], share_source_map: Optional[Dict[str, Tuple[str, str]]], weight_col: Optional[str],
        weights: Optional[np.ndarray]) -> None:
    """Rows of the columns computed from census ones."""
    # Derived columns (shares / rates / densities / ratios / WorldPop-derived diagnostics): no source column of their own, but every column
    # the map shows gets a complete row -- source and country inherited from the column(s) it is computed from, plus a generated
    # description of the derivation.
    _non_fields = {"level_of_service", "equity_flag", "h3_cell", "geometry", "edge_id", "geo_id", "geoid", "id"}
    try:   # global-schema twins of differently named local columns (pycensus global_equivalents) + the workplaces aliases
        from pycensus.global_names import equivalents as _equivalents

        _alias_locals = {g: l for l, g in _equivalents().items() if l in gdf.columns}
    except Exception:  # noqa: BLE001
        _alias_locals = {}
    for _workplaces_candidate in ("lodes_wac_workplaces", "statcan_workplaces", "sii_cl_workplaces", "ba_workplaces", "ba_pendler_pendlerWorkplaces"):
        if _workplaces_candidate in gdf.columns:
            _alias_locals.setdefault("workplaces", _workplaces_candidate)
            break
    if "pop_workplaces_total" in gdf.columns:
        _alias_locals.setdefault("populationAndWorkplaces", "pop_workplaces_total")
    facts = Columns(gdf.columns, country, share_source_map)
    for col in gdf.columns:
        if col in rows_by_col or col in _non_fields or col in _FIELD_EXCLUDE or str(col).startswith("_") or str(col).endswith("_resolution") or _metadata_source_for(col)[0]:
            continue
        try:
            if not np.issubdtype(gdf[col].dtype, np.number):
                continue
        except TypeError:
            continue
        values = gdf[col].to_numpy(dtype=float)
        finite = np.isfinite(values)
        if not finite.any():
            continue
        is_relative = is_relative_field(col)
        if weights is not None:
            w = np.where(finite, np.where(np.isfinite(weights), weights, 0.0), 0.0)
            wsum = float(np.sum(w))
            avg = float(np.sum(np.where(finite, values, 0.0) * w) / wsum) if wsum > 0 else float(np.mean(values[finite]))
        else:
            avg = float(np.mean(values[finite]))
        num_den = (share_source_map or {}).get(col)
        base_col = None
        alias_local = _alias_locals.get(col)
        if alias_local is not None:
            base_col = alias_local
        elif num_den:
            base_col = num_den[0]
        elif col.endswith("_density"):
            base_col = col[: -len("_density")]
        elif col.startswith("worldpop_") and col.endswith("_share"):
            base_col = None
        base_row = rows_by_col.get(base_col) if base_col else None
        if base_row is None and col.startswith("worldpop_"):
            source, level = _METADATA_SOURCE_INFO["worldpop_"]
        elif base_row is not None:
            source, level = base_row["source"], base_row["level"]
        else:
            source, level = "Derived by this study", ""
        logical = strip_source_prefix(col)
        label = field_label(col)
        if alias_local is not None:
            description = _description(facts, alias_local, label, source, strip_source_prefix(alias_local))
        elif logical in _PIPELINE_DERIVED_DESCRIPTIONS:
            description = _PIPELINE_DERIVED_DESCRIPTIONS[logical]
        elif num_den:
            description = f"{facts.words(num_den[0]).split(' (')[0]} as a percentage of {facts.words(num_den[1]).split(' (')[0].lower()}."
        elif col.endswith("_density"):
            description = f"{field_label(base_col)} per square kilometre of cell area."
        else:
            description = _description(facts, col, label, source, logical)
        resampled_levels: List[str] = []
        if h3_by_resolution:
            resampled_levels += [f"h3_res{res}" for res in sorted(h3_by_resolution) if col in h3_by_resolution[res].columns]
        if census_by_level:
            resampled_levels += [f"census_{lvl}" for lvl in census_by_level if col in census_by_level[lvl].columns]
        order.append(col)
        rows_by_col[col] = {
            "name": label, "column": col, "original_name": "", "alias_of": alias_local, "source": source, "country": country, "level": level,
            "native_levels": _derived_native_levels(num_den, base_row, level, rows_by_col),
            "resampled_levels": resampled_levels,
            "total": None, "mean": avg, "share": None, "share_column": None,
            "unit": (field_unit_suffix(col).strip(" ()")) or ("count" if not is_relative else ""),
            "weight_column": weight_col or "(unweighted)", "description": description,
            "_share_avg_fraction": avg if is_relative else None,
        }


def _census_column_rows(census_by_level: Optional[Dict[str, gpd.GeoDataFrame]], country: Optional[str], facts: Columns, gdf: gpd.GeoDataFrame,
        h3_by_resolution: Dict[int, gpd.GeoDataFrame], weight_col:
        Optional[str], weights: Optional[np.ndarray]) -> Tuple[List[str], Dict[str, Dict[str, object]]]:
    """Rows of the census and WorldPop columns."""
    rows_by_col: Dict[str, Dict[str, object]] = {}
    order: List[str] = []
    for col in gdf.columns:
        if col in _FIELD_EXCLUDE or col.endswith("_resolution"):   # duplicates and bookkeeping
            continue
        source, level = _metadata_source_for(col)
        if not source:   # a census column renamed to its bare global name keeps its real source
            bare_prefix = BARE_COLUMN_SOURCE_PREFIX.get(col) or _infer_bare_prefix(col, country)
            if bare_prefix:
                source, level = _metadata_source_for(bare_prefix + col)
        if not source:
            continue
        try:
            if not np.issubdtype(gdf[col].dtype, np.number):
                continue
        except TypeError:
            continue
        values = gdf[col].to_numpy(dtype=float)
        finite = np.isfinite(values)
        if not finite.any():
            continue
        is_relative = is_relative_field(col)
        total_value = None if is_relative else float(np.nansum(values[finite]))
        if weights is not None:
            w = np.where(finite, weights, 0.0)
            w = np.where(np.isfinite(w), w, 0.0)
            wsum = float(np.sum(w))
            avg = (float(np.sum(np.where(finite, values, 0.0) * w) / wsum) if wsum > 0
                   else float(np.mean(values[finite])))
        else:
            avg = float(np.mean(values[finite]))
        logical = strip_source_prefix(col)
        description = _description(facts, col, field_label(col), source, logical)
        # `resampled_levels` (2026-09-22, explicit user request,
        # `census_metadata.json`): which of THIS study's actual map
        # resolutions/census levels `col` survived onto -- not every source
        # column reaches every level (e.g. a share/rate recomputed post-resample
        # via `_add_share_columns` only exists where its numerator/denominator
        # both did) -- checked directly against the real per-resolution/
        # per-level frames this map was built from, never assumed.
        resampled_levels: List[str] = []
        if h3_by_resolution:
            resampled_levels += [f"h3_res{res}" for res in sorted(h3_by_resolution) if col in h3_by_resolution[res].columns]
        if census_by_level:
            resampled_levels += [f"census_{lvl}" for lvl in census_by_level if col in census_by_level[lvl].columns]
        order.append(col)
        rows_by_col[col] = {
            "name": field_label(col),
            "column": col,
            "original_name": "",
            "source": source,
            "country": country,
            "level": level,
            "native_levels": [level] if level else [],
            "resampled_levels": resampled_levels,
            "total": total_value,
            "mean": avg,
            "share": None,
            "share_column": None,
            "unit": (field_unit_suffix(col).strip(" ()")) or ("count" if not is_relative else ""),
            "weight_column": weight_col or "(unweighted)",
            "description": description,
            "_share_avg_fraction": avg if is_relative else None,
        }
    return order, rows_by_col


def _apply_origins(resolver: Origins, rows_by_col: Dict[str, Dict[str, object]]) -> None:
    """Set source and native level of the rows the study states or the rules can establish."""
    found = {col: resolver.get(col) for col in rows_by_col}
    for col, origin in found.items():
        if origin:
            row = rows_by_col[col]
            row["source"], row["level"] = origin
            row["native_levels"] = [origin[1]]


def _apply_facts(facts: Columns, gdf: gpd.GeoDataFrame, order: List[str], rows_by_col: Dict[str, Dict[str, object]]) -> None:
    """Universe, source field, unit and native level of every row, and which rows repeat another one."""
    seen: Dict[tuple, str] = {}
    for col in sorted(order, key=lambda c: (c != "population", bool(rows_by_col[c].get("alias_of")) or c in _ALIASES, len(c))):
        row = rows_by_col[col]
        base = col.removesuffix("_interpolated")   # a count of a coarser level spread over blocks
        if base != col:
            row["alias_of"] = base
        of = row.get("alias_of") or col
        row["universe"] = re.sub(r" \(\w+\)$", "", plain(facts.universe(col) or facts.universe(of))).replace("gba_", "")
        row["original_name"] = facts.original(of)
        row["unit"] = facts.unit(of, row["unit"])
        names = row["original_name"].split(", ")
        if len(names) > 4:   # one field per year
            row["original_name"] = f"{names[0]} … {names[-1]}"
        row["topic"] = column_topic(col, strip_source_prefix(col))
        row["level"] = facts.level(of, row["level"])
        row["native_levels"] = [facts.level(of, x) for x in row["native_levels"]]
        if col in ("population", "population_density", "pop_density"):
            people = rows_by_col.get("population", row)
            if people["source"].startswith("WorldPop"):   # no census count per cell: the grid, scaled to the census total
                row.update(original_name="WorldPop grid", level="100m grid", native_levels=["100m grid"], description="Residents, from the WorldPop grid scaled to the census total.")
            if col != "population":
                row.update(source=people["source"], description="Residents per square kilometer.")
        values = np.nan_to_num(gdf[col].to_numpy(dtype=float), nan=-1.5e308)
        if np.unique(values).size > 2:   # not a constant or a flag: equal values are the same figure
            key = (values.tobytes(), row["source"])
            row["alias_of"] = seen.setdefault(key, col) if seen.get(key, col) != col else row.get("alias_of")
            seen.setdefault(key, col)


def _column_metadata_rows(
    gdf: gpd.GeoDataFrame,
    share_source_map: Optional[Dict[str, Tuple[str, str]]] = None,
    h3_by_resolution: Optional[Dict[int, "gpd.GeoDataFrame"]] = None,
    census_by_level: Optional[Dict[str, "gpd.GeoDataFrame"]] = None,
    country: Optional[str] = None,
    origins: Optional[Dict[str, Tuple[str, str]]] = None,
    unit_labels: Optional[Dict[str, int]] = None,
) -> List[Dict[str, object]]:
    """One metadata row per real census/WorldPop column on `gdf`, for the stats panel's "Metadata" tab.

    Only real source columns (recognized by `_metadata_source_for`) are
    included -- not derived/bookkeeping fields like `level_of_service`,
    `equity_flag`, `h3_cell`, `geometry`, or the pipeline's own
    `pop_density`/`pop_workplaces_density`/`workplaces_share`/... derived columns (those
    are combinations of real source columns, not a source column
    themselves; the real inputs they're built from already get their own
    row).

    `total`: the column's plain sum, shown only for absolute (count-like)
    fields -- per explicit user request, summing a rate/share/density/
    median/mean field is not a meaningful figure, so those rows leave
    `total` blank. Uses the same `is_relative_field` naming-convention
    classifier every other selector in this module already uses.

    `average`: population-weighted mean -- `Mean(weight_column="population")`
    is this whole pipeline's own standing convention for aggregating any
    per-cell/per-polygon field (see `code/pipeline.py`'s
    `_census_geometries_with_score` and `_relative_column_stats_for_grid`),
    reused here rather than inventing a second one. Falls back to a plain
    unweighted mean when `gdf` has no `population` column at all (a study
    with no census/WorldPop population join, for whatever reason).

    `description`: pulled from pyCensus's own `global_schema.json`
    `definition` field for whichever columns have a real canonical
    (de-prefixed) match there; a column with no canonical equivalent (e.g.
    `inegi_populationCatholic`) falls back to its humanized display name
    rather than a blank cell.

    `resolution`: high, medium, low or very low (`native_resolution`); `unit_labels` gives the
    labels of units without polygons in `census_by_level`, such as precincts.

    `share_source_map` (2026-09-01, per explicit user request: "do not
    separate share and total columns... men and total, average, share, so
    we do not need a separate share column"): maps a relative share
    column's name (e.g. `male_share`) to the absolute numerator column it
    was actually computed from (e.g. `malePopulation`) -- see
    the caller's function
    that derives this from `SHARE_COLUMNS`/the same numerator/denominator
    pairs `_add_share_columns` used to materialize the share column in the
    first place. When given, a share column no longer gets its own row;
    instead its population-weighted average (already a 0-1 fraction) is
    folded into its numerator's row as a `share` percentage, so "Male
    population" carries Total + Average + Share together instead of
    "Male population" and "Male share" appearing as two disconnected rows.
    A share column with no present numerator row (e.g. a rate with no
    absolute-count counterpart on this grid, like `poverty_share`) still
    gets its own row, as before -- nothing is silently dropped.
    """
    _load_bare_sources()
    weight_col = "population" if "population" in gdf.columns else None
    weights = gdf[weight_col].to_numpy(dtype=float) if weight_col else None
    facts = Columns(gdf.columns, country, share_source_map)
    order, rows_by_col = _census_column_rows(census_by_level, country, facts, gdf, h3_by_resolution, weight_col, weights)

    _derived_column_rows(census_by_level, country, gdf, h3_by_resolution, order, rows_by_col, share_source_map, weight_col, weights)
    _apply_origins(Origins(gdf.columns, country, origins, rows_by_col, share_source_map), rows_by_col)
    _apply_facts(facts, gdf, order, rows_by_col)
    label_rows(rows_by_col.values(), {**level_labels(census_by_level), **(unit_labels or {})})

    if share_source_map:
        for share_col, (numerator_col, denominator_col) in share_source_map.items():
            share_row = rows_by_col.get(share_col)
            numerator_row = rows_by_col.get(numerator_col)
            if share_row is None or numerator_row is None:
                continue
            frac = share_row["_share_avg_fraction"]
            if frac is not None:
                numerator_row["share"] = round(frac * 100, 1)
                numerator_row["share_column"] = denominator_col
            numerator_row["share_universe"] = share_row["universe"]
            del rows_by_col[share_col]
            order.remove(share_col)

    # 2026-09-07 bug fix (live report, Beersheba): a source-prefixed real
    # census column (e.g. `cbs_population`) and an unrelated bare column
    # (e.g. `population`, always WorldPop -- see `_metadata_source_for`)
    # can independently strip/humanize to the exact SAME display name
    # ("Population") even though they're different columns with different
    # real values -- `_rename_canonical_columns` in `code/pipeline.py`
    # already refuses to MERGE them (keeps `cbs_population` prefixed
    # specifically because bare `population` already exists), but nothing
    # here accounted for that same collision when building each row's
    # display label, so both rows silently rendered under one identical
    # name with no way to tell which was which. Disambiguate generically
    # (any country/column pair, not just this one) by appending the
    # source whenever two or more rows share a name.
    name_counts: Dict[str, int] = {}
    for col in order:
        name_counts[rows_by_col[col]["name"]] = name_counts.get(rows_by_col[col]["name"], 0) + 1
    for col in order:
        row = rows_by_col[col]
        if name_counts[row["name"]] > 1:
            row["name"] = f"{row['name']} ({row['source'] or col})"
    _twins = _global_twins()
    _again: Dict[str, int] = {}
    for col in order:
        _again[rows_by_col[col]["name"]] = _again.get(rows_by_col[col]["name"], 0) + 1
    for col in order:   # still identical after adding the source: the global-schema twin of a local column
        if _again[rows_by_col[col]["name"]] > 1 and col in _twins:
            rows_by_col[col]["name"] += " \u2013 global name"

    return [
        {k: v for k, v in rows_by_col[col].items() if not k.startswith("_")}
        for col in order
    ]


def _level_name(level: str) -> str:
    """`h3_res8` -> "H3 res 8", `census_locality` -> "Census locality"."""
    text = re.sub(r"^h3_res(\d+)$", r"H3 res \1", str(level)).replace("_", " ")
    return "AGEB" if text == "ageb" else text[:1].upper() + text[1:]


def _metadata_tab_html(metadata_rows: List[Dict[str, str]]) -> str:
    """The "Metadata" tab: one row per source column (repeats of a column left out), grouped by topic.

    The page's stamp script (`transitlos.map.buildstamp`) lays the table out.
    """
    for r in metadata_rows:
        r["description"] = plain(r.get("description"))
    heads = ("Column", "Original name", "Universe", "Native level", "Resolution", "Description", "Source")
    topics: Dict[str, List[Dict]] = {}
    for r in metadata_rows:
        if not r.get("alias_of") and not str(r.get("column", "")).endswith("_universe"):
            topics.setdefault(str(r.get("topic") or "Other"), []).append(r)
    order = [t for t, _ in TEMPLATE_TOPICS]
    body = []
    for topic in sorted(topics, key=lambda t: order.index(t) if t in order else len(order)):
        body.append(f"<tr class='metaTopic'><th colspan='{len(heads)}'>{escape(topic)}</th></tr>")
        for r in topics[topic]:
            cells = (r["name"], r.get("original_name"), r.get("universe"), ", ".join(_level_name(x) for x in r.get("native_levels") or []),
                     str(r.get("resolution") or "–").capitalize(), r.get("description"), r.get("source"))
            body.append("<tr>" + "".join(f"<td{' translate=' + chr(39) + 'no' + chr(39) if i == 1 else ''}>{escape(str(v or ''))}</td>"
                                         for i, v in enumerate(cells)) + "</tr>")
    header = "<tr>" + "".join(f"<th>{h}</th>" for h in heads) + "</tr>"
    return f"""
  <div id="statsTab_metadata" class="statsTabPanel" style="display:none;">
    <div style="overflow-x:auto;max-width:100%;">
      <table style="border-collapse:collapse;font-size:12px;">
        <thead>{header}</thead>
        <tbody id="metadataTabBody">{"".join(body)}</tbody>
      </table>
    </div>
  </div>
"""
