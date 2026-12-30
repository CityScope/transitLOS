/* The "More transit / more housing" borders of the map under the scoring on show. Zoomed in, the inhabited hexagons of the markers' level (one small file, potcells.js) are judged here with the curves and the
   rule of the Potential tab (stats_potential.js: __potRule) and the ones with a potential are drawn as one GeoJSON layer. Zoomed out, where they would be too small to see, the areas or larger hexagons on
   the map are marked instead when PART of their people lack transit, or when more housing adds PART to them. A national map has one model for the whole country and those lists in its statistics table, worked out by the
   build (country/potential_areas.py), so it loads nothing for them; under a scoring made in the page they come from the sampled rows of that table. A city map adds up its hexagons. */
(function () {
  const COLOUR = ['', '#e91e8c', '#1e6fd9'], SOURCE = 'potential-cells', SLICE = 25, PART = 0.1, FEW = 5, COARSE_ZOOM = 11, FINE_ZOOM = { 8: 9, 9: 10, 10: 11 };   // SLICE: ms of work before the page gets its turn; FINE_ZOOM: by the markers' level, from here on the markers themselves, whatever the map is filled with; FEW: sampled rows an area needs
  const WIDTH = ['interpolate', ['linear'], ['zoom'], 7, 1.2, 9, 1, 10, 1.4, 11, 2.2, 13, 3.4, 16, 2.4];
  /* where the hexagons come from: {key(), table(), cells() -> {ids, lon, lat, areas}, value(field, i), own(i) (the hexagon's own density), people(i), score(i) (null while unknown), blocked(i) (half of it or more is water, park, forest or protected: no housing), live()} */
  const src = () => window.__potSource, map = () => window.__mainMap || window.__map;
  let timer = 0, turn = 0, last = null, curve = null, wait = 0, tries = 0, mine = null, bases = null, drawn = null, res = 9;   // res: the level of the markers, known once their file is read
  const edges = (m) => { const b = m.getBounds(); return [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]; };
  /* the markers are drawn for the view and as much again on every side; a move out of that draws them anew */
  const around = (m) => { const [w, b, e, t] = edges(m); return [2 * w - e, 2 * b - t, 2 * e - w, 2 * t - b]; };
  const inside = (m, box) => { if (!box) return true; const v = edges(m); return v[0] >= box[0] && v[1] >= box[1] && v[2] <= box[2] && v[3] <= box[3]; };
  const visible = (m, id) => !!m.getLayer(id) && m.getLayoutProperty(id, 'visibility') !== 'none';
  const shown = (m) => !!mine && visible(m, mine);
  /* the page's own layer (same id, same place among the others, same checkbox) reads the hexagons made here; the coarse census levels get a line of their own, on the tiles they are filled from */
  function own(m) {
    if (mine && m.getSource(SOURCE)) return true;
    const all = (m.getStyle() || {}).layers || [], l = all.find((q) => /^development:/.test(q.id)); if (!l) return false;
    const next = all[all.findIndex((q) => q.id === l.id) + 1]; mine = l.id;
    m.addSource(SOURCE, { type: 'geojson', data: { type: 'FeatureCollection', features: [] }, tolerance: 0.2, buffer: 8 }); m.removeLayer(l.id);
    m.addLayer({ id: l.id, type: 'line', source: SOURCE, maxzoom: l.maxzoom || 24, layout: { visibility: (l.layout || {}).visibility || 'none', 'line-join': 'round' },
      paint: { 'line-color': ['match', ['get', 'f'], 1, COLOUR[1], COLOUR[2]], 'line-width': WIDTH } }, next && next.id);
    bases = all.map((q) => { const s = /^(hexagons|circles):h3_(\d+)/.exec(q.source || ''), c = /^census:census_(\w+?)(__chunk\d+)?$/.exec(q.source || ''); return q.type !== 'fill' && q.type !== 'circle' ? null : s ? { id: q.id, res: +s[2] } : c ? { id: q.id, level: c[1] } : null; }).filter(Boolean);
    return true;
  }
  /* what the map draws now: {level, layers} a coarse census level, {res} hexagons larger than the markers, {} the markers themselves */
  function view(m) {
    const z = m.getZoom(); if (z >= (FINE_ZOOM[res] || 9.5)) return { name: '' };
    const on = bases.filter((b) => { const l = m.getLayer(b.id); return l && z >= (l.minzoom || 0) && z < (l.maxzoom || 24) && visible(m, b.id); }), c = on.filter((b) => b.level && m.getLayer(b.id).maxzoom <= COARSE_ZOOM);
    if (c.length) return { level: c[0].level, layers: c.map((b) => b.id), name: c[0].level };
    if (on.some((b) => b.level)) return { name: '' };
    const r = on.length ? on[0].res : z < 6 ? 5 : z < 8 ? 7 : 24; return r < res ? { res: r, name: 'h3_' + r } : { name: '' };
  }
  function curves(s, key) {
    const d = s.table(); if (curve && curve.key === key && curve.d === d) return curve; if (!d || !d.equity_curve || !d[d.equity_curve.field] || !window.__potRule) return null;
    const c = __potRule.curve(d, d.equity_curve); return c ? (curve = { key, d, c, ref: __potRule.limit(d, c) }) : null;
  }
  /* unit of every row, its people, flag and the people a housing one could add -> Map(unit -> 1 or 2); `known`: units judged from too few rows to say */
  function sum(n, unit, people, flag, more, few) {
    const by = new Map(), out = new Map(); for (let i = 0; i < n; i++) { const u = unit(i); if (u == null) continue; let e = by.get(u); if (!e) by.set(u, e = [0, 0, 0, 0]); const p = people(i), f = flag(i); e[0] += p; e[3]++; if (f === 1) e[1] += p; else if (f === 2) e[2] += more(i); }
    by.forEach((e, u) => { if (!(e[0] > 0)) return; if (e[3] < few) { out.set(u, -1); return; } const a = e[1] / e[0], b = e[2] / e[0]; out.set(u, a >= PART && a >= b ? 1 : b >= PART ? 2 : 0); }); return out;
  }
  /* `few`: an area judged from too few sampled rows takes what the build found */
  const listed = (L) => { const out = new Map(); if (L) { L.transit.forEach((u) => out.set(u, 1)); L.housing.forEach((u) => out.set(u, 2)); } return out; };
  function fromTable(q, v, live) {   // the coarse view of a table with the lists of the build -> Map, null without them
    const A = q.d.equity_areas; if (!A || !A[v.name]) return null; if (!live) return listed(A[v.name]);
    const R = v.level && A.rows && A.rows[v.level]; if (v.level && !R) return listed(A[v.name]);
    const t = __potRule.cells(q.d, q.c), unit = v.level ? (i) => R.ids[R.of[t.row[i]]] : (i) => window.h3.cellToParent(q.d.h3_cell[t.row[i]], v.res);
    const out = sum(t.n, unit, (i) => (q.d.population ? q.d.population[t.row[i]] || 0 : 1), (i) => t.flag[i], (i) => (q.d.population ? q.d.population[t.row[i]] || 0 : 1) * (t.hf[i] - 1), v.level ? FEW : 2); listed(A[v.name]).forEach((f, u) => { if ((out.get(u) || 0) === -1 || !out.has(u)) out.set(u, f); }); return out;
  }
  const put = (m, features) => m.getSource(SOURCE).setData({ type: 'FeatureCollection', features });
  function lines(m, v, marks) {   // the borders of the coarse census level on show; the other levels' are hidden
    bases.forEach((b) => { const id = 'potential:' + b.id; if (m.getLayer(id) && !(marks && v.layers && v.layers.includes(b.id)) && visible(m, id)) m.setLayoutProperty(id, 'visibility', 'none'); });
    if (!marks || !v.layers) return;
    const one = [], two = []; marks.forEach((f, u) => { if (f === 1) one.push(u); else if (f === 2) two.push(u); });
    v.layers.forEach((fill) => {
      const id = 'potential:' + fill, l = m.getLayer(fill), key = m.getSource(l.source).promoteId, get = ['to-string', ['get', key && typeof key === 'object' ? key[l.sourceLayer] : key || 'GEOID']];
      if (!m.getLayer(id)) m.addLayer({ id, type: 'line', source: l.source, 'source-layer': l.sourceLayer, minzoom: l.minzoom || 0, maxzoom: l.maxzoom || 24, filter: false, layout: { 'line-join': 'round' }, paint: { 'line-width': 2.4 } }, mine);   // on the border itself: one between two marked areas is as thin as any other
      m.setFilter(id, one.length + two.length ? ['match', get, one.concat(two), true, false] : false);
      m.setPaintProperty(id, 'line-color', one.length && two.length ? ['match', get, one, COLOUR[1], COLOUR[2]] : COLOUR[one.length ? 1 : 2]); m.setLayoutProperty(id, 'visibility', 'visible');
    });
  }
  const shapes = new Map(), shape = (id) => { let r = shapes.get(id); if (!r) shapes.set(id, r = window.h3.cellToBoundary(id, true)); return r; };
  const feature = (id, f, i) => ({ type: 'Feature', id: i, properties: { f }, geometry: { type: 'Polygon', coordinates: [shape(id)] } });
  function drawMarks(m, v, marks) {
    lines(m, v, v.level ? marks : null); const f = []; if (!v.level) { let i = 0; marks.forEach((k, id) => { if (k > 0) f.push(feature(id, k, i++)); }); } put(m, f);
  }
  /* the borders stay above every layer added later (buildings, relief); only lines, stops and labels go over them */
  function raise(m) {
    const all = m.getStyle().layers, mark = (l) => l.id === mine || /^potential:/.test(l.id), over = (l) => /route|stop|line_glow/i.test(l.id) || l.type === 'symbol';
    const marks = all.filter(mark), last = all.reduce((k, l, i) => (mark(l) || over(l) ? k : i), -1), first = all.findIndex(mark); if (!marks.length || last < first) return;
    const next = all.slice(last + 1).find((l) => !mark(l)); marks.forEach((l) => m.moveLayer(l.id, next && next.id));
  }
  async function paint() {
    const m = map(), s = src(); if (!m || !m.getStyle || !window.h3 || !s || !own(m)) return; if (!shown(m)) { lines(m, {}, null); return; }
    if (m.getLayer(mine).minzoom) m.setLayerZoomRange(mine, 0, 24);   // the page draws its own markers from a high zoom on only
    raise(m);
    const my = ++turn, key = s.key(), q = key && curves(s, key), v = view(m), live = s.live();   // (the table of an area takes the place of the country's when it arrives)
    if (!q) { if (wait++ < 100) later(300); return; }
    if (drawn && drawn.q === q && drawn.name === v.name && !live && inside(m, drawn.box)) return;
    const T = v.name ? fromTable(q, v, live) : null; if (T) { drawMarks(m, v, T); drawn = { q, name: v.name }; wait = 0; return; }
    const C = s.cells(); if (!C) { if (wait++ < 100) later(300); return; } if (C.res !== res) { res = C.res; later(0); return; }
    let missing = false, box = null;
    if (!last || last.q !== q || live) {
      /* a scoring worked out in the page has a value for the cells in view only: the others keep what they had */
      const [w, b, e, t] = live ? edges(m) : [], n = C.ids.length;
      const same = last && live && last.q === q, flags = same ? last.flags : new Uint8Array(n), more = same ? last.more : new Float32Array(n), old = last; let clock = performance.now();
      for (let i = 0; i < n; i++) {
        if ((i & 1023) === 0 && performance.now() - clock > SLICE) { await new Promise((r) => setTimeout(r, 0)); if (my !== turn) return; clock = performance.now(); }
        if (live && (C.lon[i] < w || C.lon[i] > e || C.lat[i] < b || C.lat[i] > t)) continue;
        const d = s.value(q.c.field, i), y = s.score(i); if (y == null) { missing = true; if (old) { flags[i] = old.flags[i]; more[i] = old.more[i]; } continue; }
        const r = d > 0 ? __potRule.one(q.c, q.ref, d, y, s.blocked(i) ? 1 : 0, s.own(i)) : null; flags[i] = r ? r.flag : 0; more[i] = flags[i] === 2 ? Math.exp(r.hp) - 1 : 0;
      }
      if (my !== turn) return; last = { q, flags, more };
    }
    const F = last.flags, A = v.level && C.areas && C.areas[v.level];
    if (v.res || A) {
      const parent = v.res && (C.parents = C.parents || {})[v.res] || (v.res && (C.parents[v.res] = C.ids.map((id) => window.h3.cellToParent(id, v.res))));
      drawMarks(m, v, sum(F.length, v.res ? (i) => parent[i] : (i) => A.ids[A.of[i] - 1], s.people, (i) => F[i], (i) => s.people(i) * last.more[i], 1));
    } else { lines(m, {}, null); const f = [], [w, b, e, t] = box = around(m); for (let i = 0; i < F.length; i++) if (F[i] && C.lon[i] >= w && C.lon[i] <= e && C.lat[i] >= b && C.lat[i] <= t) f.push(feature(C.ids[i], F[i], i)); put(m, f); }
    drawn = { q, name: v.name, box }; wait = 0; if (missing && tries++ < 20) later(300);
  }
  function later(ms) { clearTimeout(timer); timer = setTimeout(paint, ms); }
  const again = () => { tries = 0; wait = 0; later(60); };
  (function start() {
    const m = map(); if (!m || !m.on || !m.getStyle || !src() || !own(m)) { setTimeout(start, 300); return; }
    ['scoringchange', 'scorelivescn', 'cellvaluesload', 'statsarealoaded', 'potcells'].forEach((e) => window.addEventListener(e, again));
    let was = ''; const look = () => { const on = shown(m) ? 'on ' + view(m).name : ''; if (on !== was) { was = on; again(); } };
    m.on('moveend', () => { if (shown(m) && (src().live() || (drawn && !inside(m, drawn.box)))) again(); else look(); }); m.on('zoom', look); m.on('styledata', () => { if (shown(m)) raise(m); look(); }); look();
  })();
  window.__potFlags = { paint, counts: () => { const n = [0, 0, 0]; if (last) last.flags.forEach((v) => n[v]++); return n; } };
})();
