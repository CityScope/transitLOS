"""The click / address-search popup of a MapLibre page: always the H3 stats-resolution (H3 res 8) cell under the point.

One script (`CELL_POPUP_JS`) serves the city maps and the US map. It owns the popup rendering (header with level of
service + population, a collapsible table of every statistic of the cell, and for each statistic its percentile among
all the cells of a few scopes) and delegates data access to a page-provided provider:

    window.__cellPopupProvider(lng, lat) -> Promise<null | {cell, row, scopes}>
        row    {column: value} of the res-8 cell,
        scopes [{name, pct(column, value) -> 0..100 | null}]   (e.g. County, State, Nation  /  Urban area, City core, All places)

`window.__openCellPopup(lng, lat, {expanded, title})` opens it (the geohierarchy click handler calls it before falling
back to its own per-shape popup, the address search calls it with `expanded: true` so all the stats show at once).
`percentile_helpers_js()` is the shared client-side percentile machinery (exact over an array, or interpolated in a
101-point quantile table).
"""
from __future__ import annotations

import json
from typing import Dict

from fancymaps.panels.shared import expand, shared_parts

H3_JS_CDN = "https://unpkg.com/h3-js@4.1.0/dist/h3-js.umd.js"

# Absolute column -> the relative column built from it (shown in parentheses next to the count).
SKIP_KEYS = ("h3_cell", "geometry", "county", "place", "GEOID", "geoid", "geo_id", "_i")

CELL_POPUP_JS = expand(r"""//__FM__popup#0
(function() {
  if (window.__openCellPopup) return;
  var ABS_TO_REL = __ABS_TO_REL__;
  var SKIP = {h3_cell: 1, geometry: 1, county: 1, place: 1, GEOID: 1, geoid: 1, geo_id: 1, _i: 1, level_of_service: 1, population: 1};
  var K = window.FancyMaps.popup.kit, esc = K.esc;
  function highlight(cell, geometry, tiles) { K.highlight(window.__mainMap, cell, geometry, {tiles: tiles}); }
  var one = K.single({maxWidth: '640px', className: 'cellPopup', onClose: function() { highlight(null); }});
  function fmt(v, key) { return K.number(v, key, window.__shapePopupNum); }
  function labelsFor(keys) {
    if (typeof window.__fieldLabelsFor === 'function') return window.__fieldLabelsFor(keys);
    var o = {}; keys.forEach(function(k) { o[k] = k.replace(/_/g, ' '); }); return o;
  }
  function toggleLabel(open, n) { return (open ? '&#9650; Hide' : '&#128202; Show') + ' all ' + n + ' statistics'; }

  var GROUPS = [
    ['Access & population', /density|^pop_|residents|area_m2/i],
    ['Workplaces & economy', /job|worker|labor|unemploy|income|poverty|rent|business|employ|commut|vehicle|building|wage/i],
    ['Households & housing', /household|housing|owner|renter|tenure/i],
    ['Education', /educat|school|degree|bachelor/i],
    ['Demographics', /male|female|age|under18|over65|adult|white|black|asian|native|hispanic|race|born|urban|children|elderly|population/i]
  ];
  // Commuting is matched before the generic workplaces pattern so "Car commuters" lands in its own group.
  GROUPS.splice(1, 0, ['Commuting', /commut|transit|walk|bike|car_|drive|travel/i]);
  function groupOf(key) {
    for (var i = 0; i < GROUPS.length; i++) if (GROUPS[i][1].test(key)) return GROUPS[i][0];
    return 'Other';
  }

  // ---- the clicked layer decides the popup: the census polygon (US blocks: their block group) or the H3 cell at the drawn resolution (res 8 at most) ----
  var LEVEL_NAMES = {ccaa: 'Autonomous community', province: 'Province', municipality: 'Municipality', district: 'Census district', section: 'Census section',
    state: 'State', county: 'County', place: 'Place', tract: 'Census tract', blockgroup: 'Block group', block: 'Block', nation: 'Nation'};
  var BLOCK_LEVELS = ['census_block', 'census_manzana', 'census_grid_100m', 'census_dissemination-block'];   // the finest tier: a click shows the next coarser level (these tiles keep few columns)
  (function() {
    var mm = window.__mainMap;
    if (!mm || !mm.getStyle) return;
    var go = function() { try { K.probeParents(mm, BLOCK_LEVELS, 'census_'); } catch (e) {} };
    if (mm.isStyleLoaded && mm.isStyleLoaded()) go(); else mm.once('load', go);
  })();
  // the columns a lean census level keeps out of its tiles (transitlos.map.build.census_attrs) come from small files, by the crc32 of the polygon's id
  var late = K.lateColumns('results/census_attrs');

  // the area of the statistics (the Area selector): polygons take their percentile among its cells; counts have none (a cell is not a polygon)
  var AREA_NAMES = {metro: 'UN metro area', official: 'Region', municipality: 'Municipality', core: 'UN urban core'};
  function areaScope() {
    var nat = !!window.__scopeData, k = window.__currentArea || 'metro', d = null;
    try { d = nat ? window.__scopeData('metro') : window.__getStatsData(k); } catch (e) {}
    if (!d) return null;
    return {name: nat ? window.__scopeLabel('metro') : AREA_NAMES[k], pct: function(c, v) {
      return d[c] && /_share|_rate|density|per_km2|per_capita|mean|median|^level_of_service|age|gini|index|ratio/i.test(c) ? window.__pctInArray(d[c], v) : null; }};
  }

  function featureCtx(map, f, lng, lat) {
    var sl = f.sourceLayer || (f.layer && f.layer['source-layer']) || '', props = f.properties || {}, m = /^h3_res(\d+)$/.exec(sl);
    if (m) {
      return null;   // an H3 cell: the popup of the statistics data / res-9 files (tiles keep only a few columns)
    }
    var c = /^census_(.+)$/.exec(sl);
    if (!c) return null;
    var level = c[1], geom = f.geometry;
    if (BLOCK_LEVELS.indexOf('census_' + level) >= 0) {   // blocks: always the next coarser level (the block group in the US)
      K.probeParents(map, BLOCK_LEVELS, 'census_');
      f = K.parentFeature(map, [lng, lat]);
      if (!f) return null;
      level = (f.sourceLayer || '').replace(/^census_/, ''); props = f.properties || {}; geom = f.geometry;
    }
    var gid = props.GEOID || props['_census_' + level + '_GEOID'] || '', label = LEVEL_NAMES[level] || level;
    var nm = props.name || props.NAME || props.NAMELSAD || (window.__geoNameOf && gid ? window.__geoNameOf(level, gid) : '') || gid || '';
    var area = areaScope();
    return {cell: null, layer: 'census_' + level, gid: gid, row: props, scopes: area ? [area] : [], geometry: geom, tiles: gid && f.source ? {source: f.source, layer: 'census_' + level, key: props.GEOID ? 'GEOID' : '_census_' + level + '_GEOID', value: gid} : null, title: label + (nm ? ': ' + nm : ''), subtitle: gid ? 'ID ' + gid : label};
  }

  // ---- the card: header, level of service, key figures, the scenarios and every statistic ----
  var PICK = [['density', /^(pop_density|population_per_km2_buffer_(1|2)km|population_per_km2)$/, 'People / km²'], ['workplaces', /^workplaces?_(per_km2|density)$/, 'Workplaces / km²'],
    ['income', /median_.*income|income_median|household_income/, 'Income'], ['poverty', /^poverty_share$|poverty/, 'Poverty'], ['car', /car.*share|commut.*car|drive.*share|no_vehicle|zero_vehicle/, 'Car'],
    ['transit', /transit.*share|share.*transit|public_transport/, 'Transit use'], ['rent', /rent.*share|renter/, 'Renters'], ['uni', /university_share|bachelor|degree/, 'Degree']];
  function ramp(v) { if (typeof window.__scoreRamp === 'function') { try { return window.__scoreRamp(v); } catch (e) {} } var t = Math.max(0, Math.min(1, v / 100)); return 'hsl(' + Math.round(t * 120) + ',70%,45%)'; }
  function shownKeys(row) {
    var keys = Object.keys(row).filter(function(k) { return !SKIP[k] && k.charAt(0) !== '_' && row[k] != null && isFinite(row[k]); });
    var consumed = {};
    Object.keys(ABS_TO_REL).forEach(function(a) { var r = ABS_TO_REL[a]; if (row[a] != null && row[r] != null) consumed[r] = 1; });
    return keys.filter(function(k) { return !consumed[k]; });
  }
  function hero(ctx, los, lp) {
    var fv = (typeof window.__scoreCellValue === 'function' && ctx.cell) ? window.__scoreCellValue(ctx.cell, h3.getResolution(ctx.cell)) : null;
    var delta = fv && isFinite(fv.base) && isFinite(fv.score) ? fv.score - fv.base : null, ok = los != null && isFinite(los);
    return K.hero({color: ok ? ramp(los) : '#999', text: ok ? fmt(los, 'level_of_service') : '&ndash;', label: 'Level of service', at: ok ? los : null,
      meta: (lp ? '<span title="' + esc(lp.name) + '">&uarr; ' + Math.round(lp.p) + '% &middot; ' + esc(K.short(lp.name)) + '</span>' : '') + (delta != null && Math.abs(delta) >= 0.05 ? '<span style="color:' + (delta > 0 ? '#1a8f4a' : '#c0392b') + '">' + (delta > 0 ? '+' : '') + delta.toFixed(1) + ' points vs the Base scenario</span>' : '')});
  }
  function tiles(row, keys, labels, p0) {
    var html = '', used = {};
    PICK.forEach(function(pk) {
      for (var i = 0; i < keys.length; i++) { var k = keys[i]; if (used[k] || !pk[1].test(k)) continue; used[k] = 1;
        var pp = p0(k, row[k]); html += K.tile(esc(pk[2]), fmt(row[k], k), K.bar(pp && pp.p, '#5b7ca6'), labels[k]); return; }
    });
    return '<div class="cpTiles">' + K.tile('Population', fmt(row.population, 'population'), K.bar((p0('population', row.population) || {}).p, '#5b7ca6')) + html + '</div>';
  }
  function render(ctx, opts) {
    if (window.__areaCard) return window.__areaCard(ctx, opts, {});
    var row = ctx.row, scopes = ctx.scopes || [], keys = shownKeys(row), labels = labelsFor(keys);
    K.sortByGroup(keys, GROUPS, labels, 'Other');
    var p0 = function(key, v) { for (var i = 0; i < scopes.length; i++) { var p = null; try { p = scopes[i].pct(key, v); } catch (e) {} if (p != null) return {p: p, name: scopes[i].name}; } return null; };
    var title = ctx.title || opts.title || ('Hexagon (H3 res. ' + (typeof h3 !== 'undefined' && ctx.cell ? h3.getResolution(ctx.cell) : 9) + ')');
    var body = K.statList(keys, {labels: labels, rank: function(k) { return p0(k, row[k]); }, group: groupOf,
      value: function(k) { var val = fmt(row[k], k), rel = ABS_TO_REL[k]; return rel && row[rel] != null ? val + ' <span class="cpRel">(' + fmt(row[rel], rel) + ')</span>' : val; },
      title: function(pp) { return 'Higher than ' + Math.round(pp.p) + '% of the cells of ' + esc(pp.name); }});
    return '<div class="cp">' + K.head(title, ctx.subtitle || ('H3 cell ' + ctx.cell)) + hero(ctx, row.level_of_service, p0('level_of_service', row.level_of_service)) +
      tiles(row, keys, labels, p0) + '<div class="cpScen"></div>' + K.toggle(keys.length, !!opts.expanded, body, toggleLabel) + '</div>';
  }

  // ---- open ----
  function extras(ctx, popup) { if (window.__cellPopupExtra) try { window.__cellPopupExtra(ctx, popup.getElement()); } catch (e) {} }
  function addLate(fc, opts, popup, seq) {   // a lean census level: the other columns arrive and the popup is drawn again
    late.get(fc.layer, fc.gid).then(function(extra) {
      if (!extra || !one.current(seq) || one.popup() !== popup) return;
      var row = {}; Object.keys(fc.row).forEach(function(k) { row[k] = fc.row[k]; }); Object.keys(extra).forEach(function(k) { if (row[k] == null) row[k] = extra[k]; });
      var was = popup.getElement().querySelector('.cpTableWrap'), open = !!(was && was.style.display !== 'none');
      fc.row = row; popup.setHTML(render(fc, {expanded: open || opts.expanded, title: opts.title}));
      K.wire(popup.getElement(), toggleLabel);
      extras(fc, popup);
    });
  }
  function present(map, lngLat, ctx, opts) {
    var area = ctx.cell && !window.__scopeData ? areaScope() : null;   // a cell file without the area's table: the statistics of the area
    if (area && !(ctx.scopes || []).some(function(s) { return s.name === area.name; })) ctx.scopes = [area].concat(ctx.scopes || []);
    K.addStyle('cellPopupStyle', K.CSS);
    var popup = one.show(map, lngLat, render(ctx, opts));
    highlight(ctx.cell, ctx.geometry, ctx.tiles);
    extras(ctx, popup);
    K.wire(popup.getElement(), toggleLabel);
    return popup;
  }

  window.__openCellPopup = function(lng, lat, opts) {
    opts = opts || {};
    var map = window.__mainMap;
    if (opts.feature && map && window.__lineAt && window.__lineAt(map.project([lng, lat]))) return true;   // the click is on a transit line: its card opens (mapcards.js), not the one of the place under it
    if (opts.feature && map && typeof h3 !== 'undefined') {
      var fc = featureCtx(map, opts.feature, lng, lat);
      if (fc) {
        var ticket = one.next(), popup = present(map, opts.at || [lng, lat], fc, opts);
        if (fc.layer && fc.gid) addLate(fc, opts, popup, ticket);
        return true;
      }
    }
    if (!map || typeof window.__cellPopupProvider !== 'function' || typeof h3 === 'undefined') return false;
    var p = window.__cellPopupProvider(lng, lat);
    if (!p || !p.then) return false;
    K.addStyle('cellPopupStyle', K.CSS);
    var mine = one.next();
    p.then(function(ctx) {
      if (!one.current(mine)) return;
      if (!ctx) { one.close(); return; }   // a cell with no data (outside the study area): no popup
      present(map, opts.at || [lng, lat], ctx, opts);
    }).catch(function(e) { console.warn('cell popup failed', e); });
    return true;
  };
})();
""")


def cell_popup_script(abs_to_rel: Dict[str, str]) -> str:
    """Script of the cell popup (percentiles of the clicked res-9 cell against its areas).

    Args:
        abs_to_rel: ``{absolute column: relative column}`` pairs shown together.

    Returns:
        JavaScript text.
    """
    from .popup_cells import POPUP9_JS

    return POPUP9_JS + CELL_POPUP_JS.replace("__ABS_TO_REL__", json.dumps(abs_to_rel))


# City maps: the res-8 cells of `window.__getStatsData('metro' | 'core')` (so a scenario's edits show in the level of service), percentiles
# among the urban area's cells, the city core's cells and every cell of every city (`../world_quantiles.json`, built with the combined map).
CITY_PROVIDER_JS = r"""
(function() {
  var worldQ = null, worldTried = false, worldPromise = null, indexCache = (typeof WeakMap !== 'undefined') ? new WeakMap() : null;
  function loadWorld() {
    if (worldTried) return worldPromise; worldTried = true;
    worldPromise = fetch(window.__worldQuantilesUrl || '../world_quantiles.json').then(function(r) { return r.ok ? r.json() : null; })
      .then(function(j) { worldQ = j; }).catch(function() {});
    return worldPromise;
  }
  function indexOf(d, cell) {
    var m = indexCache && indexCache.get(d.h3_cell);
    if (!m) { m = {}; d.h3_cell.forEach(function(c, k) { m[c] = k; }); if (indexCache) indexCache.set(d.h3_cell, m); }
    return m[cell];
  }
  loadWorld();
  var world9 = null, world9P = null;
  function res9(lng, lat) {
    // the city's res-9 cells (transitlos.map.popup_cells); their level of service is the one on show (a scenario, an edit, another scoring)
    if (!window.__popup9 || typeof h3 === 'undefined') return Promise.resolve(null);
    var P = window.__popup9(window.__popup9Base || 'results/popup9/');
    if (!world9P) world9P = fetch(window.__world9Url || '../world_quantiles9.json').then(function(r) { return r.ok ? r.json() : null; }).then(function(j) { world9 = j; }).catch(function() {});
    return P.row(lng, lat).then(function(o) {
      if (!o) return null;
      var live = window.__scoreCellValue && window.__scoreCellValue(o.cell, 9);
      if (live && 'level_of_service' in o.row) o.row.level_of_service = live.score;
      var NAMES9 = {metro: 'UN metro area', official: 'Region', municipality: 'Municipality', core: 'UN urban core'}, kinds = [], scopes = [];
      [window.__currentArea, 'metro', 'official', 'municipality', 'core'].forEach(function(k) { if (o.ids[k] && kinds.indexOf(k) < 0) kinds.push(k); });   // the area on show first
      return Promise.all(kinds.map(function(k) { return P.q(k + '_' + o.ids[k]); }).concat([world9P])).then(function(tabs) {
        kinds.forEach(function(k, i) { var t = tabs[i]; if (t) scopes.push({name: NAMES9[k], pct: function(c, v) { return t[c] ? window.__pctInQuantiles(t[c], v) : null; }}); });
        scopes.push({name: 'All places', pct: function(c, v) { return world9 && world9[c] ? window.__pctInQuantiles(world9[c], v) : null; }});
        return {cell: o.cell, row: o.row, scopes: scopes};
      });
    }).catch(function() { return null; });
  }
  window.__cellPopupProvider = function(lng, lat) {
    return res9(lng, lat).then(function(r) { return r || res8(lng, lat); });
  };
  function res8(lng, lat) {
    var wp = loadWorld();
    if (typeof window.__getStatsData !== 'function' || typeof h3 === 'undefined') return Promise.resolve(null);
    // every analysis area of the map (the active one first): a cell inside the official or municipal area need not be inside the UN metro area
    var NAMES = {metro: 'UN metro area', official: 'Region', municipality: 'Municipality', core: 'UN urban core'}, order = [], srcs = [];
    [window.__currentArea, 'metro', 'official', 'municipality', 'core'].forEach(function(k) { if (k && NAMES[k] && order.indexOf(k) < 0) order.push(k); });
    order.forEach(function(k) { var d = null; try { d = window.__getStatsData(k); } catch (e) {} if (d && d.h3_cell && d.h3_cell.length) srcs.push({k: k, d: d}); });
    if (!srcs.length) return Promise.resolve(null);
    var res = h3.getResolution(srcs[0].d.h3_cell[0]), cell = h3.latLngToCell(lat, lng, res), src = null, i;
    for (var a = 0; a < srcs.length && !src; a++) { var ix = indexOf(srcs[a].d, cell); if (ix !== undefined) { src = srcs[a]; i = ix; } }
    if (!src) {   // a click on a coarser circle can land on an unpopulated cell: use the nearest populated neighbour (<= 2 rings)
      var best = null, bd = 1e9, bs = null, kc = Math.cos(lat * Math.PI / 180);
      h3.gridDisk(cell, 2).forEach(function(c) {
        for (var b = 0; b < srcs.length; b++) {
          if (indexOf(srcs[b].d, c) === undefined) continue;
          var ll = h3.cellToLatLng(c), dd = (ll[0] - lat) * (ll[0] - lat) + (ll[1] - lng) * (ll[1] - lng) * kc * kc;
          if (dd < bd) { bd = dd; best = c; bs = srcs[b]; }
          break;
        }
      });
      if (best) { cell = best; src = bs; i = indexOf(bs.d, best); }
    }
    if (!src) return Promise.resolve(null);
    var row = {};
    Object.keys(src.d).forEach(function(k) { var a = src.d[k]; if (Array.isArray(a) && k !== 'h3_cell') row[k] = a[i]; });
    var scopes = [{name: NAMES[src.k], pct: function(k, v) { return src.d[k] ? window.__pctInArray(src.d[k], v) : null; }}];
    srcs.forEach(function(o) { if (o.k === 'core' && src.k !== 'core') scopes.push({name: NAMES.core, pct: function(k, v) { return o.d[k] ? window.__pctInArray(o.d[k], v) : null; }}); });
    scopes.push({name: 'All places', pct: function(k, v) { return worldQ && worldQ[k] ? window.__pctInQuantiles(worldQ[k], v) : null; }});
    return Promise.resolve(wp).then(function() { return {cell: cell, row: row, scopes: scopes}; });
  }
})();
"""


#: a click on a transit line opens the line's card (mapcards.js), not the one of the place under it (the same line as in ``__openCellPopup`` above)
LINE_FIRST = '    if (opts.feature && map && window.__lineAt && window.__lineAt(map.project([lng, lat]))) return true;   // the click is on a transit line: its card opens (mapcards.js), not the one of the place under it\n'


def refresh_popup(page: str) -> str:
    """The baked page with the current source of the cell reader and of the city popup's provider, and one phone layout (a page needs no new bake for them)."""
    from .buildstamp import one_phone_layout
    from .popup_cells import POPUP9_JS

    page = one_phone_layout(page)

    def swap(text: str, start: str, new: str) -> str:
        a = text.find(start)
        if a < 0:
            return text
        b = text.index("\n})();", a) + len("\n})();")
        return text[:a] + new.strip() + text[b:]

    newer = "/* CellTable: the browser side"     # a page baked with the cell reader: both blocks end where the second one does
    for head, hook in (("    function __openStopPopup(e) {\n", "      if (window.__stopCard) return window.__stopCard(e);\n"), ("  function render(ctx, opts) {\n", "    if (window.__areaCard) return window.__areaCard(ctx, opts, {});\n"),
                       ("    opts = opts || {};\n    var map = window.__mainMap;\n", LINE_FIRST)):
        if head + hook not in page:   # the cards of the scoring pages (web/frontend/mapcards.js)
            page = page.replace(head, head + hook, 1)
    page = swap(page, newer if newer in page else "(function() {\n  if (window.__popup9) return;", POPUP9_JS)
    page = swap(page, "(function() {\n  var worldQ = null", CITY_PROVIDER_JS)
    return _with_popup_parts(page)


def _with_popup_parts(page: str) -> str:
    """The page with the current shared popup parts ahead of its cell popup (the map cards use them): an older copy is replaced."""
    parts, kit, end = "".join(shared_parts("popup")), "var K = P.kit = {};", "\n})(typeof window !== 'undefined' ? window : globalThis);"
    k = page.find(kit)
    if k >= 0:
        a, b = page.rfind("(function (root) {", 0, k), page.index(end, k) + len(end)
        c = page.rfind("/* Popup parts: FancyMaps.popup.kit.", 0, a)
        new = "" if page.find(kit, b) >= 0 else parts.strip()      # the provider of the cell popup may bring its own, current one
        return page[:a if c < 0 or a - c > 400 else c] + new + page[b:].lstrip("\n" if not new else "")
    at = page.find("  if (window.__openCellPopup) return;")
    start = page.rfind("(function() {", 0, at) if at >= 0 else -1
    if start < 0:
        return page
    return page[:start] + "".join(shared_parts("popup")) + page[start:]
