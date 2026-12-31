/* Map editor of the  maps: the map's "Draw a new line" button becomes "Edit". In edit mode routes and stations are drawn from the  data
 * (transitlos.web.export.export_routes) and can be changed; the score is recomputed in the browser (ScoreEdit, edit.js) and the cells
 * recoloured by the Scoring tab (score_tab.js, window.__scoreApi).
 *
 *   hover             route / station names; the route under the mouse is highlighted
 *   click a route     its editor (a list to choose from when several routes share the clicked line): mode, headway, speed; add or remove
 *                     stops (then click stations or the map); delete / restore; a new line's name and colour
 *   click a station   its routes as a table (one row per route: mode, headway, speed km/h, score), editable, filterable by mode; the first row
 *                     changes all the shown routes together; a row's x takes the stop off that route; a route's badge opens the route;
 *                     delete / restore the station
 *   New line          click the map to place its stations (within 150 m of a station: that station), or a bend without a stop (the switch in the panel, or a tap on a point), points can be dragged;
 *                     Enter finishes, Backspace removes the last point, Esc cancels
 *   Ctrl+Z            undo; edits are kept in the browser (per map) and can be exported / imported as a file
 * Every change is a factor on whole routes (edit.js). Deleted routes and stations stay on the map, faded, to be restored.
 */
(function () {
  const UI = window.__scoreEditUI, MODES = ['Bus', 'Tram', 'Rail'], WIDTH = [2, 4.6, 7.5];
  let map = null, api = null, D = null, E = null, on = false, tool = 'select', toolRoute = -1, popup = null, popupFor = null, draft = null, pendingStops = false, drawStop = true, drag = null, noClick = 0;
  let sel = null, hidden = [], panel = null, tip = null, history = [];
  const $ = (id) => document.getElementById(id);
  const fmt = (x, d = 1) => (x == null || !isFinite(x) ? '' : (+x).toFixed(d));
  const esc = (t) => String(t == null ? '' : t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const LAYERS = ['fe-sel', 'fe-hov', 'fe-lines-del', 'fe-lines-case', 'fe-lines', 'fe-lines-add', 'fe-lines-hit', 'fe-st-del', 'fe-st', 'fe-st-ring', 'fe-draft-l', 'fe-draft-p'];

  /* ---------------------------------------------------------------- route look */
  function curMode(r) { const e = E.route[r], ri = E.routeInfo(r); return e && e.mode !== null ? e.mode : (ri ? ri.mode : 0); }
  /* while editing every line has a colour of its own: the official ones repeat (all the buses of a city are often one yellow). A line takes, of 30 colours, the one least like those of the lines it runs with
     or crosses (the cells of a 250 m grid they have in common), then a shade of it that no other line has; the width tells the mode */
  const PAL = []; for (const [sat, lig] of [[78, 42], [62, 58], [70, 28]]) for (let k = 0; k < 10; k++) PAL.push([(k * 36 + (lig === 58 ? 18 : 0) + (lig === 28 ? 9 : 0)) % 360, lig, sat]);
  const hex = ([h, l, sa]) => { const a = sa / 100 * Math.min(l / 100, 1 - l / 100), q = (n) => { const k = (n + h / 30) % 12; return Math.round(255 * (l / 100 - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)))).toString(16).padStart(2, '0'); }; return '#' + q(0) + q(8) + q(4); };
  function ownColours() {
    if (E.ownCol && E.ownOf === E.lines) return E.ownCol; const all = E.routes.every((r, i) => E.routeShown(i)), had = !all && E.ownState;   // a national map: the lines on show, those coloured before keep theirs
    const n = PAL.length, R = E.routes, ids = had ? had.ids : new Map(), todo = R.map((r, i) => E.routeShown(i) && !(had && had.out[i])), cells = R.map((r, i) => (todo[i] ? new Set() : null)), kx = 445 * Math.cos((R.length && R[0].st.length ? E.lonlatOf(R[0].st[0])[1] : 0) * Math.PI / 180), at = (x, y) => { const k = Math.floor(x * kx) * 1e6 + Math.floor(y * 445); let i = ids.get(k); if (i === undefined) ids.set(k, i = ids.size); return i; };
    R.forEach((r, i) => { if (todo[i]) for (const s of r.st) { const p = E.lonlatOf(s); cells[i].add(at(p[0], p[1])); } });
    for (const f of (E.lines && E.lines.features) || []) { const c = f.geometry.coordinates, own = cells[f.properties.r]; if (own) for (let i = 1; i < c.length; i++) { const x = c[i - 1][0], y = c[i - 1][1], dx = c[i][0] - x, dy = c[i][1] - y, m = Math.ceil(Math.max(Math.abs(dx * kx), Math.abs(dy * 445)) * 1.5) || 1; for (let j = 0; j <= m; j++) own.add(at(x + dx * j / m, y + dy * j / m)); } }
    const cnt = new Uint16Array(ids.size * n), use = had ? had.use : new Uint32Array(n), out = had ? had.out : new Array(R.length), taken = had ? had.taken : new Set(), like = PAL.map((a) => PAL.map((b) => { const d = Math.abs(a[0] - b[0]), dh = Math.min(d, 360 - d); return dh < 20 ? (Math.abs(a[1] - b[1]) < 5 ? 1 : 0.6) : dh < 40 ? 0.3 : 0; }));
    if (had) cnt.set(had.cnt);
    const order = R.map((r, i) => i).filter((i) => todo[i]).sort((a, b) => R[b].mode - R[a].mode || R[b].st.length - R[a].st.length), near = new Float64Array(n);
    for (const i of order) {
      near.fill(0); for (const x of cells[i]) for (let c = 0; c < n; c++) near[c] += cnt[x * n + c];
      let best = 0, bv = Infinity; for (let c = 0; c < n; c++) { let v = use[c] * 1e-3; for (let d = 0; d < n; d++) if (near[d] && like[c][d]) v += near[d] * like[c][d]; if (v < bv) { bv = v; best = c; } }
      const p = PAL[best]; let k = use[best]++, h; do { h = hex([(p[0] + (k * 0.618 % 1 - (k ? 0.5 : 0)) * 14 + 360) % 360, p[1] + (k * 0.755 % 1 - (k ? 0.5 : 0)) * 9, p[2] + (k * 0.57 % 1 - (k ? 0.5 : 0)) * 14]); k += 7; } while (taken.has(h)); taken.add(h); out[i] = h;
      for (const x of cells[i]) cnt[x * n + best]++;
    }
    E.ownState = all ? null : { ids, cnt, use, out, taken }; E.ownOf = E.lines; return (E.ownCol = out);
  }
  function lineColour(r) { if (r < E.routes.length) return ownColours()[r] || '#5a6675'; const ri = E.routeInfo(r); return (ri && ri.color) || '#e6194b'; }
  const routeName = (r) => { const ri = E.routeInfo(r); return (ri && (ri.name || ri.long)) || '?'; };
  const badge = (r) => '<span class="fe-b" data-open="' + r + '" style="background:' + lineColour(r) + '">' + esc(routeName(r)) + '</span>';
  const isDel = (r) => { const e = E.route[r]; return !!(e && e.del) || (r >= E.routes.length && E.newRoutes[r - E.routes.length].gone); };
  function modeSelect(val, attrs) { return '<select ' + attrs + '>' + MODES.map((m, i) => '<option value="' + i + '"' + (i === val ? ' selected' : '') + '>' + m + '</option>').join('') + '</select>'; }

  /* ---------------------------------------------------------------- map layers */
  /* the shape of route r without the ends beyond its first and last remaining stop: skipping (or deleting) a terminal stop shortens the line */
  function trimmed(r, coords) {
    if (!coords || coords.length < 2 || r >= E.routes.length + E.newRoutes.length) return coords;
    const all = r < E.routes.length ? E.stationsOf(r) : E.newRoutes[r - E.routes.length].st;
    const keep = all.filter((s) => !E.stDel.has(s) && !(r < E.routes.length && E.skips(s, r)));
    if (!keep.length || keep.length === all.length) return coords;
    let lo = Infinity, hi = -1;
    for (const s of keep) {
      const p = E.lonlatOf(s); let bi = 0, bd = Infinity;
      for (let i = 0; i < coords.length; i++) { const d = (coords[i][0] - p[0]) ** 2 + (coords[i][1] - p[1]) ** 2; if (d < bd) { bd = d; bi = i; } }
      lo = Math.min(lo, bi); hi = Math.max(hi, bi);
    }
    return hi > lo ? coords.slice(lo, hi + 1) : coords;
  }
  window.__scoreTrim = (r, coords) => trimmed(r, coords);
  function lineFeatures() {
    const out = [], push = (r, coords, extra) => out.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: coords },
      properties: Object.assign({ r, w: WIDTH[curMode(r)], c: lineColour(r), ed: E.isEdited(r) ? 1 : 0, del: isDel(r) ? 1 : 0, add: 0 }, extra || {}) });
    for (const f of E.lines.features) push(f.properties.r, trimmed(f.properties.r, f.geometry.coordinates));
    E.newRoutes.forEach((nr, k) => { if (!nr.gone && nr.coords.length > 1) push(E.routes.length + k, trimmed(E.routes.length + k, nr.coords)); });
    for (const r in E.route) {   // stops added to a route: a link from its nearest stop
      const e = E.route[r];
      if (!e.add.length || +r >= E.routes.length) continue;
      const have = E.routes[r].st.slice();   // each added stop links to the nearest stop the route has by then: a chain of added stops prolongs the route
      for (const s of e.add) {
        const p = E.lonlatOf(s); let best = null, bd = Infinity;
        for (const t of have) { const q = E.lonlatOf(t), d = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2; if (d < bd) { bd = d; best = q; } }
        if (best) push(+r, [best, p], { add: 1 });
        have.push(s);
      }
    }
    return { type: 'FeatureCollection', features: out };
  }
  function stationFeatures() {
    const out = [], onSel = new Set(), offSel = new Set();
    if (sel && sel.type === 'route') {
      for (const s of E.stationsOf(sel.r)) (E.skips(s, sel.r) ? offSel : onSel).add(s);
    }
    for (let s = 0; s < D.S; s++) {
      const del = E.stDel.has(s);
      if ((!del && !D.np[s]) || !E.shown(s)) continue;
      if (del && s >= E.S0 && !E.routesAt(s).length) continue;
      let m = 0;
      for (let j = 0; j < D.np[s]; j++) m = Math.max(m, D.md[s * D.P + j]);
      out.push({ type: 'Feature', geometry: { type: 'Point', coordinates: E.lonlatOf(s) },
                 properties: { s, c: '#27323e', w: m, del: del ? 1 : 0, k: offSel.has(s) ? 2 : (onSel.has(s) ? 1 : 0), sel: sel && sel.type === 'station' && sel.s === s ? 1 : 0 } });
    }
    return { type: 'FeatureCollection', features: out };
  }
  function draftFeatures() {
    const f = [];
    if (draft && draft.pts.length) {
      if (draft.pts.length > 1) f.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: draft.pts.map((p) => p.ll) }, properties: {} });
      draft.pts.forEach((p) => f.push({ type: 'Feature', geometry: { type: 'Point', coordinates: p.ll }, properties: { stop: p.stop ? 1 : 0 } }));
    }
    return { type: 'FeatureCollection', features: f };
  }
  /* the lines drawn by the user count as feed routes: they stay on the normal map (not only while editing) with their stops, for as long as the edits exist */
  function ensureNewLines() {
    if (!map || !E || map.getSource('fe-lines')) return;
    map.addSource('fe-lines', { type: 'geojson', data: lineFeatures() });
    map.addSource('fe-st', { type: 'geojson', data: stationFeatures() });
    map.addSource('fe-draft', { type: 'geojson', data: draftFeatures() });
    const isNew = ['>=', ['get', 'r'], E.routes.length];
    map.addLayer({ id: 'fe-new-case', type: 'line', source: 'fe-lines', filter: ['all', isNew, ['==', ['get', 'del'], 0], ['==', ['get', 'add'], 0]], layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#fff', 'line-width': ['+', ['get', 'w'], 2], 'line-opacity': 0.85 } });
    map.addLayer({ id: 'fe-new', type: 'line', source: 'fe-lines', filter: ['all', isNew, ['==', ['get', 'del'], 0], ['==', ['get', 'add'], 0]], layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': ['get', 'c'], 'line-width': ['get', 'w'] } });
    map.addLayer({ id: 'fe-new-st', type: 'circle', source: 'fe-st', filter: ['all', ['>=', ['get', 's'], E.S0], ['==', ['get', 'del'], 0]],
                   paint: { 'circle-color': '#fff', 'circle-stroke-color': '#27323e', 'circle-stroke-width': 1.6, 'circle-radius': ['interpolate', ['linear'], ['zoom'], 9, 2, 13, 4, 16, 7] } });
  }
  function showNewLines() {   // outside the editor: the new lines (and none of the rest of the editor's layers)
    if (!map || !map.getLayer('fe-new')) return;
    const any = !!E && E.newRoutes.some((n) => !n.gone), v = any && !on ? 'visible' : 'none';
    for (const id of ['fe-new-case', 'fe-new', 'fe-new-st']) map.setLayoutProperty(id, 'visibility', v);
  }
  window.__scoreEditRefresh = () => {   // called when the edits change from elsewhere (a scenario shown, the editor left)
    api = api || window.__scoreApi; map = map || window.__mainMap || window.__map;
    D = D || (api && api.area && api.area()); E = E || (D && D.edit);
    if (!map || !E) return;
    ensureNewLines(); refreshLayers(); showNewLines();
  };
  function addLayers() {
    ensureNewLines();
    if (!map.getLayer('fe-sel')) {
      const live = ['all', ['==', ['get', 'del'], 0], ['==', ['get', 'add'], 0]];
      map.addLayer({ id: 'fe-sel', type: 'line', source: 'fe-lines', filter: ['==', ['get', 'r'], -1], layout: { 'line-cap': 'round', 'line-join': 'round' },
                     paint: { 'line-color': '#ffcc00', 'line-width': ['+', ['get', 'w'], 9], 'line-opacity': 0.75 } });
      map.addLayer({ id: 'fe-hov', type: 'line', source: 'fe-lines', filter: ['==', ['get', 'r'], -1], layout: { 'line-cap': 'round', 'line-join': 'round' },
                     paint: { 'line-color': '#2b6cb0', 'line-width': ['+', ['get', 'w'], 6], 'line-opacity': 0.35 } });
      map.addLayer({ id: 'fe-lines-del', type: 'line', source: 'fe-lines', filter: ['==', ['get', 'del'], 1], paint: { 'line-color': '#888', 'line-width': 1.5, 'line-dasharray': [2, 2], 'line-opacity': 0.7 } });
      map.addLayer({ id: 'fe-lines-case', type: 'line', source: 'fe-lines', filter: live, paint: { 'line-color': '#fff', 'line-width': ['+', ['get', 'w'], 2], 'line-opacity': 0.8 } });
      map.addLayer({ id: 'fe-lines', type: 'line', source: 'fe-lines', filter: live, layout: { 'line-sort-key': ['get', 'w'] },
                     paint: { 'line-color': ['get', 'c'], 'line-width': ['get', 'w'], 'line-opacity': ['case', ['==', ['get', 'ed'], 1], 1, 0.75] } });
      map.addLayer({ id: 'fe-lines-add', type: 'line', source: 'fe-lines', filter: ['all', ['==', ['get', 'add'], 1], ['==', ['get', 'del'], 0]],
                     paint: { 'line-color': ['get', 'c'], 'line-width': ['get', 'w'], 'line-dasharray': [1.5, 1] } });
      map.addLayer({ id: 'fe-lines-hit', type: 'line', source: 'fe-lines', paint: { 'line-color': '#000', 'line-width': 12, 'line-opacity': 0.001 } });
      const rad = ['interpolate', ['linear'], ['zoom'], 9, 2, 13, 4, 16, 7];
      map.addLayer({ id: 'fe-st-del', type: 'circle', source: 'fe-st', filter: ['==', ['get', 'del'], 1],
                     paint: { 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': '#888', 'circle-stroke-width': 1.5, 'circle-radius': rad } });
      map.addLayer({ id: 'fe-st', type: 'circle', source: 'fe-st', filter: ['==', ['get', 'del'], 0],
                     paint: { 'circle-color': ['case', ['==', ['get', 'k'], 1], '#27323e', '#fff'], 'circle-stroke-color': ['case', ['==', ['get', 'k'], 2], '#c00', ['==', ['get', 'k'], 1], '#fff', '#27323e'],
                              'circle-stroke-width': ['case', ['>', ['get', 'k'], 0], 2, ['==', ['get', 'w'], 2], 2.2, 1.3],
                              'circle-radius': ['interpolate', ['linear'], ['zoom'], 9, ['case', ['>', ['get', 'k'], 0], 4, 2], 13, ['case', ['>', ['get', 'k'], 0], 6, 4], 16, ['case', ['>', ['get', 'k'], 0], 9, 7]] } });
      map.addLayer({ id: 'fe-st-ring', type: 'circle', source: 'fe-st', filter: ['==', ['get', 'sel'], 1],
                     paint: { 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': '#ffcc00', 'circle-stroke-width': 3, 'circle-radius': ['interpolate', ['linear'], ['zoom'], 9, 7, 13, 9, 16, 12] } });
      map.addLayer({ id: 'fe-draft-l', type: 'line', source: 'fe-draft', filter: ['==', ['geometry-type'], 'LineString'], paint: { 'line-color': '#e6194b', 'line-width': 3, 'line-dasharray': [2, 1] } });
      map.addLayer({ id: 'fe-draft-p', type: 'circle', source: 'fe-draft', filter: ['==', ['geometry-type'], 'Point'],
                     paint: { 'circle-color': ['case', ['==', ['get', 'stop'], 1], '#e6194b', '#fff'], 'circle-radius': ['case', ['==', ['get', 'stop'], 1], 5, 3],
                              'circle-stroke-color': '#e6194b', 'circle-stroke-width': 1.5 } });
    }
    for (const id of LAYERS) map.setLayoutProperty(id, 'visibility', 'visible');
    showNewLines();
  }
  window.addEventListener('scoringchange', () => { try { renderPanel(); } catch (err) { /* the panel is not open */ } });   // the stop and line numbers of the panel follow the scoring
  function refreshLayers() {
    if (!map || !map.getSource('fe-lines')) return;
    map.getSource('fe-lines').setData(lineFeatures()); map.getSource('fe-st').setData(stationFeatures()); map.getSource('fe-draft').setData(draftFeatures());
    if (map.getLayer('fe-sel')) map.setFilter('fe-sel', ['==', ['get', 'r'], sel && sel.type === 'route' ? sel.r : -1]);
    showNewLines();
  }
  /* the map's own stops and routes are hidden while editing (the map's zoom logic shows them again: re-hidden after every move) */
  function hideBase() {
    if (!on) return;
    for (const l of (map.getStyle().layers || [])) {
      if (!/^__(routes|stops)_/.test(l.id) || map.getLayoutProperty(l.id, 'visibility') === 'none') continue;
      map.setLayoutProperty(l.id, 'visibility', 'none');
      if (hidden.indexOf(l.id) < 0) hidden.push(l.id);
    }
  }
  function showBase() {
    hidden.forEach((id) => { if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', 'visible'); });
    hidden = [];
    map.fire('zoomend');   // the map's own visibility rules (by zoom, by the layer checkboxes) apply again
  }

  /* ---------------------------------------------------------------- edits, history, saving */
  const storeKey = () => 'scoreEdits:' + location.pathname + ':' + D.path;
  function remember() { history.push(JSON.stringify(E.serialize())); if (history.length > 60) history.shift(); }
  async function changed() {
    status('…');
    api.recomputeEdit(await E.apply());
    try { if (E.hasEdits()) localStorage.setItem(storeKey(), JSON.stringify(E.serialize())); else localStorage.removeItem(storeKey()); } catch (e) { /* storage off */ }
    refreshLayers(); renderPanel();
    if (popupFor) await popupFor.render();
    status('');
  }
  async function edit(fn) { remember(); await fn(); await changed(); }   // every change: an undo point, apply, save
  async function undo() {
    if (!history.length) return;
    if (popup) popup.remove();
    sel = null;
    E.restore(JSON.parse(history.pop()));
    await changed();
  }
  function setMode(r, m) { const e = E.edit(r), ri = E.routeInfo(r); e.mode = (ri && m === ri.mode && r < E.routes.length) ? null : m; }
  function routeMedian(r) {
    const hs = [], vs = [];
    for (const s of E.stationsOf(r)) { if (E.skips(s, r) || E.stDel.has(s)) continue; const c = E.stats(s, [r], true); if (c) { if (isFinite(c.h)) hs.push(c.h); if (isFinite(c.v)) vs.push(c.v); } }
    const med = (a) => { if (!a.length) return NaN; a.sort((x, y) => x - y); return a[Math.floor(a.length / 2)]; };
    return { h: med(hs), v: med(vs) };
  }
  function scale(rs, key, s, val) {   // a value typed at a station (or a route's median) -> a factor on each of the routes
    const cur = s == null ? routeMedian(rs[0]) : E.stats(s, rs, true);
    const base = cur && cur[key];
    if (!(val > 0) || !(base > 0)) return;
    const f = val / base;
    rs.forEach((r) => { E.edit(r)[key] *= f; });
  }

  /* ---------------------------------------------------------------- popups */
  function bind(el, handler) {
    UI.bindSteps(el);
    el.querySelectorAll('[data-k]').forEach((x) => {
      const ev = x.tagName === 'BUTTON' ? 'click' : 'change';
      x.addEventListener(ev, (e) => { e.stopPropagation(); handler(x.dataset.k, x); });
      if (x.tagName === 'INPUT' && x.type === 'number') x.addEventListener('keydown', (e) => { if (e.key === 'Enter') x.blur(); });
    });
    el.querySelectorAll('[data-open]').forEach((x) => x.addEventListener('click', (e) => { e.stopPropagation(); routePopup(+x.dataset.open, popup.getLngLat()); }));
  }
  async function stationPopup(s, lngLat) {
    sel = { type: 'station', s }; refreshLayers();
    await E.loadStations([s]);
    let filt = -1;
    const view = {
      render: async () => {
        const hw = new Map(E.routesAt(s).map((r) => { const c = E.stats(s, [r], true, api.params()) || E.stats(s, [r], false, api.params()); return [r, c && isFinite(c.h) ? c.h : 1e9]; }));
        const used = E.used(s, api.params()), out = (r) => !!used && !used.has(r);
        const all = [...hw.keys()].sort((a, b) => out(a) - out(b) || curMode(b) - curMode(a) || hw.get(a) - hw.get(b)), modes = [...new Set(all.map(curMode))];   // the ones that give the stop its score, then rail, tram, bus, the most frequent first (mapcards.js byService)
        const shown = all.filter((r) => filt < 0 || curMode(r) === filt);
        const live = shown.filter((r) => !isDel(r) && !E.skips(s, r));
        const dead = E.stDel.has(s);
        let h = '<div class="fe-pop"><div class="fe-head">' + esc(E.nameOf(s) || 'Stop') + '</div>';
        if (modes.length > 1) h += '<select data-k="filt" style="width:100%"><option value="-1">All modes</option>' + modes.map((i) => '<option value="' + i + '"' + (i === filt ? ' selected' : '') + '>' + MODES[i] + '</option>').join('') + '</select>';
        if (!dead && shown.length) {
          h += '<table><tr><th></th><th></th><th>min</th><th>km/h</th><th></th></tr>';
          if (live.length > 1) {
            const a = E.stats(s, live, true, api.params());
            if (a) h += '<tr class="fe-all"><td>' + (filt < 0 ? 'All' : MODES[filt]) + '</td><td>' + modeSelect(a.mode, 'data-k="mode" data-r="all"') + '</td>' +
              '<td><input type="number" min="0.5" step="0.5" data-k="h" data-r="all" value="' + fmt(a.h) + '"></td><td><input type="number" min="1" step="1" data-k="v" data-r="all" value="' + fmt(a.v) + '"></td>' +
              '<td></td></tr>';
          }
          for (const r of shown) {
            const off = isDel(r) || E.skips(s, r), c = E.stats(s, [r], !off, api.params());
            h += '<tr' + (off ? ' class="fe-off"' : (E.isEdited(r) ? ' class="fe-ed"' : '')) + '><td' + (out(r) ? ' style="opacity:.45"' : '') + '>' + badge(r) + '</td>';
            if (off || !c) h += '<td>' + MODES[curMode(r)] + '</td><td>' + fmt(c && c.h) + '</td><td>' + fmt(c && c.v) + '</td>';
            else h += '<td>' + modeSelect(c.mode, 'data-k="mode" data-r="' + r + '"') + '</td><td><input type="number" min="0.5" step="0.5" data-k="h" data-r="' + r + '" value="' + fmt(c.h) + '"></td>' +
              '<td><input type="number" min="1" step="1" data-k="v" data-r="' + r + '" value="' + fmt(c.v) + '"></td>';
            h += '<td>' + (isDel(r) ? '<button class="fe-i" data-k="undel" data-r="' + r + '" title="Restore">' + UI.ICON.again + '</button>'
              : E.skips(s, r) ? '<button class="fe-i" data-k="unskip" data-r="' + r + '" title="Restore">' + UI.ICON.again + '</button>'
              : '<button class="fe-i" data-k="skip" data-r="' + r + '" title="Take the stop off the line">' + UI.ICON.close + '</button>') + '</td></tr>';
          }
          h += '</table>';
        }
        h += '<div class="fe-row">' + (dead ? '<button data-k="undelst">' + UI.ICON.again + '<span>Restore stop</span></button>' : '<button data-k="delst">' + UI.ICON.bin + '<span>Delete stop</span></button>') + '</div></div>';
        popup.setHTML(h);
        const el = popup.getElement(); if (!el) return;
        bind(el, (k, x) => {
          if (k === 'filt') { filt = +x.value; return view.render(); }
          const rr = x.dataset.r, targets = rr === 'all' ? live : (rr != null ? [+rr] : []);
          edit(() => {
            if (k === 'delst') E.stDel.add(s);
            else if (k === 'undelst') E.stDel.delete(s);
            else if (k === 'skip') skipStop(s, +rr);
            else if (k === 'unskip') { const e = E.edit(+rr); e.skip = e.skip.filter((x2) => x2 !== s); }
            else if (k === 'undel') undelete(+rr);
            else if (k === 'mode') targets.forEach((r) => setMode(r, +x.value));
            else if (k === 'h' || k === 'v') scale(targets, k, s, +x.value);
          });
        });
      },
    };
    openPopup(lngLat, view);
  }
  function skipStop(s, r) {   // r no longer stops at s (a stop added to it is simply taken off again)
    const e = E.edit(r), i = e.add.indexOf(s);
    if (i >= 0) e.add.splice(i, 1);
    else if (r >= E.routes.length) { const nr = E.newRoutes[r - E.routes.length], j = nr.st.indexOf(s); if (j >= 0) nr.st.splice(j, 1); }
    else if (e.skip.indexOf(s) < 0) e.skip.push(s);
  }
  function insertPoint(coords, p) {   // a new line's new stop goes where it lengthens the line least (an end, or between two points)
    const d = (a, c) => Math.hypot((a[0] - c[0]) * Math.cos(a[1] * Math.PI / 180), a[1] - c[1]);
    let at = coords.length, best = coords.length ? d(coords[coords.length - 1], p) : 0;
    if (coords.length && d(coords[0], p) < best) { best = d(coords[0], p); at = 0; }
    for (let i = 0; i + 1 < coords.length; i++) { const x = d(coords[i], p) + d(p, coords[i + 1]) - d(coords[i], coords[i + 1]); if (x < best) { best = x; at = i + 1; } }
    coords.splice(at, 0, p);
  }
  function undelete(r) { if (r >= E.routes.length) E.newRoutes[r - E.routes.length].gone = false; E.edit(r).del = false; }
  async function routePopup(r, lngLat) {
    sel = { type: 'route', r }; refreshLayers();
    await E.loadStations(E.stationsOf(r));
    const view = {
      render: async () => {
        const ri = E.routeInfo(r), isNew = r >= E.routes.length, dead = isDel(r), m = routeMedian(r);
        let h = '<div class="fe-pop"><div class="fe-head">' + badge(r) + ' <span style="font-weight:600">' + esc(ri.long || '') + '</span></div>';
        if (isNew && !dead) h += '<div class="fe-row"><input type="text" class="fe-name" style="flex:1" data-k="name" aria-label="Name" value="' + esc(ri.name) + '"><input type="color" data-k="color" aria-label="Color" value="' + (ri.color || '#e6194b') + '"></div>';
        if (!dead) h += UI.seg(MODES.map((t, i) => [i, t]), curMode(r), 'data-k="mode" value') + '<div class="fe-f"><span>Headway (min)</span>' + UI.step('data-k="h"', fmt(m.h), 1, 0.5) + '</div><div class="fe-f"><span>Speed (km/h)</span>' + UI.step('data-k="v"', fmt(m.v), 1, 1) + '</div>';
        h += '<div class="fe-row">' + (dead ? '<button data-k="undel">' + UI.ICON.again + '<span>Restore</span></button>' : '<button data-k="stops">' + UI.ICON.stops + '<span>Edit stops</span></button><button data-k="del">' + UI.ICON.bin + '<span>Delete line</span></button>') + '</div>' +
          (!dead && !isNew && E.isEdited(r) ? '<div class="fe-row"><button data-k="orig">' + UI.ICON.again + '<span>Back to the original</span></button></div>' : '') + '</div>';
        popup.setHTML(h);
        const el = popup.getElement(); if (!el) return;
        bind(el, (k, x) => {
          if (k === 'stops') { setTool('stops', r); return; }
          edit(() => {
            if (k === 'del') { if (isNew) E.newRoutes[r - E.routes.length].gone = true; else E.edit(r).del = true; }
            else if (k === 'undel') undelete(r);
            else if (k === 'orig') delete E.route[r];
            else if (k === 'mode') setMode(r, +x.value);
            else if (k === 'name') ri.name = x.value;
            else if (k === 'color') ri.color = x.value;
            else scale([r], k, null, +x.value);
          });
        });
      },
    };
    openPopup(lngLat, view);
  }
  function pickRoute(rs, lngLat) {
    const h = '<div class="fe-pop fe-pick">' + rs.map((r) => '<div data-r="' + r + '">' + badge(r) + '<span class="fe-t">' + esc(E.routeInfo(r).long || '') + '</span>' +
      (isDel(r) ? ' <span style="color:#999">✕</span>' : '') + '</div>').join('') + '</div>';
    if (popup) popup.remove();
    popupFor = null;
    popup = new UI.Card().setLngLat(inView(lngLat)).setHTML(h).addTo(map);
    popup.on('close', () => map.setFilter('fe-hov', ['==', ['get', 'r'], -1]));
    popup.getElement().querySelectorAll('[data-r]').forEach((x) => {
      x.addEventListener('mouseenter', () => map.setFilter('fe-hov', ['==', ['get', 'r'], +x.dataset.r]));
      x.addEventListener('click', (e) => { e.stopPropagation(); routePopup(+x.dataset.r, lngLat); });
    });
  }
  function inView(lngLat) {   // a popup anchored off screen opens at the centre instead
    const ll = maplibregl.LngLat.convert(lngLat);
    return map.getBounds().contains(ll) ? ll : map.getCenter();
  }
  function openPopup(lngLat, view) {
    lngLat = inView(lngLat);
    popupFor = null;   // closing the previous popup must not clear the new selection
    if (popup) popup.remove();
    popup = new UI.Card().setLngLat(lngLat).setHTML('<div class="fe-pop">…</div>').addTo(map);
    popupFor = view;
    popup.on('close', () => { if (popupFor === view) { popupFor = null; if (tool === 'select') { sel = null; refreshLayers(); } } });
    view.render();
  }

  /* ---------------------------------------------------------------- map events */
  function hits(point) {
    const w = document.documentElement.classList.contains('ptlos-mobile') ? 14 : 6, bb = [[point.x - w, point.y - w], [point.x + w, point.y + w]];
    const st = map.queryRenderedFeatures(bb, { layers: ['fe-st', 'fe-st-del'] });
    const rs = [...new Set(map.queryRenderedFeatures(bb, { layers: ['fe-lines-hit'] }).map((f) => f.properties.r))];
    return { st: st.length ? st[0] : null, rs };
  }
  /* the hover work runs at most once per animation frame, only when the pointer has moved a few pixels, and touches the map only when what is under it changed
     (a filter set on every move makes the map render a frame for each mouse event) */
  let moveRaf = 0, moveEv = null, lastPt = null, hovR = -2, hovCur = null, hovTip = null;
  function onMove(e) {
    if (!on || !tip) return;
    moveEv = e;
    if (!moveRaf) moveRaf = requestAnimationFrame(() => { moveRaf = 0; const ev = moveEv; moveEv = null; if (ev) moveNow(ev); });
  }
  function moveNow(e) {
    if (!on || !tip) return;
    if (lastPt && Math.abs(e.point.x - lastPt.x) < 3 && Math.abs(e.point.y - lastPt.y) < 3) return;
    lastPt = e.point;
    const cursor = (c) => { if (c !== hovCur) { map.getCanvas().style.cursor = c; hovCur = c; } };
    if (tool === 'draw') { cursor('crosshair'); if (hovTip !== null) { tip.style.display = 'none'; hovTip = null; } return; }
    const h = hits(e.point);
    let text = '';
    if (h.st) text = esc(E.nameOf(h.st.properties.s) || 'Stop');
    else if (h.rs.length) text = h.rs.slice(0, 4).map(badge).join('') + (h.rs.length > 4 ? ' +' + (h.rs.length - 4) : '');
    const want = !h.st && h.rs.length === 1 ? h.rs[0] : -1;
    if (want !== hovR) { map.setFilter('fe-hov', ['==', ['get', 'r'], want]); hovR = want; }
    cursor(tool === 'stops' ? 'copy' : (text ? 'pointer' : ''));
    if (!text) { if (hovTip !== null) { tip.style.display = 'none'; hovTip = null; } return; }
    if (text !== hovTip) { tip.innerHTML = text; tip.style.display = 'block'; hovTip = text; }
    const r = map.getContainer().getBoundingClientRect(), hr = tip.parentNode.getBoundingClientRect();
    const z = tip.currentCSSZoom || 1; tip.style.left = (r.left - hr.left + e.point.x + 14) / z + 'px'; tip.style.top = (r.top - hr.top + e.point.y + 10) / z + 'px';
  }
  /* a point of the line being drawn: dragged with the mouse or a finger to another place; a tap on it turns a stop into a bend and back */
  function draftAt(point) {
    if (!draft) return -1; const w = document.documentElement.classList.contains('ptlos-mobile') ? 18 : 9; let best = -1, bd = w;
    draft.pts.forEach((p, i) => { const q = map.project(p.ll), d = Math.hypot(q.x - point.x, q.y - point.y); if (d < bd) { bd = d; best = i; } }); return best;
  }
  function dragStart(e) {
    if (!on || tool !== 'draw' || (e.points && e.points.length > 1)) return; const i = draftAt(e.point); if (i < 0) return;
    e.preventDefault(); drag = { i, moved: false, x: e.point.x, y: e.point.y };
    const move = (ev) => { if (!drag || Math.hypot(ev.point.x - drag.x, ev.point.y - drag.y) < 4 && !drag.moved) return; drag.moved = true; draft.pts[drag.i].ll = [ev.lngLat.lng, ev.lngLat.lat]; map.getSource('fe-draft').setData(draftFeatures()); };
    const up = () => { map.off('mousemove', move); map.off('touchmove', move); if (drag && drag.moved) { noClick = Date.now(); renderPanel(); } drag = null; };
    map.on('mousemove', move); map.on('touchmove', move); map.once('mouseup', up); map.once('touchend', up);
  }
  function onClick(e) {
    if (!on) return;
    if (tool === 'draw') {
      if (Date.now() - noClick < 350) return;   // the end of a drag
      const at = draftAt(e.point);
      if (at >= 0) draft.pts[at].stop = !draft.pts[at].stop;
      else { const st = drawStop && hits(e.point).st; draft.pts.push({ ll: st ? st.geometry.coordinates.slice() : [e.lngLat.lng, e.lngLat.lat], stop: drawStop }); }
      refreshLayers(); renderPanel(); return;
    }
    const h = hits(e.point);
    if (tool === 'stops') {   // the chosen route: one of its stops is taken off / put back; any other station or place becomes a stop of it
      const r = toolRoute;
      return edit(() => {
        const s = h.st ? h.st.properties.s : E.addStation(e.lngLat.lng, e.lngLat.lat, routeName(r));
        const e2 = E.edit(r), isNew = r >= E.routes.length, nr = isNew ? E.newRoutes[r - E.routes.length] : null;
        const own = isNew ? nr.st.indexOf(s) >= 0 : E.routes[r].st.indexOf(s) >= 0;
        if (isNew) { if (own) nr.st.splice(nr.st.indexOf(s), 1); else { nr.st.push(s); insertPoint(nr.coords, E.lonlatOf(s)); } }
        else if (own) { const i = e2.skip.indexOf(s); if (i >= 0) e2.skip.splice(i, 1); else e2.skip.push(s); }
        else { const i = e2.add.indexOf(s); if (i >= 0) e2.add.splice(i, 1); else e2.add.push(s); }
      });
    }
    if (pendingStops && h.rs.length === 1) { pendingStops = false; return setTool('stops', h.rs[0]); }   // the line chosen for "Stops of a line"
    if (h.st) return stationPopup(h.st.properties.s, h.st.geometry.coordinates);
    if (h.rs.length === 1) return routePopup(h.rs[0], e.lngLat);
    if (h.rs.length > 1) return pickRoute(h.rs, e.lngLat);
    if (popup) popup.remove();
    sel = null; refreshLayers();
  }
  function onKey(e) {
    const t = e.target, typing = /^(INPUT|SELECT|TEXTAREA)$/.test((t && t.tagName) || '');
    if (!on) return;
    // Ctrl+Z undoes the last edit, also while the name field of a new line (focused when the line is finished) holds the name it was given: only a changed text keeps its own undo
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && (!typing || (t.classList.contains('fe-name') && t.value === t.defaultValue))) { e.preventDefault(); undo(); return; }
    if (typing) return;
    if (tool === 'draw') {
      if (e.key === 'Enter') finishDraft();
      else if (e.key === 'Backspace') { e.preventDefault(); draft.pts.pop(); refreshLayers(); renderPanel(); }
      else if (e.key === 'Escape') setTool('select');
      return;
    }
    if (e.key === 'Escape') { if (tool === 'stops') setTool('select', -1, true); else if (popup) popup.remove(); }
  }
  async function finishDraft() {
    const stops = draft.pts.filter((p) => p.stop);
    if (stops.length < 2) return;
    remember();
    const st = stops.map((p) => E.addStation(p.ll[0], p.ll[1], draft.name));
    const r = E.addRoute({ name: draft.name, long: '', mode: draft.mode, h: draft.h, v: draft.v, color: draft.color, text: '#fff', st: [...new Set(st)],
                           coords: draft.pts.map((p) => p.ll) });
    const at = draft.pts[Math.floor(draft.pts.length / 2)].ll;
    draft = null; tool = 'select';
    map.doubleClickZoom.enable(); map.boxZoom.enable();
    await changed();
    routePopup(r, at);
  }
  function setTool(t, r, reopen) {
    const prev = toolRoute;
    if (t !== 'select') pendingStops = false;
    tool = t; toolRoute = r == null ? -1 : r;
    if (t === 'draw') {   // shift-click is a bend of the line, not the map's box zoom; double clicks do not zoom
      if (!draft) draft = { pts: [], name: (window.I18N ? I18N.t('New line') : 'New line'), mode: 0, h: 10, v: 20, color: '#e6194b' }; drawStop = true;
      if (popup) popup.remove(); map.doubleClickZoom.disable(); map.boxZoom.disable();
    } else { draft = null; map.doubleClickZoom.enable(); map.boxZoom.enable(); }
    if (t === 'stops') { if (popup) popup.remove(); sel = { type: 'route', r }; }
    if (t === 'select' && !reopen) sel = null;
    refreshLayers(); renderPanel();
    if (reopen && prev >= 0) { const st = E.stationsOf(prev); routePopup(prev, st.length ? E.lonlatOf(st[Math.floor(st.length / 2)]) : map.getCenter()); }
  }

  /* ---------------------------------------------------------------- panel */
  function status(t) { const el = $('feStatus'); if (el) el.textContent = t; }
  function editSummary(r) {
    const e = E.route[r], p = [];
    if (e.del) return 'deleted';
    if (e.mode !== null) p.push(MODES[e.mode]);
    if (e.h !== 1) p.push('min ×' + fmt(e.h, 2));
    if (e.v !== 1) p.push('km/h ×' + fmt(e.v, 2));
    if (e.add.length) p.push('+' + e.add.length);
    if (e.skip.length) p.push('−' + e.skip.length);
    return p.join(', ');
  }
  function zoomTo(list) {
    const pts = list.map(E.lonlatOf); if (!pts.length) return;
    const b = new maplibregl.LngLatBounds(pts[0], pts[0]); pts.forEach((p) => b.extend(p));
    map.fitBounds(b, { padding: 80, maxZoom: 15, duration: 600 });
  }
  let rendering = false, again = false;
  function renderPanel() {   // a re-render asked while the panel is being replaced (the focused field's blur handler) runs right after
    if (rendering) { again = true; return; }
    rendering = true;
    try { renderPanel0(); } finally { rendering = false; }
    if (again) { again = false; renderPanel(); }
  }
  function renderPanel0() {
    if (!panel || !$('feBody')) return;
    const names = E.routes.map((r, i) => ({ id: i, name: r.name || r.long || String(i), long: r.long || '' })).concat(E.newRoutes.map((nr, k) => (nr.gone ? null : { id: E.routes.length + k, name: nr.name || 'New line', long: '' })).filter(Boolean));
    let h = '';
    if (tool === 'draw') {
      const n = draft.pts.filter((p) => p.stop).length;
      h += UI.seg([['1', 'Stop'], ['0', 'Bend']], drawStop ? '1' : '0', 'data-kind') + '<div class="fe-row"><button data-a="back"' + (draft.pts.length ? '' : ' disabled') + ' title="Undo">' + UI.ICON.undo + '</button><button data-a="cancel">Cancel</button><button data-a="finish" class="fe-main" style="flex:2"' + (n > 1 ? '' : ' disabled') + '>Finish (' + n + ')</button></div>' +
        UI.seg(MODES.map((t, i) => [i, t]), draft.mode, 'data-mode') + '<div class="fe-f"><span>Headway (min)</span>' + UI.step('data-f="h"', draft.h, 1, 0.5) + '</div><div class="fe-f"><span>Speed (km/h)</span>' + UI.step('data-f="v"', draft.v, 1, 1) + '</div>' +
        '<div class="fe-row"><input type="text" data-f="name" style="flex:1" aria-label="Name" value="' + esc(draft.name) + '"><input type="color" data-f="color" aria-label="Color" value="' + draft.color + '"></div>';
    } else if (tool === 'stops') h += '<div class="fe-row"><span style="flex:1">' + badge(toolRoute) + '</span><button data-a="done" class="fe-main">Done</button></div>';
    else {
      h += UI.seg([['select', 'Select', UI.ICON.select], ['draw', 'New line', UI.ICON.draw], ['stopsTool', 'Stops', UI.ICON.stops]], pendingStops ? 'stopsTool' : 'select', 'data-a', 'big') +
        '<div class="fe-find"><input type="search" id="feFind" placeholder="Find a line…" autocomplete="off"><div class="fe-res"></div></div>';
    }
    const rows = [];
    for (const r in E.route) if (E.isEdited(+r) && +r < E.routes.length) rows.push('<div data-go="r' + r + '"><span>' + badge(+r) + ' ' + esc(editSummary(+r)) + '</span><button class="fe-i" data-u="' + r + '" title="Back to the original">' + UI.ICON.again + '</button></div>');
    E.newRoutes.forEach((nr, k) => { if (!nr.gone) rows.push('<div data-go="r' + (E.routes.length + k) + '"><span>' + badge(E.routes.length + k) + '</span><button class="fe-i" data-n="' + (E.routes.length + k) + '" title="Delete line">' + UI.ICON.bin + '</button></div>'); });
    E.stDel.forEach((s) => rows.push('<div data-go="s' + s + '"><span><s>' + esc(E.nameOf(s) || 'Stop') + '</s></span><button class="fe-i" data-s="' + s + '" title="Restore stop">' + UI.ICON.again + '</button></div>'));
    if (tool === 'select') {
      if (rows.length) h += UI.seg([['score', 'Score'], ['diff', 'Change']], api.colour() === 'diff' ? 'diff' : 'score', 'data-colour') + (api.colour() === 'diff' ? '<div style="margin:0 0 8px"><div style="height:8px;border-radius:2px;background:linear-gradient(to right,#b2182b,#ef8a62,#fddbc7,#f7f7f7,#d1e5f0,#67a9cf,#2166ac)"></div><div style="display:flex;justify-content:space-between;font-size:12px"><span>−30</span><span>0</span><span>+30</span></div></div>' : '') + '<div class="fe-list">' + rows.join('') + '</div>';
      if (window.__scoreCosts) h += window.__scoreCosts.html(E);
      if (rows.length) h += '<div class="fe-row"><button data-a="reset">' + UI.ICON.bin + '<span>Delete all</span></button>' + (window.__scoreScenarios ? '<button data-a="save" class="fe-main">Save scenario</button>' : '') + '</div>';
    }
    const body = $('feBody'), top = body.scrollTop; body.innerHTML = h; body.scrollTop = top;
    $('feFoot').innerHTML = '<button data-a="undo"' + (history.length ? '' : ' disabled') + '>' + UI.ICON.undo + '<span>Undo</span></button><button data-a="export"' + (rows.length ? '' : ' disabled') + '>' + UI.ICON.save + '<span>Export</span></button><button data-a="import">' + UI.ICON.load + '<span>Import</span></button>';
    $('feFoot').style.display = tool === 'select' ? '' : 'none';
    { const sc = panel.querySelector('#feScn'); if (sc) window.__scoreScenarioSettings.bind(sc, () => renderPanel()); }
    if (window.__scoreCosts) window.__scoreCosts.bind(panel, renderPanel);
    const go = (id) => { const st = E.stationsOf(id); if (!st.length) return; zoomTo(st); routePopup(id, E.lonlatOf(st[Math.floor(st.length / 2)])); };
    const fi = $('feFind');
    if (fi) fi.addEventListener('input', () => {
      const q = fi.value.trim().toLowerCase(), out = body.querySelector('.fe-res'); if (!q) { out.innerHTML = ''; return; }
      const rank = (o) => { const n = o.name.toLowerCase(); return n === q ? 0 : n.startsWith(q) ? 1 : n.includes(q) ? 2 : o.long.toLowerCase().includes(q) ? 3 : 9; };
      out.innerHTML = names.map((o) => [rank(o), o]).filter((x) => x[0] < 9).sort((a, b) => a[0] - b[0]).slice(0, 12).map(([, o]) => '<div data-l="' + o.id + '">' + badge(o.id) + '<span>' + esc(o.long) + '</span></div>').join('');
      out.querySelectorAll('[data-l]').forEach((x) => x.addEventListener('click', () => go(+x.dataset.l)));
    });
    UI.bindSteps(body);
    body.querySelectorAll('[data-kind]').forEach((b) => b.addEventListener('click', () => { drawStop = b.dataset.kind === '1'; renderPanel(); }));
    body.querySelectorAll('[data-mode]').forEach((b) => b.addEventListener('click', () => { draft.mode = +b.dataset.mode; draft.v = [20, 20, 35][draft.mode]; renderPanel(); }));
    body.querySelectorAll('[data-colour]').forEach((b) => b.addEventListener('click', () => { api.setColour(b.dataset.colour); renderPanel(); }));
    panel.querySelectorAll('#feBody button[data-a],#feFoot button[data-a]').forEach((b) => b.addEventListener('click', async () => {
      const a = b.dataset.a;
      if (a === 'select' || a === 'cancel' || a === 'done') setTool('select', -1, a === 'done');
      else if (a === 'draw') setTool('draw');
      else if (a === 'stopsTool') { if (sel && sel.type === 'route' && sel.r >= 0) setTool('stops', sel.r); else { setTool('select', -1, false); pendingStops = true; renderPanel(); } }
      else if (a === 'undo') undo();
      else if (a === 'back') { draft.pts.pop(); refreshLayers(); renderPanel(); }
      else if (a === 'finish') finishDraft();
      else if (a === 'save') { if (window.__scoreScenarios) { await window.__scoreScenarios.prepare(); await window.__scoreScenarios.create.edits(); } }
      else if (a === 'reset') { remember(); if (popup) popup.remove(); sel = null; api.recomputeEdit(await E.reset()); try { localStorage.removeItem(storeKey()); } catch (e) { /* */ } refreshLayers(); renderPanel(); }
      else if (a === 'export') {
        const blob = new Blob([JSON.stringify(E.serialize(), null, 1)], { type: 'application/json' }), u = URL.createObjectURL(blob), l = document.createElement('a');
        l.href = u; l.download = (D.meta.name || 'map') + '_edits.json'; l.click(); setTimeout(() => URL.revokeObjectURL(u), 1000);
      } else if (a === 'import') {
        const inp = document.createElement('input'); inp.type = 'file'; inp.accept = '.json,application/json';
        inp.onchange = async () => { const f = inp.files[0]; if (!f) return; try { const o = JSON.parse(await f.text()); remember(); E.restore(o); await changed(); } catch (err) { status('✕'); } };
        inp.click();
      }
    }));
    panel.querySelectorAll('[data-f]').forEach((x) => x.addEventListener('change', () => { const f = x.dataset.f; draft[f] = (f === 'name' || f === 'color') ? x.value : +x.value; }));
    panel.querySelectorAll('[data-u]').forEach((b) => b.addEventListener('click', (e) => { e.stopPropagation(); edit(() => { delete E.route[+b.dataset.u]; }); }));
    panel.querySelectorAll('[data-n]').forEach((b) => b.addEventListener('click', (e) => { e.stopPropagation(); edit(() => E.removeNewRoute(+b.dataset.n)); }));
    panel.querySelectorAll('[data-s]').forEach((b) => b.addEventListener('click', (e) => { e.stopPropagation(); edit(() => { E.stDel.delete(+b.dataset.s); }); }));
    panel.querySelectorAll('[data-go]').forEach((x) => x.addEventListener('click', () => {
      const g = x.dataset.go, id = +g.slice(1);
      if (g[0] === 'r') { const st = E.stationsOf(id); zoomTo(st); routePopup(id, E.lonlatOf(st[Math.floor(st.length / 2)])); }
      else { zoomTo([id]); stationPopup(id, E.lonlatOf(id)); }
    }));
  }

  /* ---------------------------------------------------------------- on / off */
  /* a national map: the lines and stops of the provinces in view, added as the map moves */
  let adding = null;
  function showHere() {
    if (!E || !E.partsIn || !D.editOptions || !D.editOptions.parts || (map.getZoom() < 8 && E.lines.features.length)) return Promise.resolve(); const b = map.getBounds(), c = map.getCenter();
    const near = map.getZoom() < 8 ? [c.lng - 0.1, c.lat - 0.1, c.lng + 0.1, c.lat + 0.1] : [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
    return (adding = Promise.resolve(adding).then(async () => { const got = await Promise.all(E.partsIn(near).map((p) => E.show(p).catch(() => false))); if (on && got.some(Boolean)) refreshLayers(); }));
  }
  async function enter(btn) {
    map = window.__mainMap || window.__map; api = window.__scoreApi;
    if (!map || !api || !window.ScoreEdit) return;
    btn.classList.add('active');
    window.__scoreEditOn = true; window.__routeEditorMode = 'scoreedit';   // the map's cell popups stay closed while editing
    UI.style();
    const host = map.getContainer().parentNode || document.body, r = btn.getBoundingClientRect(), hr = host.getBoundingClientRect();
    document.body.classList.add('scoreEditing');
    panel = document.createElement('div'); panel.id = 'scoreEditPanel';
    host.appendChild(panel);
    tip = document.createElement('div'); tip.id = 'scoreEditTip'; tip.style.display = 'none'; host.appendChild(tip);
    panel.innerHTML = '<div class="fe-h"><span>Custom scenario</span><i id="feStatus" style="font-weight:400"></i><button class="fe-i" id="feClose" title="Close">' + UI.ICON.close + '</button></div><div id="feDetail"></div><div id="feBody"></div><div class="fe-foot" id="feFoot"></div>'; status('…');
    $('feClose').addEventListener('click', (e) => { e.stopPropagation(); btn.click(); });
    D = await api.load(true);   // an edit needs every cell (a device that cannot hold them stays on the sample)
    if (!D) { status(''); return exit(btn); }
    E = D.edit || (D.edit = ScoreEdit.create(D, D.path, (D.meta && D.meta.build_params) || api.defaults(), D.editOptions || {}));
    await E.load(); await showHere();
    if (api.colour() === 'map') api.setColour('score');
    on = true; tool = 'select'; sel = null;
    hideBase(); addLayers();
    if (!E.hasEdits()) {   // the edits of the last visit
      try { const o = JSON.parse(localStorage.getItem(storeKey()) || 'null'); if (o) { E.restore(o); api.recomputeEdit(await E.apply()); } } catch (err) { /* ignore */ }
    }
    refreshLayers(); status('');
    map.on('mousedown', dragStart); map.on('touchstart', dragStart); map.on('click', onClick); map.on('mousemove', onMove); map.on('zoomend', hideBase); map.on('moveend', hideBase); map.on('idle', hideBase); map.on('moveend', showHere);
    document.addEventListener('keydown', onKey);
    renderPanel();
  }
  function exit(btn) {
    if (window.__scoreAskCompute) window.__scoreAskCompute();   // changes made in the panel wait for the answer
    on = false; draft = null; sel = null; tool = 'select';
    btn.classList.remove('active');
    window.__routeEditorMode = 'idle';
    window.__scoreEditOn = !!(E && E.hasEdits());   // the recomputed colours stay while there are edits
    if (map) {
      map.off('mousedown', dragStart); map.off('touchstart', dragStart); map.off('click', onClick); map.off('mousemove', onMove); map.off('zoomend', hideBase); map.off('moveend', hideBase); map.off('idle', hideBase); map.off('moveend', showHere);
      map.doubleClickZoom.enable(); map.boxZoom.enable(); map.getCanvas().style.cursor = '';
      for (const id of LAYERS) if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', 'none');
      showBase(); showNewLines();
    }
    document.removeEventListener('keydown', onKey);
    if (popup) popup.remove();
    if (panel) panel.remove();
    document.body.classList.remove('scoreEditing');
    if (tip) tip.remove();
    panel = null; tip = null;
  }
  function install() {
    const old = $('routeEditToggleBtn');
    if (!old) return false;
    const btn = old.cloneNode(true);   // the map's own draw-a-line handlers stay on the old node
    btn.textContent = 'Custom scenario'; btn.title = 'Edit routes and stops, add lines, change the headway and goal scenarios';
    old.parentNode.replaceChild(btn, old);
    const tb = $('route-toolbar'); if (tb) tb.style.display = 'none';
    btn.addEventListener('click', (ev) => { ev.stopPropagation(); if (on || panel) exit(btn); else enter(btn); });
    const ns = document.createElement('style'); ns.textContent = '#routeEditToggleBtn.scoreNoEdit{display:none !important}'; document.head.appendChild(ns);
    const allow = () => { const ok = !!window.__scoreApi && (!window.__scoreApi.presetName || window.__scoreApi.presetName() === 'Custom'); btn.classList.toggle('scoreNoEdit', !ok); if (!ok && (on || panel)) exit(btn); };   // drawing and editing only under the Custom score
    allow(); window.addEventListener('scoringchange', allow); setTimeout(allow, 1500);
    return true;
  }
  const tryInstall = () => { if (!install()) setTimeout(tryInstall, 400); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', tryInstall); else tryInstall();
  window.__scoreEditDebug = { engine: () => E, state: () => ({ tool, toolRoute, sel, history: history.length }) };
})();
