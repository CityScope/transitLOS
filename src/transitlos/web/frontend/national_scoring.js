/* The scoring of a national map : Fit, Literature or a Custom score, for the colours, the statistics, the cards and the stops.
 *
 * Every table and tile holds the level of service of the scorings the build baked (one column each): changing between them only changes the column. A Custom score is computed from the nested
 * sample of the country (sdb_scoring.js: the tiles in view at the detail of the zoom; the few thousand rows of the area whose statistics are shown), never from all the cells.
 *
 *   window.NATION_CFG = {area: 'web/<country>/', units: {state: 'region', county: 'subregion', place: 'municipality', district: 'district', section: 'section', metro: 'municipality'}, presets: 'presets.json', columns: {Fit: 'level_of_service', Literature: 'level_of_service_literature'}, levels: {ccaa: 'ccaa', ...}, stats: 'web/<country>/stats/'}
 */
(function () {
  'use strict';
  const CFG = window.NATION_CFG, $ = (id) => document.getElementById(id), map = () => window.__mainMap || window.__map; if (!CFG) return;
  const STOPS = ['#d73027', '#f46d43', '#fdae61', '#fee08b', '#ffffbf', '#d9ef8b', '#a6d96a', '#66bd63', '#1a9850'], LOS = 'level_of_service';
  const MAIN = Object.keys(CFG.columns)[0];   // the scoring the tables were made with
  let PRESETS = [], params = null, name = MAIN, version = 0;
  const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.substr(i, 2), 16));
  const ramp = (v) => { const x = Math.max(0, Math.min(1, v / 100)) * (STOPS.length - 1), i = Math.min(Math.floor(x), STOPS.length - 2), a = rgb(STOPS[i]), b = rgb(STOPS[i + 1]); return 'rgb(' + a.map((q, k) => Math.round(q + (b[k] - q) * (x - i))).join(',') + ')'; };
  /* the edits of the map editor (national_edit.js): {profiles}; the colours show the score, or what the edits change of it ('diff') */
  let edited = null, mode = 'score'; const DIV = ['#2166ac', '#67a9cf', '#d1e5f0', '#f7f7f7', '#fddbc7', '#ef8a62', '#b2182b'].map(rgb);
  const change = (d) => { const x = (0.5 - Math.max(-30, Math.min(30, d)) / 60) * 6, i = Math.min(5, Math.floor(x)); return 'rgb(' + DIV[i].map((q, k) => Math.round(q + (DIV[i + 1][k] - q) * (x - i))).join(',') + ')'; };
  const diff = () => mode === 'diff' && !!edited, against = () => (diff() ? params : PRESETS[0].params), profiles = () => (edited ? edited.profiles : null);
  const custom = () => name === 'Custom', column = () => CFG.columns[name] || LOS;
  window.__scoreRamp = ramp;

  /* ---- the map ---- */
  const drawnLayers = (m) => (m.getStyle().layers || []).filter((l) => /^(hexagons|circles|census):/.test(l.id) && (l.type === 'fill' || l.type === 'symbol' || l.type === 'circle'));
  const propOf = (l) => (l.type === 'fill' ? 'fill-color' : l.type === 'symbol' ? 'icon-color' : 'circle-color');
  const orig = new Map(), painted = new Map(), OVER = ['feature-state', 'access_override'], isOver = (e) => Array.isArray(e) && e[0] === 'coalesce' && JSON.stringify(e[1]) === JSON.stringify(OVER);
  let shownAs = MAIN;
  const STOPS0 = STOPS.slice(); window.addEventListener('palettechange', () => { STOPS.splice(0, 9, ...(ColorCols.ramp('los', 9) || STOPS0)); version++; clear(); colourBy(); paint(); });   // the colour map chosen in the panel (colorcols.js)
  function estimate(o) {   // the layer's own colours, over the baked score read through the curve of the scoring on show
    if (diff()) return ['coalesce', ['feature-state', 'access_override'], change(0)];
    const U = window.__uSample || {}, same = U.exactName; if (same) return JSON.parse(o.split('"' + LOS + '"').join('"' + (CFG.columns[same] || LOS) + '"'));
    return (U.colours && U.colours(LOS, ramp)) || JSON.parse(o);
  }
  function colourBy() {   // the layers that colour by the level of service take the scoring's column; under a Custom score they show the estimate of its curve at once, until its exact values come
    const m = map(); if (!m || !m.getStyle()) return; shownAs = name;
    for (const l of drawnLayers(m)) {
      const p = propOf(l), cur = m.getPaintProperty(l.id, p); if (!cur) continue;
      if (!orig.has(l.id)) { if (!isOver(cur) || JSON.stringify(cur).indexOf('"' + LOS + '"') < 0) continue; orig.set(l.id, JSON.stringify(cur)); }
      const o = window.ColorCols ? ColorCols.recolour(orig.get(l.id)) : orig.get(l.id), next = custom() ? estimate(o) : JSON.parse(o.split('"' + LOS + '"').join('"' + column() + '"'));
      if (JSON.stringify(next) !== JSON.stringify(cur)) m.setPaintProperty(l.id, p, next);
    }
  }
  function clear() { const m = map(); painted.forEach((v, k) => { const [source, sourceLayer, id] = k.split('\u0001'); try { m.removeFeatureState({ source, sourceLayer, id }, 'access_override'); } catch (e) { /* the tile is gone */ } }); painted.clear(); }
  const unitOf = (layer) => { const h = /h3_(\d+)/.exec(layer); if (h) return 'h3_' + h[1]; const c = /census_([a-z]+)/.exec(layer); return c ? (CFG.levels || {})[c[1]] || c[1] : null; };
  /* the finest level on screen: what the sample has to resolve */
  function drawn() {
    const m = map(), z = m.getZoom(), rank = (n) => { const i = __uSample.levels().indexOf(n); return i; }; let best = null;
    for (const l of drawnLayers(m)) {
      if (z < (l.minzoom || 0) || z >= (l.maxzoom || 24) || (l.layout && l.layout.visibility === 'none')) continue;
      const op = m.getPaintProperty(l.id, l.type === 'fill' ? 'fill-opacity' : l.type === 'symbol' ? 'icon-opacity' : 'circle-opacity'); if (op === 0) continue;
      const u = unitOf(l.id); if (u && rank(u) >= 0 && (!best || rank(u) > rank(best))) best = u;
    }
    return best;
  }
  function valueAt(level, id) {
    let u = __uSample.unit(level, id); const h = /^h3_(\d+)$/.exec(level);
    for (let r = h ? +h[1] - 1 : 0; !u && r >= 5; r--) if (__uSample.levels().indexOf('h3_' + r) >= 0) u = __uSample.unit('h3_' + r, h3.cellToParent(id, r));   // a hexagon where nobody lives takes the value around it
    return u;
  }
  let dirty = false, free = 0;   // tiles or values have come since the last paint of a map at rest; when the next paint may start
  function paint() {
    const m = map(); if (!custom() || !m) return; const layers = drawnLayers(m).filter((l) => orig.has(l.id)).map((l) => l.id); if (!layers.length) return; const t0 = performance.now();
    for (const f of m.queryRenderedFeatures({ layers })) {
      if (f.id == null) continue; const level = unitOf(f.sourceLayer || f.source); if (!level) continue;
      const k = f.source + '\u0001' + f.sourceLayer + '\u0001' + f.id; if (painted.get(k) === version) continue;
      const u = valueAt(level, String(f.id)); if (!u) continue;
      m.setFeatureState({ source: f.source, sourceLayer: f.sourceLayer, id: f.id }, { access_override: diff() ? change(u[0] - u[1]) : ramp(u[0]) }); painted.set(k, version);
    }
    free = performance.now() + Math.max(100, 3 * (performance.now() - t0));
  }
  function forget() {   // the colours of an earlier Custom score, out of view: the estimate of the present one is nearer
    const m = map(); painted.forEach((v, k) => { if (v === version) return; const [source, sourceLayer, id] = k.split('\u0001'); try { m.removeFeatureState({ source, sourceLayer, id }, 'access_override'); } catch (e) { /* the tile is gone */ } painted.delete(k); });
  }
  let job = Promise.resolve(), waiting = false;
  function refresh() {   // one job at a time; what changed meanwhile is done by one more
    if (!custom()) return Promise.resolve(); if (waiting) return job; waiting = true;
    return (job = job.then(async () => { waiting = false; const v = version; busy(true); try { if (await __uSample.load(CFG.area)) { __uSample.drawn = drawn; __uSample.onCoarse = () => { if (v === version) colourBy(); }; await __uSample.prepare(params, against(), profiles(), PRESETS); if (v === version) { colourBy(); paint(); forget(); dirty = true; map().triggerRepaint(); } } } finally { busy(false); } }));
  }
  const beforeReach = async () => { if (!custom() && PRESETS && await __uSample.load(CFG.area)) await __uSample.use(params || PRESETS[0].params, PRESETS[0].params, profiles(), PRESETS); };   // the best stops of a hexagon under a baked scoring
  (window.__uSample = window.__uSample || {}).beforeReach = beforeReach;
  let jobs = 0; const busy = (on) => { jobs = Math.max(0, jobs + (on ? 1 : -1)); const b = $('scoreBusyDot'); if (b) b.style.visibility = jobs ? 'visible' : 'hidden'; };
  /* what national_share.js needs for the transit share of the scoring on show; null: the baked one */
  const ask = () => (name === MAIN || !params ? null : custom() ? { key: JSON.stringify(params) + '|' + (edited ? edited.profiles.version : ''), params, profiles: profiles(), presets: PRESETS, model: MAIN } : { key: name, params: null, profiles: null, presets: PRESETS, model: name });
  const withShare = (t, d, area) => (window.__scoreApi.shareOfTable ? window.__scoreApi.shareOfTable(t, d, CFG.stats + encodeURIComponent(area || '-') + '/') : t);

  /* ---- the statistics: the rows of the area on show with the scoring's level of service ---- */
  /* the correlations of a table that was not analysed with this scoring, or not at all (a municipality: `__variables` are those of its province), worked out here */
  function correlate(t, d, area, stale) {
    const from = d.__variables || d.correlation; if (!from || !window.__scoreCorLive || !t.equity_curve) return t; const again = () => { if (window.__statsTab === 'correlation' && window.__scopeRerender) window.__scopeRerender(); };
    t.correlation = { pending: true };
    window.__scoreCorLive.compute(area, from, stale, t).catch((x) => { console.warn('correlation', x); return null; }).then((r) => { t.correlation = r || (stale() ? undefined : {}); again(); }); return t;
  }
  const made = new WeakMap();   // table -> {key, table with the scoring's column}
  /* the table with some columns of its own; the columns loaded one by one at their first read (transitlos.map.lazy_stats) stay unread, and are read once for both tables */
  function withColumns(d, own) {
    const p = Object.getOwnPropertyDescriptors(d);
    for (const k in p) if (p[k].get) p[k] = { enumerable: true, configurable: true, get: () => d[k], set(v) { Object.defineProperty(this, k, { value: v, writable: true, configurable: true, enumerable: true }); } };
    for (const k in own) p[k] = { value: own[k], writable: true, configurable: true, enumerable: true };
    return Object.defineProperties({}, p);
  }
  function under(d, area) {
    if (!d || !Array.isArray(d[LOS])) return d;
    if (name === MAIN) return d.__variables && !d.correlation ? correlate(d, d, area, () => name !== MAIN) : d;
    const key = custom() ? 'v' + version : name, have = made.get(d); if (have && have.key === key) return have.t;
    if (!custom()) { if (!Array.isArray(d[column()])) return d; const t = withColumns(d, { [LOS]: d[column()], correlation: d.correlation_literature, equity_areas: d.equity_areas_literature, equity_curve: d.equity_curve_literature || (d.equity_curve && { field: d.equity_curve.field }) }); made.set(d, { key, t }); withShare(t, d, area); return d.__variables ? correlate(t, d, area, () => (made.get(d) || {}).key !== key) : t; }
    if (!have || have.want !== key) {
      const e = have || { key: null, t: d }; e.want = key; made.set(d, e);
      refresh().then(() => __uSample.rows(CFG.stats + encodeURIComponent(area || '-') + '/', d.h3_cell)).then((v) => {
        if (!v || e.want !== key) return; const t = withColumns(d, { [LOS]: v.map((u, i) => (!u ? d[LOS][i] : diff() ? u[0] : Math.max(0, Math.min(100, d[LOS][i] + u[0] - u[1])))) }); delete t.correlation; if (d.equity_curve) t.equity_curve = { field: d.equity_curve.field, fitOn: t[LOS] }; e.key = key; e.t = t; withShare(t, d, area);   // the plot fits the curves of this scoring (stats_potential.js)
        correlate(t, d, area, () => e.want !== key);
        window.__statsVersion = (window.__statsVersion || 0) + 1; if (window.__scopeRerender) window.__scopeRerender(); window.dispatchEvent(new Event('statsarealoaded'));
      }).catch((x) => console.warn('scoring of the statistics', x));
    }
    return have ? have.t : d;
  }
  function wrapStats() {
    if (!window.__scopeData || window.__scopeData.scored) return false;
    const f = window.__scopeData, g = function (area) { return under(f(area), window.__scopeFile ? window.__scopeFile(area) : null); }; g.scored = true; window.__scopeData = g; return true;
  }
  /* ---- the ranking and the score at the top of the page: the rows of the level on show take the scoring's own means ---- */
  const UNIT = CFG.units, OWN = ['mean_population', 'median_population', 'mean_unweighted', 'median_unweighted'], levelsDone = new Map();
  /* a UN metropolitan area is made of whole municipalities (the `metro` of their rows), an urban core of census sections (`core`): the values of the parts, Map(id -> number or [number, ...]), as the people-weighted means of the areas; the other levels as they are */
  const PARTS = { metro: 'place', core: 'section' };
  function toMetro(m, level) {
    if (!PARTS[level]) return m;
    const by = new Map(); for (const r of ((window.__rkDATA || {}).levels || {})[PARTS[level]] || []) { const v = r[level] && m.get(String(r.id)), w = r.w_population; if (v == null || !(w > 0)) continue; const a = [].concat(v); let e = by.get(r[level]); if (!e) by.set(r[level], e = { w: 0, s: a.map(() => 0), one: !Array.isArray(v) }); e.w += w; a.forEach((x, i) => { e.s[i] += w * x; }); }
    return new Map([...by].map(([k, e]) => [k, e.one ? e.s[0] / e.w : e.s.map((x) => x / e.w)]));
  }
  function rankRows(level) {   // -> true when rows took other values
    const tables = [window.__rkDATA, window.__rkTOP].filter((q) => q && q.levels && q.levels[level]), key = name === MAIN ? MAIN : 'v' + version; if (!tables.length || !UNIT[level]) return false; let changed = false;
    const V = levelsDone.get(level), use = V && V.key === key ? V.map : null; if (name !== MAIN && !use) {
      if (!V || V.want !== key) { const e = V || { key: null, map: null }; e.want = key; levelsDone.set(level, e); busy(true);
        __uSample.load(CFG.area).then(() => __uSample.all(UNIT[level], params, PRESETS[0].params, PRESETS, profiles())).then((m) => { if (e.want !== key || !m) return; e.key = key; e.map = toMetro(m, level); rankRows(level); if (window.__statsTab === 'ranking' && window.__renderActiveTab) window.__renderActiveTab(); }).catch((x) => console.warn('scoring of the ranking', x)).then(() => busy(false)); }
      return false;
    }
    for (const q of tables) if (q['scored_' + level] !== key) {
      q['scored_' + level] = key; changed = true;
      for (const r of q.levels[level]) {
        if (!r.__built) r.__built = Object.fromEntries(OWN.map((c) => [c, r[c]])); for (const c of OWN) { const b = r.__built[c]; if (b === undefined) delete r[c]; else r[c] = b; } if (!use) continue;
        const u = use.get(String(level === 'state' ? r.state : r.id)), b = r.__built.mean_population; for (const c of OWN) if (r.__built[c] !== undefined) r[c] = null;
        if (u && b != null) r.mean_population = Math.max(0, Math.min(100, custom() ? b + u[0] - u[1] : u[0]));   // the sample gives the change from the fitted score, which the table has exactly
      }
    }
    return changed;
  }
  function rankAll() { const L = window.__rkLast && window.__rkLast.level, z = map() ? map().getZoom() : 0; ['state', ...(z >= 8 ? ['county'] : []), ...(z >= 10 ? ['place'] : [])].concat(L ? [L] : []).forEach((l, i, a) => { if (a.indexOf(l) === i && rankRows(l) && l === L && window.__statsTab === 'ranking' && window.__renderActiveTab) window.__renderActiveTab(); }); }
  window.addEventListener('scoringchange', rankAll); { const f = window.__onRankRendered; window.__onRankRendered = function () { if (f) f(); rankAll(); }; }
  /* the card of a place */
  const later = (o, row) => { const p = window.__scoreApi.shareOfCell && window.__scoreApi.shareOfCell(o.cell, row.predicted_transit_share); Object.defineProperty(row, '__shareBase', { value: row.predicted_transit_share, enumerable: false }); delete row.predicted_transit_share; Object.defineProperty(row, '__share', { value: p, enumerable: false }); };   // the share comes a moment after the score
  function wrapCell() {
    if (!window.__cellPopupProvider || window.__cellPopupProvider.scored) return false;
    const f = window.__cellPopupProvider, g = async (lng, lat) => {
      const o = await f(lng, lat); if (!o || !o.row || name === MAIN) return o; const row = Object.assign({}, o.row);
      if (!custom()) { if (row[column()] == null) return o; row[LOS] = row[column()]; const q = (s) => ({ name: s.name, pct: (k, v) => s.pct(k === LOS ? column() : k, v) }); later(o, row); return Object.assign({}, o, { row, scopes: (o.scopes || []).map(q) }); }
      await refresh(); const own = await __uSample.at(o.cell), u = own || valueAt('h3_' + h3.getResolution(o.cell), o.cell); if (u) row[LOS] = own && !diff() && row[LOS] != null ? Math.max(0, Math.min(100, row[LOS] + u[0] - u[1])) : u[0]; later(o, row); return Object.assign({}, o, { row });
    }; g.scored = true; window.__cellPopupProvider = g; return true;
  }
  /* a stop: its three factors and their product under the scoring on show */
  window.__stopScored = function (p) {
    if (name === MAIN || p.stop_score == null || !params) return p; const S = Scoring.prepare(params), md = ['bus', 'tram', 'rail'].indexOf(p.station_mode || p.mode), v = Scoring.stopParts(S, Math.max(0, md), +p.headway_minutes, +p.avg_speed_kmh);
    const out = new Float32Array(1); Scoring.stopScores(S, [Math.max(0, md)], [+p.headway_minutes], [+p.avg_speed_kmh], 1, out);
    return Object.assign({}, p, { mrc_score: 100 * v.mode, speed_score: 100 * v.speed, frequency_score: 100 * v.headway, stop_score: 100 * out[0] });
  };
  window.__scoreCellValue = (id) => { if (!custom()) return null; const u = valueAt('h3_' + h3.getResolution(id), id); return u ? { score: u[0], base: u[1] } : null; };   // base: the fitted score (the same scoring without the edits while the change is shown)

  /* ---- the choice of the scoring, at the top of the Scoring tab ---- */
  function choose(n, p) {
    name = n; version++; if (n !== 'Custom') { params = PRESETS.find((q) => q.name === n).params; clear(); } else params = p || params; const s = $('scorePreset'); if (s) s.value = n;
    colourBy(); window.__statsVersion = (window.__statsVersion || 0) + 1; if (custom()) refresh(); if (window.__scopeRerender) window.__scopeRerender(); window.dispatchEvent(new Event('scoringchange')); if (window.__topBarRefresh) window.__topBarRefresh();
  }
  const forCustom = () => { const f = PRESETS[0], p = JSON.parse(JSON.stringify(f.params)); p.curve_specs = JSON.parse(JSON.stringify(f.custom)); return p; };
  let customParams = null;
  const redraw = () => choose('Custom', params);   // every colour, table and card follows
  window.__scoreApi = { ask, busy, toMetro, units: UNIT, levelOf: unitOf, presetName: () => name, params: () => params, colour: () => mode, setColour: (m) => { mode = m; redraw(); }, baked: () => PRESETS, edited: () => !!edited && custom(), setEdited: (e) => { edited = e; if (custom()) redraw(); },
    presets: () => [{ name: MAIN, params: forCustom() }], defaults: () => PRESETS[0] && PRESETS[0].params, setParams: (p) => { customParams = JSON.parse(JSON.stringify(p)); choose('Custom', customParams); } };
  const curveOn = { what: 'headway' };
  function curves() {   // Fit, Literature and, when on show, the Custom score, drawn as in the cities
    const el = $('scoreFn'); if (!el || !window.__scoreCurves) return; const specs = (p) => { const c = JSON.parse(JSON.stringify(p.params)); if (!c.curve_specs && p.custom) c.curve_specs = p.custom; return c; };
    __scoreCurves(el, PRESETS.map((p) => ({ name: p.name, cur: specs(p), map: p.share_mapping || null, band: p.band })).concat(custom() ? [{ name: 'Custom', cur: JSON.parse(JSON.stringify(params)), map: null }] : []), curveOn);
  }
  function dots() { if (!CFG.points || window.__statsTab !== 'share') return; const p = PRESETS.find((q) => q.name === (custom() ? MAIN : name)); if (p) window.__shareDots($('scoreShare'), CFG.area + 'share_points.json', p.name, p.share_mapping); }   // the areas of the surveys and the curve of the scoring
  window.addEventListener('scoringchange', () => { curves(); dots(); });
  function build() {
    const t = $('statsTab_discretization'); if (!t || $('scorePreset') || !PRESETS.length) return;
    const d = document.createElement('div'); d.style.cssText = 'display:flex;gap:8px;align-items:center;margin:0 0 12px';
    d.innerHTML = '<label for="scorePreset">Scoring</label><select id="scorePreset" style="flex:1;min-width:0">' + PRESETS.map((p) => `<option value="${p.name}">${p.name}</option>`).join('') + '<option value="Custom">Custom</option></select><button type="button" id="scoreConfigure">Configure</button><span id="scoreBusyDot" style="visibility:hidden;width:8px;height:8px;border-radius:50%;background:#2a6fdb"></span>';
    d.querySelectorAll('button').forEach((b) => { b.style.cssText = 'font:inherit;color:inherit;border:1px solid rgba(110,125,145,.5);background:transparent;border-radius:8px;height:34px;padding:0 14px;cursor:pointer'; });
    const fn = document.createElement('div'), st = document.createElement('style'); fn.id = 'scoreFn'; fn.style.marginTop = '12px'; d.className = 'scPick'; if (CFG.points && window.__shareTab) __shareTab(dots); t.appendChild(fn);
    st.textContent = '#statsTab_discretization > :not(#scoreR2):not(#scoreFn):not(.scPick){display:none !important}'; document.head.appendChild(st);   // the curves of the page's template are those of the literature only
    t.insertBefore(d, t.firstChild); setTimeout(curves, 0); $('scorePreset').onchange = (e) => (e.target.value === 'Custom' ? choose('Custom', customParams || (customParams = forCustom())) : choose(e.target.value));
  }
  fetch(CFG.presets).then((r) => r.json()).then((p) => {
    PRESETS = p; params = p[0].params; new MutationObserver(build).observe(document.documentElement, { childList: true, subtree: true }); build();
    const t = setInterval(() => { if (wrapStats() | wrapCell()) return; if (window.__scopeData && window.__cellPopupProvider) clearInterval(t); }, 300);
    const m = setInterval(() => { const q = map(); if (!q) return; clearInterval(m); q.on('moveend', () => { dirty = true; refresh(); rankAll(); }); q.on('sourcedata', (e) => { if (e.tile) dirty = true; });
      q.on('render', () => { if (dirty && custom() && performance.now() > free) paint(); }); q.on('idle', () => { if (!custom()) return; if (dirty) { dirty = false; paint(); } job.then(() => __uSample.near(0.5)).catch(() => 0); }); q.on('styledata', () => { if (shownAs !== name) colourBy(); }); }, 200);
  });
})();
