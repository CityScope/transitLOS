/* "Scoring" tab of the  maps (country and city maps): the normal map (same page, tiles and tabs) whose scoring tab (in place of the map's own
 * "Scoring funcs") recomputes the level of service in the browser with any scoring variant (fitted presets, or curves edited by hand) and recolours the H3 cells.
 *
 * Data: one folder per area (a US state, a city; transitlos.web.export) under SCORE_CFG.base: station profiles (stop_*.bin), the
 * stations of every cell (cell_station.bin / cell_dist.bin), cell centres (cell_geom.bin) and counts (cell_counts.bin, population first).
 * Scoring: Scoring (score.js, the same formulas as transitlos.scoring.params). Cells: the area's own resolution R (meta.cell_res: 10 in the US,
 * 11 in the cities; res 8 for far cells); the map's other resolutions: finer cells take their res-R / res-8 parent's value, coarser ones the
 * population-weighted mean of the cells inside.
 * Only the cells drawn on screen are recoloured (after every move), through the map's own `access_override` feature-state.
 */
(function () {
  const CFG = window.SCORE_CFG || { base: 'data/', presets: 'presets.json', maxStates: 3, minZoom: 6 };
  /* an area whose first view is wider than the minimum zoom (Shanghai) works from that view on: the top bar needs its numbers at once */
  (function () {
    const t = setInterval(() => {
      const m = window.__mainMap || window.__map; if (!m) return; clearInterval(t);
      const fit = () => { const z = m.getZoom(); if (z > 3 && z < CFG.minZoom) CFG.minZoom = Math.floor(z * 2) / 2; };   // the zoom of the first view (the fit of the area), not the default before it
      if (m.loaded() && !m.isMoving()) setTimeout(fit, 1500); else m.once('idle', () => setTimeout(fit, 1500));
    }, 200);
  })();
  const STOPS = ['#a50026', '#d73027', '#f46d43', '#fdae61', '#fee08b', '#ffffbf', '#d9ef8b', '#a6d96a', '#66bd63', '#1a9850', '#006837'];
  const DIV = ['#2166ac', '#67a9cf', '#d1e5f0', '#f7f7f7', '#fddbc7', '#ef8a62', '#b2182b'];
  let INDEX = null, PRESETS = [], params = null, defaults = null, mode = 'score', states = {}, order = [], painted = new Map(), busy = false, statusEl = null, editorBuilt = false;
  const $ = (id) => document.getElementById(id);
  function hex2rgb(h) { h = h.replace('#', ''); return [0, 2, 4].map((i) => parseInt(h.substr(i, 2), 16)); }
  function ramp(stops, t) { t = Math.max(0, Math.min(1, isFinite(t) ? t : 0)); const x = t * (stops.length - 1), i = Math.min(Math.floor(x), stops.length - 2), f = x - i;
    const a = hex2rgb(stops[i]), b = hex2rgb(stops[i + 1]); return 'rgb(' + [0, 1, 2].map((k) => Math.round(a[k] + (b[k] - a[k]) * f)).join(',') + ')'; }
  const colour = (v, d) => mode === 'diff' ? ramp(DIV, 0.5 - Math.max(-30, Math.min(30, v - d)) / 60) : ramp(STOPS, v / 100);
  /* the big arrays are stored gzipped (`<name>.bin.gz`: the server does not compress .bin) and unpacked here; a plain .bin is the fallback */
  async function bin(path, T) {
    if (window.DecompressionStream) {
      try { const g = await fetch(path + '.gz'); if (g.ok) return new T(await new Response(g.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()); } catch (e) { /* plain file below */ }
    }
    const r = await fetch(path); if (!r.ok) throw new Error(path + ' ' + r.status); return new T(await r.arrayBuffer());
  }
  function status(t) { /* no explanatory text on the map */ }

  /* A device that cannot hold millions of cells (a phone, little memory, few cores) never loads the full data */
  const capable = () => !/Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || '') && (navigator.deviceMemory || 8) >= 4 && (navigator.hardwareConcurrency || 8) > 2;
  /* sample: the small weighted sample of the area (sample/, written with the map): every cell stands for many, its counts are their sums; all the figures of the panels come from it */
  async function loadState(st, sample) {
    const base = CFG.base + st.path; let p = base, meta = null, isSample = false;
    if (sample) { try { const r = await fetch(base + 'sample/meta.json'); if (r.ok) { meta = await r.json(); p = base + 'sample/'; isSample = true; } } catch (e) { /* no sample: the whole area */ } }
    if (!meta) meta = await (await fetch(base + 'meta.json')).json();
    const sp = base;   // the stop files are shared by the sample and the whole area
    const sll = await bin(sp + 'stop_lonlat.bin', Float32Array).catch(() => null);
    const [md, hh, vv, np, cst, cdist, geom, counts, idb, cellClass] = await Promise.all([bin(sp + 'stop_mode.bin', Int8Array), bin(sp + 'stop_h.bin', Float32Array), bin(sp + 'stop_v.bin', Float32Array),
      bin(sp + 'stop_np.bin', Int32Array), bin(p + 'cell_station.bin', Int32Array), bin(p + 'cell_dist.bin', Uint16Array), meta.has_ll ? bin(p + 'cell_ll.bin', Float32Array) : bin(p + 'cell_geom.bin', Float32Array),
      meta.count_columns && meta.count_columns.length ? bin(p + 'cell_counts.bin', Float32Array) : Promise.resolve(new Float32Array(0)),
      meta.has_ids ? bin(p + 'cell_h3.bin', BigUint64Array) : Promise.resolve(null),
      meta.has_class ? bin(p + 'cell_class.bin', Uint8Array) : Promise.resolve(null)]);   // the cells' H3 ids come with the data (computing 1-2 million of them took seconds)
    const nc = meta.nc, ncol = (meta.count_columns || []).length, ids = new Array(nc), res = new Int8Array(nc), pop = new Float32Array(nc);
    const cx = new Float32Array(nc), cy = new Float32Array(nc);   // cell centres (the map editor places new stations' cells with them)
    const R = meta.cell_res || 10;
    for (let c = 0; c < nc; c++) {   // H3 id from the cell centre; resolution from the centre-vertex distance (res 10 ~ 75 m, res 11 ~ 28 m, res 8 ~ 530 m)
      const ll = !!meta.has_ll, lon = ll ? geom[c * 2] : geom[c * 14], lat = ll ? geom[c * 2 + 1] : geom[c * 14 + 1];
      if (ll && idb) res[c] = Number((idb[c] >> 52n) & 15n);   // the resolution is in the id itself
      else { const dx = (geom[c * 14 + 2] - lon) * Math.cos(lat * Math.PI / 180) * 111320, dy = (geom[c * 14 + 3] - lat) * 110574; res[c] = Math.hypot(dx, dy) > 200 ? 8 : R; }
      ids[c] = idb ? idb[c].toString(16) : h3.latLngToCell(lat, lon, res[c]); pop[c] = ncol ? counts[c * ncol] : 1; cx[c] = lon; cy[c] = lat;
    }
    const D = { sll, meta, R, md, hh, vv, np, cst, cdist, nc, ids, res, pop, cx, cy, cellClass, idw: idb ? new Uint32Array(idb.buffer, idb.byteOffset, 2 * nc) : null, counts, ncol, path: base, sample: isSample, S: meta.S, P: meta.P, K: meta.K, ss: new Float32Array(meta.S * meta.P), los: new Float32Array(nc), def: new Float32Array(nc) };
    if (meta.has_units) Object.assign(meta, await fetch(p + 'units.json').then((r) => r.json()));
    if (meta.bg_ids) {   // census units under the cells (block group, tract; counties and the state from the block-group ids)
      const [cbg, ctr] = await Promise.all([bin(p + 'cell_bg.bin', Int32Array), bin(p + 'cell_tract.bin', Int32Array)]);
      D.cbg = cbg; D.ctr = ctr; D.bgIds = meta.bg_ids; D.trIds = meta.tract_ids;
      try { D.cellOff = await bin(p + 'cell_off.bin', Float32Array); } catch (e) { D.cellOff = null; }   // the shift of the cell's share by its unit's density and census
    }
    if (!defaults) { defaults = JSON.parse(JSON.stringify(meta.params)); if (!params) params = JSON.parse(JSON.stringify(defaults)); }
    if (!editorBuilt) { editorBuilt = true; buildEditor(); }
    score(D, defaults, D.def);
    return D;
  }
  function score(D, p, out) {
    const S = Scoring.prepare(p);
    Scoring.stopScores(S, D.md, D.hh, D.vv, D.S * D.P, D.ss);
    Scoring.cellScores(S, D.cst, D.cdist, D.nc, D.K, D.P, D.np, D.md, D.ss, out, null);
    if (out === D.los && D.edit) D.edit.afterCells(S, out);   // the map editor's new stations
  }
  /* the sums of every level again from the new scores, in place: cell -> its entry, then each level into the one above (the links of the first build) */
  function refreshAggregate(D) {
    for (const lv of D.aggLevels) for (let i = 0; i < lv.length; i++) { const a = lv[i]; a[0] = 0; a[1] = 0; a[2] = 0; }
    const pop = D.pop, los = D.los, def = D.def, ce = D.cellEntry, n = D.nc;
    for (let c = 0; c < n; c++) { const a = ce[c]; if (!a) continue; const w = pop[c] > 0 ? pop[c] : 1e-6; a[0] += w * los[c]; a[1] += w * def[c]; a[2] += w; }
    for (const lv of D.aggLevels) for (let i = 0; i < lv.length; i++) { const a = lv[i], p = a[3]; if (p) { p[0] += a[0]; p[1] += a[1]; p[2] += a[2]; } }
    if (D.cenRef) {
      const ents = D.cenEntries; for (let i = 0; i < ents.length; i++) { const a = ents[i]; a[0] = 0; a[1] = 0; a[2] = 0; }
      const cr = D.cenRef;
      for (let c = 0; c < n; c++) { const L = cr[c]; if (!L) continue; const w = pop[c] > 0 ? pop[c] : 1e-6, x = w * los[c], y = w * def[c]; for (let k = 0; k < L.length; k++) { const a = L[k]; a[0] += x; a[1] += y; a[2] += w; } }
    }
  }
  /* per area: value of every map cell (res r) -> {v, d}: res >= R from the res-R (else res-8) parent, coarser from the population-weighted
   * mean of the  cells inside. Rebuilt after every recompute. */
  function aggregate(D) {
    if (D.aggLevels) { refreshAggregate(D); return; }   // the cells, their parents and the census units do not change: only the sums are made again (no maps, no parent lookups)
    D.vR = new Map(); D.v8 = new Map(); D.agg = {};
    for (let c = 0; c < D.nc; c++) (D.res[c] === D.R ? D.vR : D.v8).set(D.ids[c], c);
    // level r-1 and above are sums of the level below (the sums add up): one parent lookup per cell for the finest level, then one per cell of that level (7x fewer each time)
    // every entry of a level is [sum of score x people, sum of deficit x people, people, entry of the level above]: the link to the parent is kept, so an edit adds its change to a cell's
    // entry and walks up the links (no cell-id strings are parsed again after the first build)
    const add = (acc, k, a0, a1, a2) => { let a = acc.get(k); if (a) { a[0] += a0; a[1] += a1; a[2] += a2; } else { a = [a0, a1, a2, null]; acc.set(k, a); } return a; };
    D.cellEntry = new Array(D.nc).fill(null);
    let prev = null;
    for (let r = D.R - 1; r >= 3; r--) {
      const acc = new Map();
      for (let c = 0; c < D.nc; c++) {
        const rc = D.res[c], w = D.pop[c] > 0 ? D.pop[c] : 1e-6;
        if (rc === r) D.cellEntry[c] = add(acc, D.ids[c], w * D.los[c], w * D.def[c], w);                                       // a coarse cell of exactly this resolution
        else if (r === D.R - 1 && rc === D.R) D.cellEntry[c] = add(acc, h3.cellToParent(D.ids[c], r), w * D.los[c], w * D.def[c], w);   // finest level: from the cells
      }
      if (prev) for (const [k, a] of prev) a[3] = add(acc, h3.cellToParent(k, r), a[0], a[1], a[2]);
      D.agg[r] = acc; prev = acc;
    }
    D.census = {};
    if (D.cbg) {
      const us = !D.meta.unit_label || D.meta.unit_label === 'Census block group';   // counties and the state are read off US block-group ids
      D.cenRef = new Array(D.nc).fill(null);   // the entries a cell belongs to (block group, tract, county, state): an edit updates them without looking ids up
      const add = (lvl, k, c) => { if (!k) return; const m = D.census[lvl] || (D.census[lvl] = new Map()); const a = m.get(k) || [0, 0, 0], w = D.pop[c] > 0 ? D.pop[c] : 1e-6;
        a[0] += w * D.los[c]; a[1] += w * D.def[c]; a[2] += w; m.set(k, a); (D.cenRef[c] || (D.cenRef[c] = [])).push(a); };
      for (let c = 0; c < D.nc; c++) {
        const g = D.cbg[c] >= 0 ? D.bgIds[D.cbg[c]] : null, t = D.ctr[c] >= 0 ? D.trIds[D.ctr[c]] : null;
        add('blockgroup', g, c); add('tract', t, c); if (g && us) { add('county', g.slice(0, 5), c); add('state', g.slice(0, 2), c); }
      }
    }
    D.aggLevels = Object.keys(D.agg).map(Number).sort((a, b) => b - a).map((r) => Array.from(D.agg[r].values()));   // finest level first
    D.cenEntries = Object.keys(D.census).map((l) => Array.from(D.census[l].values())).flat();
  }
  function censusValue(level, id) {
    for (const name of order) {
      const D = states[name]; const m = D && D.census && D.census[level]; const a = m && m.get(id);
      if (a && a[2] > 0) return [a[0] / a[2], a[1] / a[2]];
    }
    return null;
  }
  /* the units of the zoomed-out map (H3 resolution 8 and lower): a few cells each, made with the map (usample.js); an edit of the map's cells (the editor) is drawn from the cells themselves */
  const uOn = (r) => r <= 8 && !!window.__uSample && __uSample.has(r);
  let uBusy = false, uKey = '';
  /* the stop profiles when an edit or a scenario has changed them, else null (the map's own: its baked scores hold); `version` tells one change from another */
  function editedProfiles(D) {
    if (!D || !D.hh) return null;
    let h = 2166136261; const mix = (a) => { const u = new Uint32Array(a.buffer, a.byteOffset, a.byteLength >> 2); for (let i = 0; i < u.length; i++) h = Math.imul(h ^ u[i], 16777619); };
    mix(D.hh); mix(D.vv); mix(D.np); const E = D.edit, fresh = !!(E && E.hasNewStations && E.hasNewStations());
    for (let i = 0; i < D.md.length; i++) h = Math.imul(h ^ (D.md[i] + 2), 16777619);
    if (D.profHash === undefined) { D.profHash = h; return null; }
    if (h === D.profHash) return null;
    return { md: D.md, hh: D.hh, vv: D.vv, np: D.np, S: D.S, P: D.P, version: h, after: fresh ? E.afterRows : null };
  }
  async function uPrep() {   // the sample's unit means under the scoring and the stop profiles on show (the scenario's headways when one is loaded)
    const U = window.__uSample; if (!U || !params || !defaults) return false;
    const pr = order.length ? editedProfiles(focusState()) : null;
    const T = window.__uTiles, m = window.__mainMap || window.__map;
    if (T && T.ready && m && m.getZoom() >= 10) { const bb = m.getBounds(); await T.prepare({ west: bb.getWest(), east: bb.getEast(), south: bb.getSouth(), north: bb.getNorth() }, params, defaults, pr); }
    return U.prepare(params, defaults, pr, PRESETS);
  }
  const tilesOn = () => !!(window.__uTiles && __uTiles.ready) && !!(window.__uSample && __uSample.ready);
  function valueOf(id, r) {
    if (uOn(r)) { const u = __uSample.value(id, r); if (u) return u; }
    if (r >= 9 && window.__uTiles && __uTiles.ready) { const u = __uTiles.value(id, r); if (u) return u; }   // the cells of the tiles on screen, scored here
    for (const name of order) {
      const D = states[name]; if (!D || !D.vR) continue;
      if (r >= D.R) { let c = D.vR.get(r === D.R ? id : h3.cellToParent(id, D.R)); if (c === undefined) c = D.v8.get(h3.cellToParent(id, 8)); if (c !== undefined) return [D.los[c], D.def[c]]; continue; }
      const a = D.agg[r] && D.agg[r].get(id);
      if (a && a[2] > 0) return [a[0] / a[2], a[1] / a[2]];
      if (r > 8) { const c = D.v8.get(h3.cellToParent(id, 8)); if (c !== undefined) return [D.los[c], D.def[c]]; }
    }
    return null;
  }
  /* a cell the  table does not list (no station reaches it, or nobody lives there) takes the value of the first coarser cell that has one: the same for the hexagons, the circles and the buildings */
  function valueFb(id, r) { let v = valueOf(id, r); for (let q = r - 1; !v && q >= 5; q--) if (q !== 6) v = valueOf(h3.cellToParent(id, q), q); return v; }   // the rule of the baked colours (transitlos.web.bake: the map's resolutions, coarser and coarser)
  function cellLayers(m) { return (m.getStyle().layers || []).filter((l) => /^(hexagons|circles):h3_\d+|^census:census_(blockgroup|tract|county|state)/.test(l.source || '') && (l.type === 'fill' || l.type === 'circle' || (l.metadata && l.metadata.circle_symbol))).map((l) => l.id); }
  /* A cell that has no  colour yet (a tile just loaded after a zoom or a move) must not show the map's baked score: while the  scores are on, the layers' fallback colour is transparent and the
     cells get their colour at once when their tile arrives (sourcedata); the original colours come back when the  scores are off */
  /* The colours of the map itself (the scores baked into its tiles) show while the scoring is the one the page opens with and nothing is edited: nothing is loaded or computed then */
  const same = () => !!defaults && !!params && JSON.stringify(params) === JSON.stringify(defaults);
  /* the tiles carry one score column per preset the build baked (CFG.bakedCols: preset name -> column): the preset the scoring equals, if any */
  const bakedCol = () => { if (!CFG.baked || !params) return null; const cols = CFG.bakedCols || {}; for (const p of PRESETS) if (cols[p.name] && JSON.stringify(p.params) === JSON.stringify(params)) return cols[p.name]; return defaults && JSON.stringify(params) === JSON.stringify(defaults) ? (cols[PRESETS[0] && PRESETS[0].name] || 'level_of_service') : null; };
  const cbOn = () => !!window.__colorBy && window.__colorBy !== 'level_of_service';   // Color by (score_colorby.js): a column or a difference instead of the level of service
  const colsOn = () => !!window.__colorCols && window.__colorCols.is(window.__colorBy);   // colorcols.js paints a census column
  const isMap = () => !cbOn() && (mode === 'map' || (mode === 'score' && !!CFG.baked && !window.__scoreEditOn && !!bakedCol()));
  const origFill = new Map();
  /* the layers colour by the score column of the first preset; another baked preset swaps the column in the same expression */
  function useColumn(m, col) {
    const ids = (m.getStyle().layers || []).filter((l) => /^(hexagons|circles):h3_\d+|^census:census_/.test(l.source || '') && (l.type === 'fill' || l.type === 'circle' || (l.type === 'symbol' && l.metadata && l.metadata.circle_symbol))).map((l) => l.id);
    for (const id of ids) {
      const l = m.getLayer(id); if (!l) continue;
      const prop = l.type === 'fill' ? 'fill-color' : l.type === 'symbol' ? 'icon-color' : 'circle-color';
      const g = guarded.get(id), cur = g ? g[1] : m.getPaintProperty(id, prop);
      if (!origFill.has(id)) { if (!Array.isArray(cur) || JSON.stringify(cur).indexOf('"level_of_service"') < 0) continue; origFill.set(id, JSON.stringify(cur)); }
      const next = JSON.parse((window.ColorCols ? ColorCols.recolour(origFill.get(id)) : origFill.get(id)).split('"level_of_service"').join('"' + col + '"'));
      if (g) g[1] = next; else if (JSON.stringify(cur) !== JSON.stringify(next)) m.setPaintProperty(id, prop, next);   // the same colours again would redraw the map, and this runs whenever it comes to rest
    }
  }
  const needsData = () => !isMap() || !!window.__scoreEditOn || window.__statsTab === 'ranking';
  const guarded = new Map();
  const FS_EXPR = JSON.stringify(['feature-state', 'access_override']), GUARD_EXPR = JSON.stringify(['coalesce', ['feature-state', 'access_override'], 'rgba(0,0,0,0)']);
  const guardedAs = new Map();   // layer -> the colours it has while its cells wait for their values
  function waiting() {   // the layer's own colours over the baked score, read through the curve of the scoring on show (sdb_scoring.js): a cell is never without colour
    if (cbOn()) return GUARD_EXPR; if (mode === 'diff') return JSON.stringify(['coalesce', ['feature-state', 'access_override'], ramp(DIV, 0.5)]);
    const e = window.__uSample && __uSample.colours && __uSample.colours((CFG.bakedCols || {})[PRESETS[0] && PRESETS[0].name] || 'level_of_service', (v) => ramp(STOPS, v / 100)); return e ? JSON.stringify(e) : GUARD_EXPR;
  }
  function guard(m, on) {
    for (const id of cellLayers(m)) {
      const l = m.getLayer(id); if (!l) continue;
      const prop = l.type === 'fill' ? 'fill-color' : l.type === 'symbol' ? 'icon-color' : 'circle-color';
      if (on) {
        if (guarded.has(id)) { const w = waiting(); if (w !== guardedAs.get(id)) { guardedAs.set(id, w); m.setPaintProperty(id, prop, JSON.parse(w)); } continue; }
        const cur = m.getPaintProperty(id, prop);
        if (Array.isArray(cur) && cur[0] === 'coalesce' && JSON.stringify(cur[1]) === FS_EXPR) { guarded.set(id, [prop, cur]); const w = waiting(); guardedAs.set(id, w); m.setPaintProperty(id, prop, JSON.parse(w)); }
      } else if (guarded.has(id)) { const [pr, o] = guarded.get(id); m.setPaintProperty(id, pr, o); guarded.delete(id); }
    }
  }
  /* Before the city's data has loaded no cell may show the baked (older) score: the guard is on from the moment the layers exist, so the colours appear once, already the  scores */
  (function earlyGuard() {
    let n = 0;
    const t = setInterval(() => {
      const m = window.__mainMap || window.__map;
      if (m && m.getStyle && m.getStyle() && cellLayers(m).length) { if (!isMap()) guard(m, true); clearInterval(t); } else if (++n > 600) clearInterval(t);
    }, 20);
  })();
  /* Color by: the colour of a cell for the column (or difference) chosen in the control panel: sequential for a column, diverging for the change of the level of service */
  const SEQ = ['#6aa8d8', '#5898ce', '#4688c4', '#3577b8', '#2666ac', '#19569c', '#0e488e', '#083b80'];
  /* the estimated transit share of a cell (the fitted link of the place with the density and census term of the cell's unit, cell_off.bin): loaded once, the unit shift of each cell worked out per state */
  let shareMap = null, shareTried = false;   // the score -> share mapping of the scoring on show (scoring.json) and the shift of each cell (cell_off.bin)
  async function loadShareMap() {
    if (shareTried) return; shareTried = true;
    try { const sc = (await (await fetch(CFG.scoring)).json()).scorings || {}; shareMap = { Fit: (sc.Fit || {}).share_mapping, Literature: (sc.Literature || {}).share_mapping }; } catch (e) { return; }
    window.dispatchEvent(new Event('colorbychange'));
  }
  function mapNow() { const m = shareMap && shareMap[presetName() === 'Literature' ? 'Literature' : 'Fit']; return m && m.slope != null ? m : null; }
  function offsetAt(id, r) {   // the shift of the cell (a coarser cell takes that of its central finest cell)
    for (const name of order) {
      const D = states[name]; if (!D || !D.vR) continue;
      const fid = r === D.R ? id : r > D.R ? h3.cellToParent(id, D.R) : h3.cellToCenterChild(id, D.R);
      const c = D.vR.get(fid); if (c === undefined) continue;
      return D.cellOff ? D.cellOff[c] : 0;
    }
    return 0;
  }
  const estShare = (score, off, m) => window.__potEstShare(score, off, m);   // stats_potential.js
  window.__shareRiders = (area, data, rows) => window.__potRidersOf((CFG.scoring || '').replace(/scoring\.json.*$/, ''), presetName(), rows);   // the Potential tab (stats_potential.js)
  const SHARE_DIV = ['#b2182b', '#ef8a62', '#fddbc7', '#f7f7f7', '#d1e5f0', '#67a9cf', '#2166ac'];
  const own = { los: STOPS.slice(), col: SEQ.slice() };
  window.addEventListener('palettechange', () => [['los', STOPS], ['col', SEQ]].forEach(([k, r]) => r.splice(0, r.length, ...(ColorCols.ramp(k, r.length) || own[k]))));   // the colour maps chosen in the panel (colorcols.js)
  window.__scoreRamps = { SEQ, DIV, SHARE_DIV, STOPS };   // the legend of Color by draws exactly the colours the cells get
  function cbColour(id, val, res) {
    const f = window.__colorBy;
    if (f === 'est_share' || f === 'base_share' || f === 'diff_share') {
      loadShareMap(); const m = mapNow(); if (!m || !val) return null;
      const off = offsetAt(id, res);
      if (f !== 'diff_share') return ramp(SEQ, Math.min(1, estShare(val[f === 'base_share' ? 1 : 0], off, m) / 0.6));
      return ramp(SHARE_DIV, 0.5 + Math.max(-0.05, Math.min(0.05, estShare(val[0], off, m) - estShare(val[1], off, m))) / 0.1);
    }
    if (f === 'diff_los') return val ? ramp(DIV, 0.5 - Math.max(-20, Math.min(20, val[0] - val[1])) / 40) : null;
    const v = window.__statsCellValue ? window.__statsCellValue(f, id) : null, d = window.__statsColumnDomain ? window.__statsColumnDomain(f) : null;
    if (v === null || !d) return null;
    return ramp(SEQ, d[1] > d[0] ? (v - d[0]) / (d[1] - d[0]) : 0.5);
  }
  let cellLoad = null; window.addEventListener('cellvaluesload', () => { clearTimeout(cellLoad); cellLoad = setTimeout(() => { if (window.__colorBy) paint(); }, 60); });   // the values of a census column arrived for the cells in view
  window.addEventListener('colorbychange', async () => { const m = window.__mainMap || window.__map; if (m && colsOn()) { clearPaint(m); guard(m, false); return; } if (m) { clearPaint(m); if (cbOn()) { guard(m, true); if (/^(est_share|base_share|diff_)/.test(window.__colorBy)) await ensureStates(); } paint(); } });   // the scores of the cells (loaded on demand on a baked page) for the estimated share and the changes
  function clearPaint(m) { painted.forEach((v, k) => { const [src, sl, id] = k.split('\u0001'); try { m.removeFeatureState({ source: src, sourceLayer: sl, id }, 'access_override'); } catch (e) {} }); painted.clear(); }
  function paint() {
    const m = window.__mainMap || window.__map; if (!m) return;
    if (colsOn()) { clearPaint(m); guard(m, false); return; }
    if (isMap()) { clearPaint(m); guard(m, false); useColumn(m, (mode === 'score' && bakedCol()) || ((CFG.bakedCols || {})[PRESETS[0] && PRESETS[0].name]) || 'level_of_service'); return; }
    const layers = cellLayers(m); if (!layers.length) return;
    guard(m, true);
    let n = 0;
    const meta = paint.meta || (paint.meta = new Map());   // what a source is (a census level or an H3 resolution) and its key prefix: worked out once per source, not for every feature
    for (const f of m.queryRenderedFeatures({ layers })) {
      if (f.id === undefined || f.id === null) continue;
      const mk = f.source + '\u0001' + (f.sourceLayer || '');
      let sm = meta.get(mk);
      if (!sm) { const cm = /^census:census_(blockgroup|tract|county|state)/.exec(f.source); sm = { level: cm ? cm[1] : null, res: +(/h3_(\d+)/.exec(f.source) || [])[1], prefix: mk + '\u0001' }; meta.set(mk, sm); }
      const id = String(f.id), val = sm.level ? censusValue(sm.level, id) : valueFb(id, sm.res);
      let col;
      if (cbOn()) { col = sm.level ? null : cbColour(id, val, sm.res); if (!col) continue; }
      else { if (!val) continue; col = colour(val[0], val[1]); }
      const k = sm.prefix + id;
      if (painted.get(k) === col) continue;
      m.setFeatureState({ source: f.source, sourceLayer: f.sourceLayer, id: f.id }, { access_override: col }); painted.set(k, col); n++;
    }
    if (window.__scoreRepaintBuildings) window.__scoreRepaintBuildings();
    if (order.length) status('Recomputed: ' + order.join(', ') + ' · ' + painted.size + ' cells recoloured');   // every repaint (tiles arrive after the data)
    return n;
  }
  window.__scoreCellColour = (id, r) => { if (colsOn()) return window.__colorCols.cell(id, r); if (cbOn()) return cbColour(String(id), valueFb(String(id), r), r); if (isMap()) return null; const v = valueFb(String(id), r); return v ? colour(v[0], v[1]) : null; };   // a cell without a value takes its parent's   // the cell's colour, for the buildings
  window.__scoreRamp = (v) => ramp(STOPS, v / 100);   // the colour of a score (the buildings before the city's data has loaded)
  window.__scoreCellValue = (id, r) => { const v = valueFb(String(id), r); return v ? { score: v[0], base: v[1] } : null; };   // the score of a cell now and with the default scoring
  async function ensureStates(full) {
    const m = window.__mainMap || window.__map; if (!m || !INDEX || busy) return;
    if (m.getZoom() < CFG.minZoom) {   // zoomed out: the units are coloured from their few sample cells, no cell of the area is loaded or scored
      const U = window.__uSample;
      if (U && INDEX && INDEX.states.length === 1) { await U.load(CFG.base + INDEX.states[0].path); if (U.ready) { await uPrep(); paint(); status(''); return; } }
      status('Zoom in (zoom ' + CFG.minZoom + '+) to recompute the cells.'); return;
    }
    const b = m.getBounds(), want = INDEX.states.filter((s) => !(s.bbox[0] > b.getEast() || s.bbox[2] < b.getWest() || s.bbox[1] > b.getNorth() || s.bbox[3] < b.getSouth())).map((s) => s.name);
    if (tilesOn()) await uPrep();   // the tiles on screen are scored (a few thousand cells), not the area
    const wantFull = !CFG.baked || (capable() && !tilesOn() && (full || !isMap() || !!window.__scoreEditOn));   // baked pages work on the sample until exact colours or an edit need every cell (and the device can hold them)
    const missing = want.filter((n) => !states[n] || (wantFull && states[n].sample)).slice(0, CFG.maxStates);
    if (missing.length) {
      busy = true; status('Loading ' + missing.join(', ') + '…');
      try {
        for (const n of missing) {
          const st = INDEX.states.find((s) => s.name === n), D = await loadState(st, !wantFull);
          if (states[n]) { states[n] = D; } else { states[n] = D; order.push(n); }
          editedProfiles(D); recomputeOne(D);
        }
        await loadStatsScoring(); window.__scoreSyncStats();
        while (order.length > CFG.maxStates) { const drop = order.find((n) => want.indexOf(n) < 0); if (!drop) break; order.splice(order.indexOf(drop), 1); delete states[drop]; }
      } catch (e) { status('Could not load the scoring data: ' + e.message); busy = false; return; }
      busy = false;
    }
    paint();
  }
  function recomputeOne(D) { const t = performance.now(); score(D, params, D.los); aggregate(D); D.ms = performance.now() - t; if (window.__scoreSyncStops && D === focusState()) syncStops(D); }
  let timer = 0;
  /* the area the scenarios work on: the loaded state under the centre of the map (the first loaded when the centre is in none) */
  let focusKey = '', focusName = '';
  function focusState() {
    if (!order.length) return null;
    const m = window.__mainMap || window.__map, c = m && m.getCenter();
    if (!c || order.length === 1) return states[order[0]];
    const key = order.join(',') + '|' + c.lng.toFixed(2) + ',' + c.lat.toFixed(2);
    if (key === focusKey && states[focusName]) return states[focusName];
    // the loaded state with a cell nearest to the centre of the map (state boxes overlap: New York's box holds Vermont's cities)
    let best = order[0], bd = Infinity;
    const k = Math.cos(c.lat * Math.PI / 180);
    for (const n of order) {
      const D = states[n]; if (!D || !D.cx) continue;
      let d = Infinity;
      for (let i = 0; i < D.nc; i += 7) { const dx = (D.cx[i] - c.lng) * k, dy = D.cy[i] - c.lat, q = dx * dx + dy * dy; if (q < d) d = q; }
      if (d < bd) { bd = d; best = n; }
    }
    focusKey = key; focusName = best;
    return states[best];
  }
  /* the scoring is one for every city map of this browser tab group: a page always opens on the default scoring; a change is sent to the other open city pages (BroadcastChannel) and kept for the
     city pages opened next in the same tab (sessionStorage), never beyond the visit and never to another browser. The saved edits of a city are rescored with it when that city is shown. */
  const SCORE_KEY = 'scoreScoring.shared';
  const sig = () => JSON.stringify(params);
  let chan = null; try { chan = new BroadcastChannel(SCORE_KEY); } catch (e) { chan = null; }
  function saveScoring() { try { const sel = $('scorePreset'); if (!sel || !params) return; const o = { preset: sel.value, params: sel.value === 'custom' ? params : null }; sessionStorage.setItem(SCORE_KEY, JSON.stringify(o)); if (chan) chan.postMessage(o); } catch (e) { /* storage off */ } }
  function applyScoring(o, quiet) {
    const sel = $('scorePreset'); if (!o || !sel) return;
    if (o.preset !== 'custom' && PRESETS[+String(o.preset).slice(1)]) { sel.value = o.preset; params = JSON.parse(JSON.stringify(PRESETS[+o.preset.slice(1)].params)); }
    else if (o.params) { sel.value = 'custom'; params = JSON.parse(JSON.stringify(o.params)); }
    else return;
    buildEditor(); if (!quiet) recompute(true);
  }
  if (chan) chan.onmessage = (e) => { try { const o = e.data; if (o && (!params || JSON.stringify(o.params || null) !== (o.preset === 'custom' ? sig() : 'null') || ($('scorePreset') || {}).value !== o.preset)) applyScoring(o); } catch (err) { /* ignore */ } };
  /* "Custom" in the statistics tabs is the scenario of the lines the user drew or deleted: the level of service of its stats cells is kept for the other city pages (a city without edits has none and is its base) */
  const placeKey = () => { const p = location.pathname.split('/').filter(Boolean); if (p.length && /\.html?$/.test(p[p.length - 1])) p.pop(); return p[p.length - 1] || ''; };
  let customT = 0;
  function saveCustom(D, sd) {
    clearTimeout(customT);
    customT = setTimeout(() => {
      try {
        const k = 'scoreCustom:' + placeKey(), editsOn = !!localStorage.getItem('scoreEdits:' + location.pathname + ':' + D.path), shown = window.__scoreScenarios && window.__scoreScenarios.shown ? window.__scoreScenarios.shown() : 'base';
        if (shown !== 'base') return;
        if (!editsOn) { localStorage.removeItem(k); return; }
        const out = { sig: sig(), areas: {} };
        for (const a of Object.keys(sd)) { const L = sd[a] && sd[a].level_of_service; if (!Array.isArray(L) || L.length > 40000) continue; const u = new Uint8Array(L.length); for (let i = 0; i < L.length; i++) u[i] = Math.max(0, Math.min(255, Math.round(L[i] * 2.55))); let s = ''; for (let i = 0; i < u.length; i += 8192) s += String.fromCharCode.apply(null, u.subarray(i, i + 8192)); out.areas[a] = btoa(s); }
        localStorage.setItem(k, JSON.stringify(out));
      } catch (e) { /* storage full */ }
    }, 800);
  }
  /* the stats of another place under Custom: its saved edits' level of service when they were made with the scoring on show, else its base */
  window.__scoreCustomOf = (place, area, o) => {
    try {
      if (!o) return o; const raw = localStorage.getItem('scoreCustom:' + place); if (!raw) return o;
      const c = JSON.parse(raw); if (c.sig !== sig() || !c.areas[area]) return o;
      const s = atob(c.areas[area]), L = new Array(s.length); for (let i = 0; i < s.length; i++) L[i] = s.charCodeAt(i) / 2.55;
      if (!o.level_of_service || o.level_of_service.length !== L.length) return o;
      const r = Object.create(o); Object.defineProperty(r, 'level_of_service', { value: L, enumerable: true }); return r;
    } catch (e) { return o; }
  };
  /* the scoring changed (a preset, a curve): every cell is rescored (the edits live in the area's arrays, so an edited scenario is rescored too), the scores kept from before the edits are
   dropped (they were made with the old scoring), the map is recoloured and everything that depends on the scores is told (scenarios, costs, the edit panel, the rankings) */
  function recompute(remote) {
    clearTimeout(timer); if (!remote) saveScoring();
    if (window.__scoreBusy) window.__scoreBusy.start('score', 'Updating level of service');
    timer = setTimeout(() => { order.forEach((n) => { recomputeOne(states[n]); states[n].los0 = null; states[n].los0Busy = false; }); if (!focusState()) syncStops(null); paint(); uPrep().then((ok) => { if (ok) paint(); }); requestAnimationFrame(() => setTimeout(() => window.dispatchEvent(new CustomEvent('scoringchange', { detail: { params } })), 150)); /* the map of this city repaints first; the tables, scenarios and the other cities follow */ setTimeout(window.__scoreSyncStats, 400); try { if (!/^(scn)?$/.test(window.__statsTab) && window.__renderActiveTab) window.__renderActiveTab(); } catch (err) { /* the statistics panel is closed */ } if (window.__scoreBusy) window.__scoreBusy.done('score'); }, 150);
  }
  /* the R² table of the scorings (score_donut.js; precomputed, a Custom scoring is computed here) and the curves */
  let customSaved = null;
  let tablePending = false;
  async function tableRows() {   // the rows of the cities, for this table and for the scenario view of the Ranking tab
    if (!window.__scoreRows) {
      let d; try { d = await (await fetch(CFG.scoring)).json(); } catch (e) { return null; }
      const rows = d.table || [], me = (INDEX && INDEX.states[0] && INDEX.states[0].name) || ''; if (!rows.length) return null;
      window.__scoreNm = (c) => c.replace(/_/g, ' ').replace(/\b\w/g, (x) => x.toUpperCase()); window.__scoreMe = me; __money.me = rows.find((r) => r.city === me) || null; window.__scoreRows = rows;
    }
    return { rows: window.__scoreRows, me: window.__scoreMe, nm: window.__scoreNm };
  }
  window.__scoreNeedRows = tableRows;
  async function shareGraph() {   // the Transit share tab, while it is open (share_curves.js)
    const el = $('scoreShare'); if (!el || window.__statsTab !== 'share' || !CFG.scoring) return;
    const got = await tableRows(); if (got) __shareCurves(el, got.rows, got.me, got.nm, presetName() === 'Literature' ? 'Literature' : 'Fit', CFG.scoring.replace(/scoring\.json/, 'share_points.json'));
  }
  async function scoringTable() {
    const el = $('scoreTable'); if (!el || !CFG.scoring) return;
    if (!el.offsetParent) {   // the tab is closed: the packs of all the cities (tens of MB) are fetched when it is opened
      if (!tablePending) { tablePending = true; const iv = setInterval(() => { const e = $('scoreTable'); if (!e) { clearInterval(iv); tablePending = false; } else if (e.offsetParent) { clearInterval(iv); tablePending = false; scoringTable(); } }, 600); }
      return;
    }
    const got = await tableRows(); if (!got) return; const { rows, me, nm } = got;
    if (customSet()) customSaved = JSON.parse(JSON.stringify(params));   // the custom score stays in the comparison until it is deleted
    const selV = ($('scorePreset') || {}).value;
    if (selV === 'custom' && !customSet() && !customSaved) { el.innerHTML = ''; return; }   // nothing set up yet: only the Configure button
    const cp = customSet() ? params : customSaved, cust = cp && window.__scoreCustomShare && window.__scoreLive;
    el.innerHTML = '<div id="scoreR2"></div>' + (cust ? '<div style="margin-top:8px"><button id="scoreCustomDel">Delete custom score</button></div>' : '') + '<div id="scoreFn" style="margin-top:14px"></div>';
    window.__scoreR2Table($('scoreR2'), rows, me, nm, cust ? async (city) => {   // the other rows are on areas left out of the fit, a live one is not: the row of the Fit plus what the custom curves change against it, both computed here
      const c = await window.__scoreCustomShare(city, cp), f = PRESETS[0] && await window.__scoreCustomShare(city, PRESETS[0].params), r = (rows.find((x) => x.city === city) || {}).r2; if (!c || !c.levels) return null;
      return Object.fromEntries(Object.entries(c.levels).map(([k, v]) => [k, v != null && f && f.levels && f.levels[k] != null && r && r.Fit && r.Fit[k] != null ? Math.min(1, r.Fit[k] + v - f.levels[k]) : null]));
    } : null);
    const dl = $('scoreCustomDel'); if (dl) dl.onclick = () => { customSaved = null; const sel = $('scorePreset'); if (sel && sel.value === 'custom') { sel.value = 'p0'; params = JSON.parse(JSON.stringify(PRESETS[0].params)); buildEditor(); recompute(); } else scoringTable(); };
    fnPlot();
  }

  /* what the scenario view of the Ranking tab needs from this page (score_rank.js): the scoring on show and the scenarios with other settings than the precomputed ones */
  const redrawRank = () => { if (window.__statsTab === 'ranking' && window.__renderActiveTab) window.__renderActiveTab(); };
  window.addEventListener('scorelivescn', redrawRank);
  window.addEventListener('scoringchange', () => { if ($('scoreTable')) scoringTable(); shareGraph(); redrawRank(); });
  window.__scnContext = function () {
    const sc = presetName() === 'Literature' ? 'Literature' : 'Fit', me = window.__scoreMe;
    const nonDef = (k) => !!(window.__scoreScenPrecomputed && k !== 'base' && k !== 'value' && !window.__scoreScenPrecomputed('b_' + k)), live = window.__scoreLiveScn;
    const override = (r, k) => {   // other settings than the precomputed ones: this area's columns are computed in this page, the other cities' in hidden copies of their pages (one after the other)
      if (!nonDef(k)) return undefined;
      const o = r.city === me ? live : (window.__scoreLiveOther || {})[r.city];
      if (o === 'pending' || o === undefined) return '…';
      const e = r.scen[sc]; let x = o && o[k] ? o[k] : null;
      if (x && o.base && e.base) x = Object.assign({}, x, { los: x.los == null || o.base.los == null || e.base.los == null ? x.los : x.los + e.base.los - o.base.los, share: x.share == null || o.base.share == null || e.base.share == null ? x.share : x.share + e.base.share - o.base.share });   // the change this setting makes, on the base the table shows
      return x;
    };
    return { sc, override };
  };

  /* the scoring function on show: one curve at a time (headway, mode, distance, speed) and the conversion of the level of service to the transit share, with the parameters */
  const fnSt = { what: 'headway' };
  window.addEventListener('scoringchange', () => { if ($('scoreFn')) fnPlot(); });
  async function fnPlot() {
    const el = $('scoreFn'); if (!el) return;
    const pr = (window.__scoreApi && __scoreApi.presets()) || [], clone = (x) => JSON.parse(JSON.stringify(x || {}));
    let specs0 = null; for (const q of pr) if (q.params && q.params.curve_specs) { specs0 = q.params.curve_specs; break; }
    const cols = { Fit: 1, Literature: 1 }, series = [];   // Fit, Literature and the custom parameters (when on show), drawn together
    for (const p of PRESETS) if (cols[p.name] && p.params) series.push({ name: p.name, cur: clone(p.params), band: p.band });
    if (customSet()) series.push({ name: 'Custom', cur: clone(params) });
    series.forEach((q) => { if (q.name === 'Custom' && !q.cur.curve_specs && specs0) q.cur.curve_specs = clone(specs0); });
    let SD = {}; try { SD = (await (await fetch(CFG.scoring)).json()).scorings || {}; } catch (e) { /* no mapping */ }
    series.forEach((q) => { q.map = (SD[q.name] || {}).share_mapping || null; });
    if (window.__scoreCurves) __scoreCurves(el, series, fnSt);
  }
  /* the statistics tabs (correlation, distribution, potential) follow the scoring and the scenario on show: the stats cells' level of service is the people-weighted mean of the  cells inside (any scoring, any scenario);
     for Fit and Literature without a scenario, the correlation result computed for that scoring replaces the map's own (stats_scoring.json) */
  let SS = null;
  async function loadStatsScoring() { if (SS || !CFG.statsScoring) return; try { SS = await (await fetch(CFG.statsScoring)).json(); } catch (e) { SS = {}; } }
  let SSC = null;   // the statistics of the scenarios every map offers (Headway x0.5, the two goals) for Fit and Literature, computed in Python: showing one needs no computing here
  let SSCloading = false;
  async function loadStatsScenarios() { if (SSC || SSCloading || !CFG.statsScenarios) return; SSCloading = true; try { SSC = await (await fetch(CFG.statsScenarios)).json(); } catch (e) { SSC = {}; } window.__scoreSyncStats && window.__scoreSyncStats(); }
  const SCEN_KEY = { b_dial: 'dial', b_goal: 'goal', b_share: 'share' };
  window.__scorePresetName = () => presetName();
  /* a Custom score counts (in comparisons, the curves chart, the tables) only once it was set up: Custom is chosen and its curves differ from every preset */
  const customSet = () => { if (presetName() !== 'Custom' || !params) return false; const t = JSON.stringify(params); return !PRESETS.some((p) => JSON.stringify(p.params) === t); };
  window.__scoreCustomSet = customSet;
  /* the Custom scenario of the statistics tabs (the lines drawn or deleted) is offered only when some city has saved edits with content */
  function hasEdits() {
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i); if (!k || k.indexOf('scoreEdits:') !== 0) continue;
        const e = JSON.parse(localStorage.getItem(k) || 'null'); if (!e) continue;
        if (Object.keys(e.routes || {}).length || (e.stations_deleted || []).length || (e.lines || []).length) return true;
      }
    } catch (x) { /* storage off */ }
    return false;
  }
  window.__scoreHasCustomScenario = hasEdits;
  function syncCustomOptions() {
    const has = hasEdits();
    document.querySelectorAll('option[value="With edits"]').forEach((o) => {
      o.hidden = !has; o.disabled = !has;
      const sel = o.parentNode; if (!has && sel && sel.value === 'With edits') { sel.value = ''; sel.dispatchEvent(new Event('change', { bubbles: true })); }
    });
  }
  setInterval(syncCustomOptions, 1500); window.addEventListener('storage', syncCustomOptions); window.addEventListener('scoringchange', syncCustomOptions);
  function presetName() { const sel = $('scorePreset'); return !sel || sel.value === 'custom' ? 'Custom' : PRESETS[+sel.value.slice(1)].name; }
  function storeLos(d, area) {   // the level of service of every row of a statistics table: each row (a cell of the area's sample) is scored by its own rows of the statistics store
    const U = window.__uSample; return d.h3_cell.map((c) => { const u = U.unit('stats:' + area, c); return u ? u[0] : 0; });
  }
  async function syncStatsStore() {   // statistics under a scoring that is not baked: from the sample store, no cell of the area is scored
    const U = window.__uSample, sd = window.__statsData; if (!U || !U.ready || !sd || !params || !defaults) return false;
    U.statsRows(Object.keys(sd).filter((a) => sd[a] && Array.isArray(sd[a].h3_cell) && sd[a].h3_cell.length));
    await uPrep();
    syncStats({ path: U.areaPath }, true);
    return true;
  }
  /* the curves between density and level of service that belong to the scoring and scenario on show: the ones the build fitted, else {field, fitOn} which the plot fits (stats_potential.js). Edits are measured against the curve from before them. */
  function curveOf(d, area, name, shown, ready) {
    if (ready) return ready;
    if (d.__eqFit === undefined) d.__eqFit = d.equity_curve || null;
    const of = (n) => SS && SS[n] && SS[n][area] && SS[n][area].equity_curve, fit = of('Fit') || d.__eqFit, edits = !!window.__scoreEditOn, key = name + '|' + shown + '|' + (name === 'Custom' ? JSON.stringify(params) : '');
    if (!fit) return d.equity_curve;
    if (name !== 'Custom' && shown === 'base') {
      const c = of(name) || fit; if (!edits) return c;
      const los = name === 'Literature' ? d.level_of_service_literature : fitLos.get(d); return los ? Object.assign({}, c, { fitOn: los }) : c;
    }
    if (edits && d.__eqOwn && d.__eqOwn.key === key) return d.__eqOwn.c;
    const c = { field: fit.field, fitOn: d.level_of_service }; if (fit.sh && name !== 'Custom') c.sh = fit.sh;
    d.__eqOwn = { key, c }; return c;
  }
  /* the row of a statistics table (``cells``, hexagons of one resolution) every scored cell lies in, -1 outside; kept per area */
  function statIndex(D, area, cells) {
    D.statIdx = D.statIdx || {}; const had = D.statIdx[area]; if (had && had.cells === cells) return had.ix;
    const r = h3.getResolution(cells[0]), sh = 3 * (15 - r), k1 = Math.pow(2, 32 - sh), fast = !!D.idw && sh < 32;
    const hx = (h) => { h = h.padStart(16, '0'); return parseInt(h.slice(0, 8), 16) * k1 + (parseInt(h.slice(8), 16) >>> sh); };   // the id without the digits below the stats resolution: exact in a double
    const pos = new Map(), ix = new Int32Array(D.nc); cells.forEach((c, k) => pos.set(fast ? hx(c) : c, k));
    if (fast) { for (let c = 0; c < D.nc; c++) { if (D.res[c] < r) { ix[c] = -1; continue; } const j = pos.get((((D.idw[2 * c + 1] & ~(15 << 20)) | (r << 20)) >>> 0) * k1 + (D.idw[2 * c] >>> sh)); ix[c] = j === undefined ? -1 : j; } }   // parents by bit arithmetic (the resolution field set to the stats resolution)
    else {
      if (!D.statPar || D.statPar.r !== r) { const par = new Array(D.nc); for (let c = 0; c < D.nc; c++) par[c] = D.res[c] >= r ? (D.res[c] === r ? D.ids[c] : h3.cellToParent(D.ids[c], r)) : null; D.statPar = { r, par }; }   // once for all areas
      for (let c = 0; c < D.nc; c++) { const j = D.statPar.par[c] === null ? undefined : pos.get(D.statPar.par[c]); ix[c] = j === undefined ? -1 : j; }
    }
    D.statIdx[area] = { cells, ix }; return ix;
  }
  /* the people every scored cell stands for in the statistics of a level (default: the UN metro area): {w: per cell, people: of the area, those without a station in reach too}. The mean of the scores with them is the figure of the Distribution tab and of the ranking. */
  window.__areaPeople = function (D, level) {
    const sd = window.__statsData, area = sd && (level && sd[level] ? level : sd.metro ? 'metro' : Object.keys(sd)[0]), d = area && sd[area]; if (!D || !D.nc || !D.res || !d || !Array.isArray(d.h3_cell) || !d.h3_cell.length || !Array.isArray(d.population) || !window.h3) return null;
    if (D.areaPeople && D.areaPeople.cells === d.h3_cell) return D.areaPeople;
    const ix = statIndex(D, area, d.h3_cell), n = d.h3_cell.length, den = new Float64Array(n), w = new Float64Array(D.nc), of = (c) => (D.pop[c] > 0 ? D.pop[c] : 1e-6); let people = 0;
    for (let c = 0; c < D.nc; c++) if (ix[c] >= 0) den[ix[c]] += of(c);
    for (let j = 0; j < n; j++) if (d.population[j] > 0) people += d.population[j];
    for (let c = 0; c < D.nc; c++) { const j = ix[c]; if (j >= 0 && d.population[j] > 0) w[c] = d.population[j] * of(c) / den[j]; }
    /* the mean of the base under a preset as the build worked it out on every station (this page's engine keeps the nearest ones only), or null: a scenario is then this mean plus its change */
    const mean = () => { const col = bakedCol(), v = col && (col === 'level_of_service' ? fitLos.get(d) : d[col]); if (!v) return null; let a = 0; for (let j = 0; j < n; j++) if (d.population[j] > 0 && v[j] != null) a += d.population[j] * v[j]; return people > 0 ? a / people : null; };
    return (D.areaPeople = { cells: d.h3_cell, w, people, mean });
  };
  function syncStats(D, store) {
    const sd = window.__statsData; if (!sd || !D || (!store && !D.los) || !window.h3) return;
    const shown = window.__scoreScenarios && window.__scoreScenarios.shown ? window.__scoreScenarios.shown() : 'base', name = presetName();
    if (window.__scoreBusy) window.__scoreBusy.start('stats', 'Updating statistics');
    let precomputed = false; window.__statsVersion = (window.__statsVersion || 0) + 1;   // the cached correlations of a column follow the scoring
    for (const area of Object.keys(sd)) {
      const d = sd[area]; if (!d || !Array.isArray(d.h3_cell) || !Array.isArray(d.level_of_service)) continue;
      if (store) { d.level_of_service = storeLos(d, area); }
      const ix = store ? null : statIndex(D, area, d.h3_cell);
      if (!store) {
        const n = d.h3_cell.length, num = new Float64Array(n), den = new Float64Array(n);
        for (let c = 0; c < D.nc; c++) { const j = ix[c]; if (j < 0) continue; const w = D.pop[c] > 0 ? D.pop[c] : 1e-6; num[j] += w * D.los[c]; den[j] += w; }
        d.level_of_service = Array.from(num, (v, j) => (den[j] > 0 ? v / den[j] : 0));   // a stats cell no station reaches has no service
      }
      const sk = SCEN_KEY[shown] && (!window.__scoreScenPrecomputed || window.__scoreScenPrecomputed(shown)) ? SCEN_KEY[shown] : null, pre = shown === 'base' ? (SS && SS[name]) : (sk && SSC && SSC[name] && SSC[name][sk]);   // a scenario with settings other than the defaults is not precomputed
      if (pre && (shown !== 'base' || !window.__scoreEditOn) && pre[area]) { d.correlation = pre[area].correlation; precomputed = true; }
      d.equity_curve = curveOf(d, area, name, shown, shown !== 'base' && pre && pre[area] && pre[area].equity_curve);
    }
    saveCustom(D, sd);
    if (shown !== 'base' && SCEN_KEY[shown] && (!window.__scoreScenPrecomputed || window.__scoreScenPrecomputed(shown)) && SSC === null && CFG.statsScenarios && name !== 'Custom') loadStatsScenarios();   // the file of the scenarios' statistics, on the first one shown
    if (!precomputed && window.__scoreCorLive && !(SCEN_KEY[shown] && (!window.__scoreScenPrecomputed || window.__scoreScenPrecomputed(shown)) && SSC === null && CFG.statsScenarios && name !== 'Custom')) window.__scoreCorLive.schedule(Object.keys(sd));   // a Custom score, a scenario or edits: the correlation is computed here
  }

  /* the stop markers of the map (labels, colours, popups) under the scoring and the scenario on show: a stop keeps its own mode, headway and speed; edits change them as they change the best service of its station */
  const MODES = ['bus', 'tram', 'rail'], ownMode = (p) => Math.max(0, MODES.indexOf(p.station_mode || p.mode));
  function syncStops(D) {
    const fc = window.__stopsFC; if (!fc || !params) return; if (D && !D.sll) D = null;   // no city data yet: each stop by its own service
    const P = D && D.P, Sp = Scoring.prepare(params), E = D && D.edit, one = new Float32Array(1);
    if (D && !D.svc0) D.svc0 = E && E.baseHh ? { md: E.baseMd, hh: E.baseHh, vv: E.baseVv } : { md: D.md.slice(), hh: D.hh.slice(), vv: D.vv.slice() };   // the services without edits
    const B = D && D.svc0, S0 = D ? B.md.length / P : 0, ss0 = new Float32Array(S0 * P || 0); if (D) Scoring.stopScores(Sp, B.md, B.hh, B.vv, B.md.length, ss0);
    const best = (ss, s) => { let b = s * P; for (let q = b + 1; q < b + P; q++) if (ss[q] > ss[b]) b = q; return ss[b] > 0 ? b : -1; }, of = (m, h, v) => { Scoring.stopScores(Sp, [m], [h], [v], 1, one); return one[0]; };
    if (D && !D.stOf) {   // the station of a stop: near (within 400 m) and with a service like its own, as other stations may lie beside it
      const G = 200, cx = (x) => Math.floor(x * G), key = (a, b) => a * 1e6 + b, box = new Map();   // stations by 0.005 degree boxes: only the ones around a stop are compared
      for (let s = 0; s < S0; s++) { const k = key(cx(D.sll[2 * s]), cx(D.sll[2 * s + 1])), a = box.get(k); if (a) a.push(s); else box.set(k, [s]); }
      D.stOf = fc.features.map((f) => {
        const p = f.properties, x = cx(p.lon), y = cx(p.lat), m = ownMode(p), h = +p.headway_minutes; let b = -1, bd = Infinity;
        for (let i = -2; i <= 2; i++) for (let j = -2; j <= 2; j++) for (const s of box.get(key(x + i, y + j)) || []) {
          const d = Math.hypot((D.sll[2 * s] - p.lon) * 82000, (D.sll[2 * s + 1] - p.lat) * 111000); if (d > 400) continue;
          let far = 400; for (let q = s * P; q < s * P + P; q++) if (B.md[q] >= 0 && B.hh[q] > 0 && h > 0) far = Math.min(far, 100 * Math.abs(Math.log(B.hh[q] / h)) + (B.md[q] === m ? 0 : 100));
          if (d + far < bd) { bd = d + far; b = s; }
        }
        return b;
      });
    }
    fc.features.forEach((f, i) => {
      const p = f.properties, s = D ? D.stOf[i] : -1;
      if (p.__own === undefined) p.__own = p.stop_score == null ? null : [ownMode(p), +p.headway_minutes, +p.avg_speed_kmh];
      if (p.__own === null) return;
      let [m, h, v] = p.__own;
      if (s >= 0) {
        const q0 = best(ss0, s), q = best(D.ss, s);
        if (q < 0) h = q0 < 0 ? h : Infinity;   // no service left
        else if (q0 < 0) { m = D.md[q]; h = D.hh[q]; v = D.vv[q]; }
        else { if (D.md[q] !== B.md[q0]) m = D.md[q]; h *= D.hh[q] / B.hh[q0]; if (B.vv[q0] > 0) v *= D.vv[q] / B.vv[q0]; }
      }
      const none = !isFinite(h), pr = none ? { mode: 0, speed: 0, headway: 0 } : Scoring.stopParts(Sp, m, h, v);
      p.stop_score = none ? 0 : Math.max(0, Math.min(100, 100 * of(m, h, v))); delete p.__new_access;
      p.mrc_score = pr.mode * 100; p.speed_score = pr.speed * 100; p.frequency_score = pr.headway * 100; if (!none) { p.headway_minutes = h; p.avg_speed_kmh = v; }
    });
    if (D) D.__partsOn = true;
    if (window.__refreshStopsData) window.__refreshStopsData();
  }
  window.__scoreSyncStops = () => syncStops(focusState());
  const firstStops = (n) => { if (focusState()) return; if (window.__stopsFC && window.__refreshStopsData && params) syncStops(null); else if (n < 120) setTimeout(() => firstStops(n + 1), 500); };   // the map opens with the scoring in use
  /* a preset the build baked (and nothing edited): the statistics read the score columns the Python build wrote into the stats files (and its precomputed correlation and equity curves): nothing is loaded or computed */
  const fitLos = new WeakMap();
  function syncBaked() {
    const sd = window.__statsData, col = bakedCol(); if (!sd || !col || window.__scoreEditOn || mode !== 'score') return false;
    const shown = window.__scoreScenarios && window.__scoreScenarios.shown ? window.__scoreScenarios.shown() : 'base', name = presetName();
    if (shown !== 'base') return false;
    let any = false; window.__statsVersion = (window.__statsVersion || 0) + 1;
    if (!SS && CFG.statsScoring) loadStatsScoring().then(() => window.__scoreSyncStats());
    for (const area of Object.keys(sd)) {
      const d = sd[area]; if (!d || !Array.isArray(d.level_of_service) || !Array.isArray(d.level_of_service_literature)) return false;
      if (!fitLos.has(d)) fitLos.set(d, d.level_of_service);
      d.level_of_service = col === 'level_of_service' ? fitLos.get(d) : d[col];
      const pre = SS && SS[name] && SS[name][area]; if (pre && pre.correlation) d.correlation = pre.correlation; d.equity_curve = curveOf(d, area, name, shown);
      any = true;
    }
    if (any && window.__refreshTopBar) window.__refreshTopBar();   // the bar carries the score of the preset and the level on show
    return any;
  }
  window.__scoreSyncStats = () => { if (syncBaked()) { if (window.__scoreBusy) window.__scoreBusy.done('stats'); try { if (!/^(scn)?$/.test(window.__statsTab) && window.__renderActiveTab) window.__renderActiveTab(); } catch (err) { /* closed */ } return; } if (window.__uSample && __uSample.ready && (tilesOn() || !window.__scoreEditOn)) { syncStatsStore().then(() => { if (window.__scoreBusy) window.__scoreBusy.done('stats'); try { if (!/^(scn)?$/.test(window.__statsTab) && window.__renderActiveTab) window.__renderActiveTab(); } catch (err) { /* closed */ } }); return; } const D = focusState(); if (D) { syncStats(D); if (window.__scoreBusy) window.__scoreBusy.done('stats'); try { if (!/^(scn)?$/.test(window.__statsTab) && window.__renderActiveTab) window.__renderActiveTab(); } catch (err) { /* the statistics panel is closed */ } } };
  window.addEventListener('statsarealoaded', () => { if (window.__scoreSyncStats) window.__scoreSyncStats(); });   // an area's statistics arrived (loaded on demand): the scoring's values go into it
  function buildEditor() {
    /* the curves are edited in the Configure popup (score_config.js) */
  }
  function addStyle() {
    if (document.getElementById('scoreTabStyle')) return;
    const st = document.createElement('style'); st.id = 'scoreTabStyle';
    st.textContent = '#statsPanel .statsTabPanel:not(#statsTab_ranking){overflow:auto;box-sizing:border-box;flex-shrink:1;min-height:0;max-height:calc(min(100vh - 150px,780px) - 75px)}body.scoreEditing #statsPanel .statsTabPanel:not(#statsTab_ranking){max-height:calc(min(100vh - 260px,680px) - 75px)}' +
      '#statsTab{--bg:#fff;--fg:#222;--mut:#666;--line:#ddd;--card:#f7f7f7;--acc:#2a6fdb}' +
      '#statsTab .ed{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:7px 8px;margin:8px 0} #statsTab .edt{font-weight:600;margin-bottom:3px}' +
      '#statsTab .sr{display:block;color:var(--mut);margin:3px 0 0;font-size:12px} #statsTab .hint{color:var(--mut);font-size:12px;margin-top:4px}' +
      '#statsTab .srow{display:flex;align-items:center;justify-content:space-between;gap:6px} #statsTab .sname{flex:1} #statsTab .snum{width:64px;font-size:12px;padding:1px 3px}' +
      '#statsTab input[type=range]{width:100%;margin:0 0 4px} #statsTab select{width:100%;margin:2px 0}' +
      '#statsTab .plot{display:block;margin-top:4px;max-width:100%} #statsTab .pbg{fill:var(--bg);stroke:var(--line)} #statsTab .grid{stroke:var(--line);stroke-dasharray:2 3}' +
      '#statsTab .tick{fill:var(--mut);font-size:11.5px} #statsTab .curve{stroke:var(--acc);stroke-width:2;fill:none} #statsTab .refcurve{stroke:var(--mut);stroke-width:1;stroke-dasharray:3 3;opacity:.7;fill:none}' +
      '#statsTab .pt{fill:var(--acc);stroke:var(--bg);stroke-width:1.5;cursor:grab}' +
      '.scoreHide{display:none !important} ' +
      'html.mapdark #statsTab{--bg:#171717;--fg:#e6e6e6;--mut:#999;--line:#333;--card:#1f1f1f;--acc:#6aa0ff}';
    document.head.appendChild(st);
  }
  function addTab() {
    addStyle();
    const tabs = document.querySelector('#statsPanel .statsTabBtn'); if (!tabs) return false;
    const bar = tabs.parentNode; if (document.getElementById('statsTab')) return true;
    const btn = document.createElement('button'); btn.className = 'statsTabBtn'; btn.setAttribute('data-tab', 'scoring'); btn.textContent = 'Scoring';
    // one scoring tab: the  options take the place of the map's own scoring-functions tab
    const own = bar.querySelector('.statsTabBtn[data-tab="discretization"]');
    if (own) { bar.insertBefore(btn, own); own.remove(); const op = document.getElementById('statsTab_discretization'); if (op) op.style.display = 'none'; } else bar.appendChild(btn);
    const panel = document.createElement('div'); panel.id = 'statsTab'; panel.className = 'statsTabPanel'; panel.style.display = 'none';
    panel.innerHTML = '<div style="font:12px/1.4 sans-serif;color:#333;">' +
      '<div style="display:flex;gap:6px;margin-bottom:6px;"><label style="flex:2;">Scoring<select id="scorePreset" style="width:100%;"></select></label><button id="scoreConfigure" type="button" style="align-self:flex-end">Configure</button>' +
      '</div>' +
      '<div id="scoreLegend" style="display:none;margin-bottom:6px;"><div style="height:10px;border-radius:2px;background:linear-gradient(to right,#b2182b,#ef8a62,#fddbc7,#f7f7f7,#d1e5f0,#67a9cf,#2166ac);"></div>' +
      '<div style="display:flex;justify-content:space-between;color:#666;font-size:12px;"><span>&minus;30</span><span>0</span><span>+30</span></div></div>' +
      '<div id="scoreTable" style="margin-bottom:6px;overflow-x:auto;"></div>' +
      '<div id="scoreStatus" style="color:#666;margin-bottom:6px;"></div></div>';
    bar.parentNode.appendChild(panel);
    // the census controls above the tabs (level, compare with, extended census) do not apply to scoring: hidden while it is open
    bar.addEventListener('click', (e) => { const t = e.target.closest('.statsTabBtn'); if (!t) return;
      ['scopeBar', 'extCensusRow', 'statsAreaBtnRow'].forEach((id) => { const el = $(id); if (el) el.classList.toggle('scoreHide', /^(scn)?$/.test(t.dataset.tab)); }); });
    btn.addEventListener('click', () => {
      window.__statsTab = 'scoring';
      document.querySelectorAll('.statsTabBtn').forEach((b) => b.classList.remove('active')); btn.classList.add('active');
      document.querySelectorAll('.statsTabPanel').forEach((p) => { p.style.display = 'none'; }); panel.style.display = 'block';
      ensureStates();
    });
    if (window.__shareTab) __shareTab(shareGraph);
    statusEl = $('scoreStatus'); scoringTable();
    const sel = $('scorePreset');
    sel.innerHTML = PRESETS.map((p, i) => '<option value="p' + i + '">' + p.name + '</option>').join('') + '<option value="custom">Custom</option>';
    sel.value = 'p0';
    try { const o = JSON.parse(sessionStorage.getItem(SCORE_KEY) || 'null'); if (o) applyScoring(o, true); } catch (e) { /* ignore */ }
    sel.onchange = () => { if (sel.value !== 'custom') params = JSON.parse(JSON.stringify(PRESETS[+sel.value.slice(1)].params)); else if (customSaved) params = JSON.parse(JSON.stringify(customSaved)); buildEditor(); if (sel.value === 'custom' && !customSaved) { scoringTable(); return; } recompute(); };   // Custom starts from the scoring shown: nothing is computed until the user has set it up (the Configure popup opens, and its changes are computed on request)
    return true;
  }
  async function init() {
    try { INDEX = await (await fetch(CFG.base + 'index.json')).json(); } catch (e) { INDEX = null; }
    try { PRESETS = await (await fetch(CFG.presets)).json(); } catch (e) { PRESETS = []; }
    if (INDEX && INDEX.states && INDEX.states.length === 1 && window.__uTiles) { __uTiles.path = CFG.base + INDEX.states[0].path; __uTiles.load(__uTiles.path); }
    if (INDEX && INDEX.states && INDEX.states.length === 1 && window.__uSample) window.__uSample.load(CFG.base + INDEX.states[0].path).then((ok) => { if (ok && params && defaults) uPrep().then(() => paint()); });
    if (CFG.baked && PRESETS[0] && !defaults) { defaults = JSON.parse(JSON.stringify(PRESETS[0].params)); if (!params) params = JSON.parse(JSON.stringify(defaults)); }   // the scoring the baked colours have: known before any data loads
    const tryTab = () => { if (!addTab()) setTimeout(tryTab, 500); }; tryTab(); firstStops(0);
    const hook = () => { const m = window.__mainMap || window.__map; if (!m) { setTimeout(hook, 500); return; }
      const noStreets = () => { const c = document.querySelector('input[name="__overlay_group"][value="streets"]'); if (!c) return false; if (c.checked) { c.checked = false; c.dispatchEvent(new Event('change', { bubbles: true })); } const l = c.closest('label'); if (l) l.style.display = 'none'; return true; };   // the street colours are the published score's: they do not follow the scoring or the scenarios
      let nt = 0; const ni = setInterval(() => { if (noStreets() || ++nt > 60) clearInterval(ni); }, 500);
      if (CFG.noRouteShapes) {   // a feed without shapes: its routes are drawn as straight lines between stops, which only the editor shows
        const hide = () => { for (const l of m.getStyle().layers || []) if (/^__routes_(line|casing|label)/.test(l.id) && m.getLayoutProperty(l.id, 'visibility') !== 'none') m.setLayoutProperty(l.id, 'visibility', 'none'); };
        m.on('idle', hide); m.on('styledata', hide); hide();
      }
      m.on('moveend', () => { if (CFG.baked ? needsData() : (/^(scn)?$/.test(window.__statsTab) || painted.size || window.__scoreEditOn)) ensureStates(); });
      m.on('idle', () => { if (CFG.baked ? (painted.size || needsData() || (guarded.size && isMap())) : (painted.size || /^(scn)?$/.test(window.__statsTab) || window.__scoreEditOn)) paint(); });
      let pq = 0; const soon = () => { if (pq) return; pq = requestAnimationFrame(() => { pq = 0; if (painted.size || window.__scoreEditOn) paint(); }); };
      m.on('sourcedata', (e) => { if (e.sourceDataType !== 'metadata' && e.tile) soon(); });   // a tile arrived: its cells are coloured before the next frame is drawn
      m.on('styledata', () => { let lost = false; guarded.forEach((v, id) => { const l = m.getLayer(id); if (!l || JSON.stringify(m.getPaintProperty(id, v[0])) !== GUARD_EXPR) { guarded.delete(id); lost = true; } }); if (lost) soon(); }); };   // a new style (another basemap) drops the guard: put it back
    hook();
  }
  window.__scoreDebug = { states: () => states, valueOf, paint };   // for the page tests
  // for the map editor (score_edit.js): load the area, recompute and recolour after an edit, the scoring in use, the colour mode
  window.__scoreApi = {
    load: async (full) => { const idle = async () => { for (let i = 0; i < 1200 && busy; i++) await new Promise((r) => setTimeout(r, 100)); }; await idle(); const B = window.__scoreBusy, first = !focusState(); if (B && first) B.start('load', 'Loading the city data'); try { await ensureStates(full); await idle(); } finally { if (B && first) B.done('load'); } return focusState(); },   // states in view still loading: wait, so the focus state is the one under the map centre
    recompute: () => { order.forEach((n) => { recomputeOne(states[n]); states[n].los0 = null; }); paint(); { const D0 = focusState(); if (D0) syncStops(D0); } window.__scoreSyncStats(); },
    // after an edit: every stop score (cheap), then only the cells that list a changed station or a new station's cell, and the coarser
    // levels updated by the change of those cells
    recomputeEdit: (info, quiet) => {
      const D = focusState(); if (!D || !D.agg) return;   // the area the editor and the scenarios work on
      if (!D.los0 && !D.los0Busy) D.los0 = D.los.slice();   // the scores before any edit (the first edit of the page)
      const S = Scoring.prepare(params);
      Scoring.stopScores(S, D.md, D.hh, D.vv, D.S * D.P, D.ss);
      if (!D.st2c) {   // station -> cells listing it (CSR), once
        const n = D.meta.S, cnt = new Int32Array(n + 1);
        for (let i = 0; i < D.cst.length; i++) { const s = D.cst[i]; if (s >= 0 && s < n) cnt[s + 1]++; }
        for (let s = 0; s < n; s++) cnt[s + 1] += cnt[s];
        const pos = cnt.slice(0, n), cells = new Int32Array(cnt[n]);
        for (let i = 0; i < D.cst.length; i++) { const s = D.cst[i]; if (s >= 0 && s < n) cells[pos[s]++] = (i / D.K) | 0; }
        D.st2c = { off: cnt, cells };
      }
      const set = new Set(info.cells || []);
      for (const s of info.stations || []) if (s < D.meta.S) for (let i = D.st2c.off[s]; i < D.st2c.off[s + 1]; i++) set.add(D.st2c.cells[i]);
      const cells = Int32Array.from(set), old = new Float32Array(cells.length);
      cells.forEach((c, i) => { old[i] = D.los[c]; });
      Scoring.cellScoresAt(S, D.cst, D.cdist, cells, D.K, D.P, D.np, D.md, D.ss, D.los);
      if (D.edit) D.edit.afterCells(S, D.los);
      for (let i = 0; i < cells.length; i++) {   // each changed cell adds its change to its entry and, by the links, to every coarser level; and to its census entries
        const c = cells[i], d = D.los[c] - old[i]; if (!d) continue;
        const dw = (D.pop[c] > 0 ? D.pop[c] : 1e-6) * d;
        for (let a = D.cellEntry[c]; a; a = a[3]) a[0] += dw;
        const ce = D.cenRef && D.cenRef[c];
        if (ce) for (let j = 0; j < ce.length; j++) ce[j][0] += dw;
      }
      if (!quiet) { syncStops(D); if (tilesOn()) uPrep().then(() => { paint(); window.__scoreSyncStats(); }); else { paint(); window.__scoreSyncStats(); } }   // quiet: the scenario comparison scores a scenario without drawing it
      return cells.length;
    },
    setParams: (p) => { params = JSON.parse(JSON.stringify(p)); const sel = $('scorePreset'); if (sel) sel.value = 'custom'; recompute(); },   // the Custom score: the configure popup hands over its parameters
    presets: () => PRESETS,
    presetName: () => { const sel = $('scorePreset'); return !sel || sel.value === 'custom' ? 'Custom' : PRESETS[+sel.value.slice(1)].name; },
    params: () => params, defaults: () => defaults, area: () => focusState(), loaded: () => order.slice(),
    setColour: (m) => { mode = m; const s = $('scoreMode'); if (s) s.value = m; const lg = $('scoreLegend'); if (lg) lg.style.display = m === 'diff' ? 'block' : 'none';
      painted.clear(); const mm = window.__mainMap || window.__map; if (mm) clearPaint(mm); paint(); },
    colour: () => mode,
    edited: () => { try { return !!(window.__scoreEditOn && window.__scoreEditDebug.engine().hasEdits()); } catch (e) { return false; } },
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
