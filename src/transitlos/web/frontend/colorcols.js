/* "Color by" any census column (window.COLUMN_CFG, transitlos.web.column_cfg): the control where the page has none, and the colours of the cells and census polygons with round bins by the kind of the column.
 * Values: the tile; else the census attribute files (polygons) or the cell tables (hexagons). */
(function (root) {
  'use strict';
  const SPECIAL = ['level_of_service', 'est_share', 'base_share', 'diff_share', 'diff_los'];
  const SEQ = ['#6aa8d8', '#468cc8', '#2a6fb5', '#13549e', '#083b80'];
  const DIV = ['#b2182b', '#ef8a62', '#fddbc7', '#f7f7f7', '#d1e5f0', '#67a9cf', '#2166ac'];
  const P = root.ColorCols = {};

  /* ---- colour maps the user can take instead of the default: the level of service is red-yellow-green, a column blue, unless chosen otherwise in this visit ---- */
  const LOS = ['#d73027', '#f46d43', '#fdae61', '#fee08b', '#ffffbf', '#d9ef8b', '#a6d96a', '#66bd63', '#1a9850'];
  const MAPS = {
    Viridis: ['#440154', '#472d7b', '#3b528b', '#2c728e', '#21918c', '#28ae80', '#5ec962', '#addc30', '#fde725'],
    Cividis: ['#00224e', '#213b6e', '#4c556c', '#6c6e72', '#8e8978', '#b2a570', '#d9c25c', '#fee838'],
    Plasma: ['#0d0887', '#5302a3', '#8b0aa5', '#b83289', '#db5c68', '#f48849', '#febd2a', '#f0f921'],
    'Red-yellow-blue': ['#d73027', '#f46d43', '#fdae61', '#fee090', '#ffffbf', '#e0f3f8', '#abd9e9', '#74add1', '#4575b4'],
  };
  const chosen = { los: '', col: '' }, kind = () => (P.is(root.__colorBy) || /_share$/.test(root.__colorBy || '') ? 'col' : 'los');
  P.palettes = () => [['', kind() === 'los' ? LOS : SEQ], ...(kind() === 'los' ? [['Blue', SEQ]] : [['Red-yellow-green', LOS]]), ...Object.entries(MAPS)];
  P.palette = () => chosen[kind()];
  const colours = (name) => (name === 'Blue' ? SEQ : name === 'Red-yellow-green' ? LOS : MAPS[name] || null);
  const hex = (c) => (c[0] === '#' ? c : '#' + c.match(/\d+/g).slice(0, 3).map((v) => (+v).toString(16).padStart(2, '0')).join(''));
  /** The chosen ramp of the level of service ('los') or of a column ('col') with n colours; null: the default. */
  P.ramp = (k, n) => { const c = colours(chosen[k]); return c && Array.from({ length: n }, (_, i) => hex(root.FancyMaps.colorby.at(c, i / (n - 1)))); };
  /** The text of a layer's colours with the chosen ramp of the level of service. */
  P.recolour = (text) => { const c = P.ramp('los', LOS.length); return c ? LOS.reduce((t, h, i) => t.split('"' + h + '"').join('"' + c[i] + '"'), text) : text; };
  P.choose = (name) => { chosen[kind()] = name; root.dispatchEvent(new Event('palettechange')); root.dispatchEvent(new Event('colorbychange')); if (root.__scoreRepaintBuildings) root.__scoreRepaintBuildings(); };

  /** Short text of a number, at most 3 significant figures. */
  P.short = (v) => {
    if (v == null || v !== v) return '–';
    const a = Math.abs(v), k = a >= 1e9 ? [1e9, 'B'] : a >= 1e6 ? [1e6, 'M'] : a >= 1e3 ? [1e3, 'k'] : [1, ''];
    return Number((v / k[0]).toPrecision(3)) + k[1];
  };
  /**
   * The scale of a column from its values: {categories: {value: colour}} or {edges, colours, percent}. Edges: FancyMaps.colorby.roundEdges, so skewed counts keep a gradation.
   * @param {string} kind count, share, ratio, numeric or categorical (empty: guessed from the values)
   */
  P.scale = (kind, values, palette) => {
    const seen = values.filter((v) => v !== null && v !== undefined && v !== '');
    if (kind === 'categorical' || kind === 'text' || seen.some((v) => typeof v === 'string' && isNaN(+v))) {
      const cats = [...new Set(seen.map(String))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true })), C = palette || ['#2a6fdb', '#e07b1a', '#0072b2', '#d55e00', '#7b4fb3', '#8c6d3f', '#d64f92', '#4a8a96'];
      return { categories: Object.fromEntries(cats.map((c, i) => [c, C[i % C.length]])) };
    }
    const s = seen.map(Number).filter(isFinite).sort((a, b) => a - b);
    if (!s.length) return null;
    const percent = kind === 'share' && s[s.length - 1] <= 1.0001;
    let edges = root.FancyMaps.colorby.roundEdges(s);
    if (edges.length < 2) edges = [edges[0], edges[0] + (percent ? 0.01 : 1)];
    const ramp = edges[0] < 0 && edges[edges.length - 1] > 0 ? DIV : P.ramp('col', SEQ.length) || SEQ, n = edges.length - 1;
    const colours = edges.slice(0, n).map((_, i) => root.FancyMaps.colorby.at(ramp, n > 1 ? i / (n - 1) : 0.5));
    return { edges, colours, percent };
  };
  /** The fixed scale of a column with classes ([[value, label, colour], ...]). */
  P.classes = (list) => ({ categories: Object.fromEntries(list.map((x) => [x[0], x[2]])), labels: Object.fromEntries(list.map((x) => [x[0], x[1]])) });
  /** The colour of a value on a scale, or null without value. */
  P.colour = (scale, v) => {
    if (v === null || v === undefined || v === '' || !scale) return null;
    if (scale.categories) return scale.categories[String(v)] || '#999999';
    if (!isFinite(+v)) return null;
    let i = 0; while (i < scale.colours.length - 1 && +v >= scale.edges[i + 1]) i++;
    return scale.colours[i];
  };
  /** The text of an edge or value: percentages for shares of 0 to 1. */
  P.text = (scale, v) => (scale && scale.percent ? P.short(100 * v) + '%' : P.short(v));
  /** The census columns for a list: the visible ones of the simplified census first, both parts in the page's order of relevance. */
  P.ordered = (cols, order, visible) => { const s = order ? order(cols) : cols; return visible ? [...s.filter(visible), ...s.filter((c) => !visible(c))] : s; };
  /** Whether this script colours the choice. */
  P.is = (f) => !!f && SPECIAL.indexOf(f) < 0;

  if (!root.document || !root.COLUMN_CFG) return;
  const CFG = root.COLUMN_CFG, map = () => root.__mainMap || root.__map;
  root.__colorCols = P;
  P.columns = () => P.ordered(CFG.cols, root.__colOrderFor && ((c) => root.__colOrderFor('opacitySelect', c)), root.__colVisible && ((c) => root.__colVisible(c, 'opacitySelect')));
  P.label = (c) => { const L = root.__fieldLabelsFor ? root.__fieldLabelsFor([c]) : {}; return L[c] || c; };
  const field = () => (P.is(root.__colorBy) ? root.__colorBy : null);

  /* ---- values ---- */
  const fetched = new Map(), json = (u) => { if (!fetched.has(u)) fetched.set(u, fetch(u).then((r) => (r.ok ? r.json() : null)).catch(() => null)); return fetched.get(u); };
  const done = new Map(), want = (u) => { if (done.has(u)) return done.get(u); done.set(u, undefined); pending++; json(u).then((d) => { done.set(u, d); pending--; later(); }); return undefined; };
  let pending = 0, table = null;
  const crc = (() => { const t = []; for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; }
    return (s) => new TextEncoder().encode(s).reduce((c, b) => t[(c ^ b) & 255] ^ (c >>> 8), 0xFFFFFFFF) ^ 0xFFFFFFFF; })();
  function polygon(level, id, f) {
    const ix = want(CFG.attrs + 'index.json'), e = ix && ix[level]; if (!e) return ix === undefined ? undefined : null;
    const b = want(CFG.attrs + level + '/' + ((crc(id) >>> 0) % e.buckets) + '.json');
    return b === undefined ? undefined : (b && b[id] && b[id][f] !== undefined ? b[id][f] : null);
  }
  const asked = new Map();
  function cell(id, res, f) {
    const h3 = root.h3, r = res >= 9 ? 9 : CFG.coarse.indexOf(res) >= 0 ? res : null; if (r === null || !h3 || !root.__cellTable) return null;
    const T = root.__cellTable(CFG.cells + (r === 9 ? '' : 'r' + r + '/')), key = res === r ? id : h3.cellToParent(id, r), v = T.value(f, key);
    if (v !== undefined) return v !== null && res > r && CFG.kinds[f] === 'count' ? v / Math.pow(7, res - r) : v;
    const t = r + '|' + f + '|' + h3.cellToParent(key, Math.min(6, r));
    if (!asked.has(t)) { asked.set(t, [key]); pending++; T.load(f, [key]).then(() => { pending--; later(); }, () => { pending--; }); }
    return T.value(f, key) === undefined ? undefined : null;
  }
  const isCellLayer = (l) => /^(hexagons|circles):h3_\d+|^census:census_/.test(l.source || '') && (l.type === 'fill' || l.type === 'circle' || (l.type === 'symbol' && l.metadata && l.metadata.circle_symbol));
  const info = (f) => { const c = /^census_(.+)$/.exec(f.sourceLayer || ''); return c ? { level: f.sourceLayer } : { res: +(/h3_(\d+)/.exec(f.source) || [])[1] }; };
  function value(ft, col) {
    const p = ft.properties || {}, i = info(ft);
    if (p[col] !== undefined && p[col] !== null) return p[col];
    return i.level ? polygon(i.level, String(p.GEOID || p['_' + i.level + '_GEOID'] || ft.id), col) : cell(String(ft.id), i.res, col);
  }

  /* ---- paint ---- */
  const saved = new Map(), states = new Map(), scales = new Map(), seen = new Map();
  let painted = '';
  const MINE = ['coalesce', ['feature-state', 'cbv'], 'rgba(0,0,0,0)'];
  const prop = (l) => (l.type === 'fill' ? 'fill-color' : l.type === 'symbol' ? 'icon-color' : 'circle-color');
  function restore() {
    const m = map(); if (!m) return;
    saved.forEach(([pr, v, l], id) => { if (m.getLayer(l || id)) m.setPaintProperty(l || id, pr, v); }); saved.clear();
    states.forEach((v, k) => { const [source, sourceLayer, id] = k.split('\u0001'); try { m.removeFeatureState({ source, sourceLayer, id }, 'cbv'); } catch (e) {} }); states.clear();
    scales.clear(); seen.clear(); painted = '';
  }
  /** No column: outlines without fill; the buildings are gray. */
  const PLAIN = 'rgb(185,192,201)', LINE = { fill: [['fill-color', 'rgba(0,0,0,0)'], ['fill-outline-color', '#7d8794']], circle: [['circle-color', 'rgba(0,0,0,0)'], ['circle-stroke-color', '#7d8794'], ['circle-stroke-width', 1], ['circle-stroke-opacity', 1]],
    symbol: [['icon-color', 'rgba(110,122,138,.3)']] };
  function plain(m) {
    m.getStyle().layers.filter((l) => isCellLayer(l) && (l.layout || {}).visibility !== 'none').forEach((l) => LINE[l.type].forEach(([pr, v]) => {
      const now = m.getPaintProperty(l.id, pr); if (JSON.stringify(now) === JSON.stringify(v)) return;
      const k = l.id + '\u0001' + pr; if (!saved.has(k)) saved.set(k, [pr, now, l.id]); m.setPaintProperty(l.id, pr, v);
    }));
    const box = document.getElementById('colorByLegend'); if (box) { box.innerHTML = box.__html = ''; box.style.display = 'none'; }
    const own = root.__buildingCells ? 'b' + root.__buildingCells().length : ''; if (own !== painted && root.__scoreRepaintBuildings) { painted = own; root.__scoreRepaintBuildings(); }
  }
  function apply() {
    const m = map(), col = field(); if (!m || !col || !m.getStyle()) return;
    if (col === 'none') { plain(m); return; }
    const layers = m.getStyle().layers.filter((l) => isCellLayer(l) && (l.layout || {}).visibility !== 'none');
    for (const l of layers) {
      const now = m.getPaintProperty(l.id, prop(l));
      if (JSON.stringify(now) !== JSON.stringify(MINE)) { saved.set(l.id, [prop(l), now]); m.setPaintProperty(l.id, prop(l), MINE); }
    }
    const own = root.__buildingCells ? [...new Set(root.__buildingCells().map((c) => root.h3.cellToParent(c, 9)))] : [];   // the Buildings geometry (score_3d.js) has no cell layer: values of the finest hexagons
    if (!layers.length && !own.length) return;
    const feats = !layers.length ? [] : m.queryRenderedFeatures({ layers: layers.map((l) => l.id) }).filter((f) => f.id !== undefined && f.id !== null);
    const vals = feats.map((f) => value(f, col)), groups = new Map();
    feats.forEach((f, i) => { const g = info(f).level || 'h' + info(f).res; if (!groups.has(g)) groups.set(g, []); if (vals[i] !== undefined && vals[i] !== null) groups.get(g).push(vals[i]); });
    if (own.length) groups.set('h9', own.map((c) => cell(c, 9, col)).filter((v) => v !== undefined && v !== null));
    groups.forEach((v, g) => {   // fixed once a level has all its values; polygons take the quantiles of the whole level where the build wrote them
      if (scales.has(g) && scales.get(g).final) return;
      const ix = done.get(CFG.attrs + 'index.json'), q = ix && ix[g] && ix[g].q && ix[g].q[col], fixed = (CFG.classes || {})[col], s = fixed ? P.classes(fixed) : P.scale(CFG.kinds[col], q || v, root.FancyMaps.colorby.CATEGORICAL);
      if (s) scales.set(g, Object.assign(s, { final: !!q || (!pending && v.length > 20) }));
    });
    let changed = false;
    feats.forEach((f, i) => {
      const g = info(f).level || 'h' + info(f).res, c = P.colour(scales.get(g), vals[i]), k = f.source + '\u0001' + (f.sourceLayer || '') + '\u0001' + f.id;
      if (!c || states.get(k) === c) return;
      changed = true; states.set(k, c); m.setFeatureState({ source: f.source, sourceLayer: f.sourceLayer, id: f.id }, { cbv: c });
    });
    const z = own.length ? 'h9' : info(feats[0] || {}).level || 'h' + info(feats[0] || { source: '' }).res;
    legend(scales.get(z) || scales.values().next().value);
    const sig = own.length ? JSON.stringify([col, scales.get('h9'), own.length, (groups.get('h9') || []).length]) : '';   // only on news: a repaint ends in 'idle', which calls this again
    if ((changed || sig !== painted) && root.__scoreRepaintBuildings) { painted = sig; root.__scoreRepaintBuildings(); }
  }
  P.cell = (id, res) => {   // finer than the finest hexagons (a building's cell): that hexagon's value
    if (field() === 'none') return PLAIN;
    const f = field(), r = Math.min(res, 9), v = f ? cell(r < res ? root.h3.cellToParent(String(id), r) : String(id), r, f) : null, s = scales.get('h' + r) || scales.values().next().value;
    return f ? P.colour(s, v) : null;
  };
  let timer = null; const later = () => { clearTimeout(timer); timer = setTimeout(apply, 120); };
  function legend(s) {
    const box = document.getElementById('colorByLegend'); if (!box || !s) return;
    const html = s.categories ? Object.entries(s.categories).map(([v, c]) => '<div style="display:flex;gap:6px;align-items:center"><i style="width:11px;height:11px;border-radius:3px;background:linear-gradient(' + c + ',' + c + ')"></i><span>' + String((s.labels || {})[v] || v).replace(/</g, '&lt;') + '</span></div>').join('')
      : '<div style="display:flex;height:8px;border-radius:2px;overflow:hidden">' + s.colours.map((c) => '<i style="flex:1;background:' + c + '"></i>').join('') + '</div><div style="display:flex;justify-content:space-between;font-size:12px;margin:0 -2px">' + s.edges.map((e) => '<span>' + ((root.__columnText && root.__columnText(field(), e)) || P.text(s, e)) + '</span>').join('') + '</div>';
    box.style.display = ''; if (box.__html !== html) box.innerHTML = box.__html = html;
  }

  /* ---- control, where the page has none ---- */
  function control() {
    const op = document.getElementById('opacitySelect');
    if (root.SCORE_CFG || !op || document.getElementById('colorBySelect')) return;
    const row = document.createElement('div'); row.id = 'colorByRow';
    row.innerHTML = '<label>Color by</label><select id="colorBySelect" style="width:100%"></select><div id="colorByLegend" style="display:none;margin-top:3px"></div>';
    (op.closest('label') || op.closest('.__csel-wrap') || op).before(row);
    const sel = row.querySelector('select');
    root.__colorBy = 'level_of_service';
    for (const [v, t] of [['none', 'No column'], ['level_of_service', 'Level of service'], ...P.columns().map((c) => [c, P.label(c)])]) sel.add(new Option(t, v)); sel.value = 'level_of_service';
    sel.addEventListener('change', () => { root.__colorBy = sel.value; root.dispatchEvent(new Event('colorbychange')); });
  }
  control();
  root.addEventListener('colorbychange', () => { restore(); const b = document.getElementById('colorByLegend'); if (b) { b.__html = null; if (!field() && !root.SCORE_CFG) { b.innerHTML = ''; b.style.display = 'none'; } } setTimeout(apply, 0); }, true);   // capture: before the scripts that paint the level of service
  (function start() { const m = map(); if (!m) return setTimeout(start, 500); m.on('moveend', later); m.on('idle', () => { if (field()) later(); }); })();
})(typeof window !== 'undefined' ? window : globalThis);
