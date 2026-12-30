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
    display_field_name,
    field_label,
    field_unit_suffix,
    is_relative_field,
)
from .sources import (
    BARE_COLUMN_SOURCE_PREFIX,
    _METADATA_SOURCE_INFO,
    _PIPELINE_DERIVED_DESCRIPTIONS,
    _global_schema_definitions,
    _infer_bare_prefix,
    _load_bare_sources,
    _metadata_source_for,
    _per_country_schema_definitions,
    _per_country_schema_originals,
    _source_prefix_for,
    strip_source_prefix,
)
from .origins import Origins
from .zoom_levels import (
    _derived_native_levels,
)




def _info_only_meta(fields: Iterable[str], metadata_rows: Optional[List[dict]]) -> Dict[str, Dict[str, str]]:
    """Info-button metadata for every map field that has no metadata row (shares folded into their count's row, derived rates)."""
    have = {r.get("column") for r in metadata_rows or []}
    out: Dict[str, Dict[str, str]] = {}
    for col in fields:
        if col in have:
            continue
        logical = strip_source_prefix(col)
        source = _metadata_source_for(col)[0] or ("WorldPop" if col.startswith("worldpop_") else "Derived by this study")
        label = field_label(col)
        desc = _PIPELINE_DERIVED_DESCRIPTIONS.get(logical) or _describe_column(col, label, source, logical)
        out[col] = {"name": label, "source": source, "level": "", "description": desc, "unit": (field_unit_suffix(col).strip(" ()")), "original": col}
    return out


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
    for col in gdf.columns:
        if col in rows_by_col or col in _non_fields or col in _FIELD_EXCLUDE or str(col).startswith("_") or _metadata_source_for(col)[0]:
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
        if alias_local is not None and base_row is not None:
            description = (f"{_describe_column(col, label, source, logical)} Same values as {field_label(alias_local)}, repeated under the shared "
                           "(global) name used on every map.")
        elif logical in _PIPELINE_DERIVED_DESCRIPTIONS:
            description = _PIPELINE_DERIVED_DESCRIPTIONS[logical]
        elif num_den:
            description = (f"Share of {field_label(num_den[0])} in {field_label(num_den[1])} (derived: {field_label(num_den[0])} / {field_label(num_den[1])}); "
                           "recomputed from the resampled counts at every level and shown as a percentage.")
        elif col.endswith("_density"):
            description = f"{field_label(base_col)} per square kilometre of cell area (derived)."
        else:   # pattern / global-schema / pipeline-family description (transitlos.map.col_describe)
            description = _describe_column(col, label, source, logical)
        resampled_levels: List[str] = []
        if h3_by_resolution:
            resampled_levels += [f"h3_res{res}" for res in sorted(h3_by_resolution) if col in h3_by_resolution[res].columns]
        if census_by_level:
            resampled_levels += [f"census_{lvl}" for lvl in census_by_level if col in census_by_level[lvl].columns]
        original = (base_row["original_name"] if (alias_local is not None and base_row is not None) else f"{field_label(num_den[0])} / {field_label(num_den[1])}" if num_den else (f"{field_label(base_col)} / cell area" if col.endswith("_density") and base_col else col))
        order.append(col)
        rows_by_col[col] = {
            "name": label, "column": col, "original_name": original, "source": source, "country": country, "level": level,
            "native_levels": _derived_native_levels(num_den, base_row, level, rows_by_col),
            "resampled_levels": resampled_levels,
            "total": None, "mean": avg, "share": None, "share_column": None,
            "unit": (field_unit_suffix(col).strip(" ()")) or ("count" if not is_relative else ""),
            "weight_column": weight_col or "(unweighted)", "description": description,
            "_share_avg_fraction": avg if is_relative else None,
        }


def _census_column_rows(census_by_level: Optional[Dict[str, gpd.GeoDataFrame]], country: Optional[str], definitions: Dict[str, str], gdf: gpd.GeoDataFrame,
        h3_by_resolution: Dict[int, gpd.GeoDataFrame], per_country_definitions: Dict[Tuple[str, str], str], per_country_originals: Dict[Tuple[str, str], str], weight_col:
        Optional[str], weights: Optional[np.ndarray]) -> Tuple[List[str], Dict[str, Dict[str, object]]]:
    """Rows of the census and WorldPop columns."""
    rows_by_col: Dict[str, Dict[str, object]] = {}
    order: List[str] = []
    for col in gdf.columns:
        if col in _FIELD_EXCLUDE:   # columns kept off the map (duplicates, bookkeeping) get no metadata row either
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
        prefix = _source_prefix_for(col)
        description = (
            definitions.get(logical)
            or per_country_definitions.get((prefix, logical))
            or _PIPELINE_DERIVED_DESCRIPTIONS.get(logical)
            or display_field_name(col)
        )
        if _description_is_weak(description, field_label(col)):
            description = _describe_column(col, field_label(col), source, logical)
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
            "original_name": per_country_originals.get((prefix, logical)) or col,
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


def _column_metadata_rows(
    gdf: gpd.GeoDataFrame,
    share_source_map: Optional[Dict[str, Tuple[str, str]]] = None,
    h3_by_resolution: Optional[Dict[int, "gpd.GeoDataFrame"]] = None,
    census_by_level: Optional[Dict[str, "gpd.GeoDataFrame"]] = None,
    country: Optional[str] = None,
    origins: Optional[Dict[str, Tuple[str, str]]] = None,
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

    `share_source_map` (2026-09-01, per explicit user request: "do not
    separate share and total columns... men and total, average, share, so
    we do not need a separate share column"): maps a relative share
    column's name (e.g. `male_share`) to the absolute numerator column it
    was actually computed from (e.g. `malePopulation`) -- see
    `code.pipeline._share_column_sources`, the CS_transitLOS-level function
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
    definitions = _global_schema_definitions()
    per_country_definitions = _per_country_schema_definitions()
    per_country_originals = _per_country_schema_originals()
    order, rows_by_col = _census_column_rows(census_by_level, country, definitions, gdf, h3_by_resolution, per_country_definitions, per_country_originals, weight_col, weights)

    _derived_column_rows(census_by_level, country, gdf, h3_by_resolution, order, rows_by_col, share_source_map, weight_col, weights)
    _apply_origins(Origins(gdf.columns, country, origins, rows_by_col, share_source_map), rows_by_col)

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


def _metadata_tab_html(metadata_rows: List[Dict[str, str]]) -> str:
    """Static HTML table for the "Metadata" tab: one row per real census/WorldPop column.

    Rendered directly in Python (unlike Distribution/Regression/ANOVA, which
    recompute live from `window.__statsData` in JS) because this data --
    source, resolution level, total, weighted average, unit, weight column,
    description -- is fixed at build time for a real per-city map and never
    varies with the metro/core area toggle or a scenario edit the way a
    live per-cell statistic would; see `_column_metadata_rows` for how each
    field is derived.
    """
    # Fixed PIXEL widths, not percentages: a percentage colgroup under
    # `table-layout:fixed` always squeezes to fit whatever container width
    # is available, so the table can never actually overflow -- exactly the
    # bug behind "need a horizontal scrollbar so the table can take much
    # more space" (there was nothing for `overflow-x:auto` on the wrapper
    # div to ever trigger). Pixel widths give the table a real total width
    # that exceeds the panel on any reasonably-populated map, so the
    # scrollbar appears and every column gets genuine breathing room.
    colgroup = (
        "<colgroup>"
        "<col style='width:150px;'>"  # Column
        "<col style='width:130px;'>"  # Original name
        "<col style='width:110px;'>"  # Source
        "<col style='width:70px;'>"  # Country
        "<col style='width:90px;'>"  # Total
        "<col style='width:90px;'>"  # Mean
        "<col style='width:70px;'>"  # Share
        "<col style='width:110px;'>"  # Share column
        "<col style='width:60px;'>"  # Unit
        "<col style='width:110px;'>"  # Weight column
        "<col style='width:100px;'>"  # Native levels
        "<col style='width:120px;'>"  # Resampled levels
        "<col style='width:420px;'>"  # Description (largest -- the main content column)
        "</colgroup>"
    )
    # Border/padding shared by every header and body cell except the last
    # column (Description), which gets no right-border since it's the table
    # edge; "black lines" per user request -> a clearly visible dark
    # separator, not the previous near-invisible `#eee` row divider.
    _COL_BORDER = "border-right:1px solid #333;"
    _CELL_PAD = "padding:4px 8px;"
    # Cells whose content can run long get ellipsis-truncate-with-title so a
    # long value can't blow out the fixed table layout; Description (last
    # column, `min-width:260px`, most free space) wraps instead since
    # truncating the one column whose whole point is to be read isn't useful.
    _TRUNCATE = "white-space:nowrap;overflow:hidden;text-overflow:ellipsis;"

    def _th(label: str, align: str, last: bool = False) -> str:
        border = "" if last else _COL_BORDER
        return f"<th style='text-align:{align};{_CELL_PAD}{border}'>{label}</th>"

    header = (
        "<tr>"
        + _th("Column", "left")
        + _th("Original name", "left")
        + _th("Source", "left")
        + _th("Country", "left")
        + _th("Total", "right")
        + _th("Mean", "right")
        + _th("Share", "right")
        + _th("Share column", "left")
        + _th("Unit", "left")
        + _th("Weight column", "left")
        + _th("Native levels", "left")
        + _th("Resampled levels", "left")
        + _th("Description", "left", last=True)
        + "</tr>"
    )

    def _fmt_num(v: Optional[float], suffix: str = "") -> str:
        return "" if v is None else f"{v:,.2f}{suffix}"

    def _td(text: str, extra: str = "", truncate: bool = True, title: str = None) -> str:
        style = _CELL_PAD + _COL_BORDER + extra
        if truncate:
            style += _TRUNCATE
        title_attr = f" title='{escape(title if title is not None else text)}'" if truncate else ""
        return f"<td style='{style}'{title_attr}>{text}</td>"

    def _row(r: Dict) -> str:
        def _level_name(x: str) -> str:   # h3_res8 -> "H3 res 8", census_locality -> "Census locality"
            x = re.sub(r"^h3_res(\d+)$", r"H3 res \1", str(x))
            return x[:1].upper() + x[1:].replace("_", " ") if not x.startswith("H3") else x
        native_levels = ", ".join(_level_name(x) for x in (r.get("native_levels") or []))
        resampled_levels = ", ".join(_level_name(x) for x in (r.get("resampled_levels") or []))
        _orig = str(r.get("original_name") or "")
        _orig = ", ".join(field_label(t) if re.match(r"^(age_structures|worldpop|acs|dhc|lodes|ba|statcan|ine|cbs|destatis|sii|pop_workplaces)_", t) else t
                          for t in (x.strip() for x in _orig.split(","))) if _orig else ""
        _orig = "" if _orig == r.get("column") else _orig   # only a real source field name; the database name is not repeated here
        _share_col = r.get("share_column")
        _weight = str(r["weight_column"])
        description = str(r["description"])
        cells = [
            _td(escape(str(r["name"])), extra="font-weight:600;"),
            _td(escape(_orig)).replace("<td", "<td translate='no'", 1),
            _td(escape(str(r["source"]))),
            _td(escape(str(r.get("country") or ""))),
            _td(escape(_fmt_num(r.get("total"))), extra="text-align:right;"),
            _td(escape(_fmt_num(r.get("mean"))), extra="text-align:right;"),
            _td(escape(_fmt_num(r.get("share"), "%")), extra="text-align:right;"),
            _td(escape(field_label(_share_col) if _share_col else "")),
            _td(escape(str(r["unit"]))),
            _td(escape(field_label(_weight) if _weight in ("population",) or "_" in _weight else _weight)),
            _td(escape(native_levels)),
            _td(escape(resampled_levels)),
            # Description: last column, no right-border, wraps instead of
            # truncating -- it's the one column meant to be read in full.
            f"<td style='{_CELL_PAD}color:#555;white-space:normal;word-break:break-word;min-width:260px;'>{escape(description)}</td>",
        ]
        return "<tr style='border-top:1px solid #333;'>" + "".join(cells) + "</tr>"

    body = "".join(_row(r) for r in metadata_rows)
    return f"""
  <div id="statsTab_metadata" class="statsTabPanel" style="display:none;">
    <div style="overflow-x:auto;overflow-y:visible;max-width:100%;">
      <table style="width:max-content;min-width:100%;table-layout:fixed;border-collapse:collapse;border:1px solid #333;font-size:11px;">
        {colgroup}
        <thead>{header}</thead>
        <tbody id="metadataTabBody">{body}</tbody>
      </table>
    </div>
  </div>
"""
