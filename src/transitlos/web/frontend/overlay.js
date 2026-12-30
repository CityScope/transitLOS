/* The overlay control: one geometry drawn with thick dark lines over the fills (metropolitan areas and other outlines, census levels, the native geometry of a census column). With an overlay other than
 * the UN metro areas, a click shows the statistics of its area. window.COLUMN_CFG (transitlos.web.column_cfg). */
(function (root) {
  'use strict';
  const O = root.Overlay = {};
  const DEFAULT = 'o:metro';

  /** The census level of a source level name ("census section" -> "section"). */
  O.level = (name) => String(name || '').toLowerCase().replace(/^census[ _]/, '').replace(/[ _-]+/g, '');
  /**
   * The choices, [value, label]: the UN metro areas, the other outlines, the geometries the census view lacks, the census levels, then every census column, on its native census level (else the finest of the map above the blocks).
   * @param {object} outlines COLUMN_CFG.outlines
   * @param {string[]} levels census levels of the map
   * @param {object} meta {column: {level, name}}
   */
  O.choices = (outlines, extra, levels, meta, cols, levelName) => {
    const out = Object.keys(outlines).sort((a, b) => (b === 'metro') - (a === 'metro')).map((k) => ['o:' + k, outlines[k].label]);
    (extra || []).forEach((e) => out.push(['x:' + e.id, e.label]));
    levels.forEach((l) => out.push(['l:' + l, levelName(l)]));
    cols.forEach((c) => { const own = O.level((meta[c] || {}).level), l = levels.find((x) => O.level(x) === own) || levels.filter((x) => x !== 'block').pop(); if (l) out.push(['c:' + c + '|' + l, (meta[c] || {}).name || c]); });
    return out;
  };
  /** The rings of a GeoJSON geometry (lines or polygons). */
  O.rings = (g) => (g.type === 'LineString' ? [g.coordinates] : g.type === 'MultiLineString' || g.type === 'Polygon' ? g.coordinates : g.type === 'MultiPolygon' ? g.coordinates.flat() : []);
  /** Whether a point is inside closed rings (even-odd). */
  O.inside = (rings, x, y) => {
    let n = false;
    for (const r of rings) for (let i = 0, j = r.length - 1; i < r.length; j = i++) if ((r[i][1] > y) !== (r[j][1] > y) && x < (r[j][0] - r[i][0]) * (y - r[i][1]) / (r[j][1] - r[i][1]) + r[i][0]) n = !n;
    return n;
  };
  /** The statistics of an area from its cells {column: values}: counts summed, the rest averaged by population. */
  O.aggregate = (table, cols, kinds) => {
    const w = table.population || [], out = {};
    for (const c of cols) {
      const v = table[c]; if (!v) continue;
      let sum = 0, ws = 0, any = false;
      for (let i = 0; i < v.length; i++) {
        if (v[i] === null || v[i] === undefined || !isFinite(v[i])) continue;
        const k = kinds[c] === 'count' ? 1 : w.length ? +w[i] || 0 : 1;
        sum += v[i] * k; ws += k; any = true;
      }
      if (any && (kinds[c] === 'count' || ws > 0)) out[c] = kinds[c] === 'count' ? sum : sum / ws;
    }
    return out;
  };

  if (!root.document || !root.COLUMN_CFG) return;
  const CFG = root.COLUMN_CFG, map = () => root.__mainMap || root.__map;
  const NAMES = { ccaa: 'Autonomous community', province: 'Province', municipality: 'Municipality', district: 'Census district', section: 'Census section', nation: 'Nation', parish: 'Parish', tract: 'Census tract', blockgroup: 'Block group', block: 'Block', county: 'County', state: 'State', place: 'Place' };
  const levelName = (l) => NAMES[l] || l.replace(/^./, (c) => c.toUpperCase());
  const sources = () => Object.fromEntries(Object.entries(root.__mapLevelSources || {}).filter(([k]) => /^census:census_/.test(k)).map(([k, v]) => [k.replace('census:census_', ''), v]));
  let choice = 'none', sel = null;
  const json = {}, load = (u) => json[u] || (json[u] = fetch(u).then((r) => (r.ok ? r.json() : null)).catch(() => null));
  const before = (m) => (m.getStyle().layers.find((l) => /^__stops|^stops|^__route|^routes|^__ao_/.test(l.id)) || {}).id;
  const WIDTH = ['interpolate', ['linear'], ['zoom'], 5, 1, 9, 1.8, 13, 2.8];

  function clear(m) {
    (m.getStyle().layers || []).filter((l) => /^ov-/.test(l.id)).forEach((l) => m.removeLayer(l.id));
    Object.keys(m.getStyle().sources || {}).filter((s) => /^ov-/.test(s)).forEach((s) => m.removeSource(s));
  }
  function lines(m, id, source, extra, dash) {
    m.addLayer(Object.assign({ id: id + '-halo', type: 'line', source, layout: { 'line-join': 'round' }, paint: { 'line-color': '#fff', 'line-opacity': 0.8, 'line-width': ['interpolate', ['linear'], ['zoom'], 5, 2.4, 9, 4, 13, 5.8] } }, extra), before(m));
    m.addLayer(Object.assign({ id, type: 'line', source, layout: { 'line-join': 'round' }, paint: Object.assign({ 'line-color': '#111827', 'line-width': WIDTH }, dash && { 'line-dasharray': dash }) }, extra), before(m));
  }
  /* the outlines the page draws by itself for the selected area (window.__aoOff, column_cfg.dress) stay with the default choice only */
  const native = () => !!root.__areaOutlines && choice === DEFAULT;
  function own() { const off = !!root.__areaOutlines && !native(); if (!!root.__aoOff === off) return; root.__aoOff = off; if (root.__applyAreaOutlines) root.__applyAreaOutlines(root.__currentArea || 'metro'); }
  const picked = () => { const [t, rest] = [choice.slice(0, 1), choice.slice(2)]; return { t, id: rest.split('|')[0], level: t === 'c' ? rest.split('|')[1] : rest }; };
  function draw() {
    const m = map(); if (!m || !m.getStyle() || !sel) return;
    own();
    if (m.__ovChoice === choice && (choice === 'none' || m.getStyle().layers.some((l) => /^ov-/.test(l.id)))) return;
    clear(m); m.__ovChoice = choice;
    if (choice === 'none' || native()) return;
    const p = picked();
    if (p.t === 'l' || p.t === 'c') {
      (sources()[p.level] || []).forEach((src, i) => {
        const extra = { 'source-layer': 'census_' + p.level };
        m.addLayer(Object.assign({ id: 'ov-fill-' + i, type: 'fill', source: src, paint: { 'fill-opacity': 0 } }, extra), before(m));
        lines(m, 'ov-line-' + i, src, extra);
      });
      return;
    }
    const o = p.t === 'o' ? CFG.outlines[p.id] : (CFG.extra || []).find((e) => e.id === p.id);
    if (!o) return;
    m.addSource('ov-outline', { type: 'geojson', data: o.url });
    lines(m, 'ov-line', 'ov-outline', o.key ? { filter: ['==', ['get', o.key], o.value] } : {});
    if (o.dashed) lines(m, 'ov-dash', 'ov-outline', { filter: ['==', ['get', o.key], o.dashed] }, [4, 3]);
  }

  /* ---- click: the statistics of the overlay's area ---- */
  const escape = (t) => String(t).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  let popup = null;
  async function outlineCard(o, id, lng, lat) {
    const data = await load(o.url);
    const hit = ((data || {}).features || []).find((f) => (!o.key || f.properties[o.key] === o.value) && O.inside(O.rings(f.geometry), lng, lat));
    if (popup) popup.remove();
    if (!hit) return;
    const name = hit.properties.name || o.label, stats = CFG.areaStats ? await load(CFG.areaStats) : null;
    let row = stats && stats[id] && stats[id][name];
    if (!row) { const t = (root.__statsData || {})[o.stats]; row = t ? O.aggregate(t, ['level_of_service', 'population', ...CFG.cols], Object.assign({ population: 'count' }, CFG.kinds)) : {}; }
    const C = root.__colorCols, keys = ['level_of_service', 'population', ...(C ? C.columns() : CFG.cols)].filter((k, i, a) => row[k] !== undefined && row[k] !== null && a.indexOf(k) === i);
    const text = (k) => (!C ? row[k] : CFG.kinds[k] === 'share' && Math.abs(row[k]) <= 1.0001 ? C.short(100 * row[k]) + '%' : C.short(row[k]));
    popup = new root.maplibregl.Popup({ maxWidth: '300px' }).setLngLat([lng, lat]).setHTML('<div style="font:12px system-ui,sans-serif;color:#1f2933"><b style="font-size:13px">' + escape(name) + '</b><div style="max-height:240px;overflow:auto;margin-top:4px"><table style="border-collapse:collapse">' +
      keys.map((k) => '<tr><td style="padding:1px 8px 1px 0">' + escape(k === 'level_of_service' ? 'Level of service' : k === 'population' ? 'Population' : C ? C.label(k) : k) + '</td><td style="text-align:right"><b>' + text(k) + '</b></td></tr>').join('') + '</table></div></div>').addTo(map());
  }
  function hook() {
    const open = root.__openCellPopup, m = map();
    if (!open || !m) return setTimeout(hook, 400);
    root.__openCellPopup = function (lng, lat, opts) {
      if (choice !== 'none' && choice !== DEFAULT) {
        const p = picked();
        if (p.t === 'l' || p.t === 'c') {
          const ids = m.getStyle().layers.filter((l) => /^ov-fill/.test(l.id)).map((l) => l.id), f = ids.length && m.queryRenderedFeatures(m.project([lng, lat]), { layers: ids })[0];
          if (f) return open.call(this, lng, lat, Object.assign({}, opts, { feature: f }));
        } else {
          const o = p.t === 'o' ? CFG.outlines[p.id] : (CFG.extra || []).find((e) => e.id === p.id);
          if (o) { outlineCard(o, p.id, lng, lat); return true; }
        }
      }
      return open.apply(this, arguments);
    };
  }

  /* ---- control ---- */
  function control() {
    const box = document.getElementById('layer-switcher'), d = box && box.querySelector('details'), last = d && d.closest('.pnl-b');
    if (!last) return false;
    if (sel) return true;
    const levels = Object.keys(sources()), meta = root.__columnMeta || {}, C = root.__colorCols;
    const list = O.choices(CFG.outlines, CFG.extra, levels, meta, C ? C.columns() : CFG.cols, levelName);
    if (C) list.forEach((x) => { if (x[0][0] === 'c') x[1] = C.label(x[0].slice(2).split('|')[0]); });
    const b = document.createElement('div'); b.className = 'pnl-b';
    b.innerHTML = '<div class="pnl-t"><span>Overlay</span></div><div><select id="overlaySelect" style="width:100%" data-first="' + DEFAULT + '"></select></div>';
    last.parentNode.insertBefore(b, last);
    sel = b.querySelector('select');
    [['none', 'None'], ...list].forEach(([v, t]) => sel.add(new Option(t, v)));
    choice = sel.value = root.__areaOutlines && CFG.outlines.metro ? DEFAULT : 'none';
    sel.addEventListener('change', () => { choice = sel.value; if (popup) popup.remove(); draw(); });
    (function start() { const m = map(); if (!m || !m.isStyleLoaded()) return setTimeout(start, 300); draw(); m.on('idle', draw); })();
    return true;
  }
  hook();
  if (!control()) root.addEventListener('panelready', control);
})(typeof window !== 'undefined' ? window : globalThis);
