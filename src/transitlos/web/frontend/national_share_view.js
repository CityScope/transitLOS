/* Where a national map shows the predicted transit share, under a scoring that is not the baked fit or with edited services: the statistics tables, the ranking, the card of a place, and the opacity and the
 * size of the hexagons, circles and census polygons. The values are the baked ones plus the change worked out by national_share.js. */
(function () {
  'use strict';
  const S = window.__nationShare, api = window.__scoreApi, FIELD = 'predicted_transit_share'; if (!S || !api || !api.ask) return;
  const map = () => window.__mainMap || window.__map, add = (v, d) => (v == null || d == null ? v : Math.max(0, Math.min(1, v + d))), same = (ask) => { const a = api.ask(); return !!a && a.key === ask.key; };
  const again = () => { window.__statsVersion = (window.__statsVersion || 0) + 1; if (window.__scopeRerender) window.__scopeRerender(); window.dispatchEvent(new Event('statsarealoaded')); };

  /* a statistics table: its column takes the scoring's values as soon as they are there */
  api.shareOfTable = function (t, d, dir) {
    const ask = api.ask(); if (!ask || !Array.isArray(d.h3_cell) || t.__shareKey === ask.key || !(FIELD in d)) return t; Object.defineProperty(t, '__shareKey', { value: ask.key, writable: true });
    api.busy(true); S.rows(dir, d.h3_cell, ask).then((v) => { if (!same(ask) || t.__shareKey !== ask.key) return; const b = d[FIELD]; Object.defineProperty(t, FIELD, { value: b.map((x, i) => add(x, v[i])), writable: true, configurable: true, enumerable: true }); again(); })
      .catch((x) => { t.__shareKey = null; console.warn('transit share of the statistics', x); }).then(() => api.busy(false)); return t;
  };

  /* the card of a place: a promise of the share, or null */
  api.shareOfCell = (cell, baked) => { const ask = api.ask(); return ask && baked != null ? S.cells([cell], ask).then((v) => (same(ask) ? add(baked, v[0]) : null)).catch(() => null) : null; };

  window.__shareRiders = (area, data, rows) => S.riders(rows, api.ask());   // the Potential tab

  /* the ranking by the predicted share */
  const ranks = new Map();
  window.__rkColumnOver = function (level, column, rows, key) {   // `key`: the value of a row to change
    const ask = api.ask(), name = api.units[level]; if (column !== FIELD || !ask || !name) return; let e = ranks.get(level);
    if (!e || e.key !== ask.key) {
      e = { key: ask.key, map: null }; ranks.set(level, e); api.busy(true);
      S.level(name, ask).then((m) => { e.map = api.toMetro(m, level); if (ranks.get(level) === e && window.__statsTab === 'ranking' && window.__renderActiveTab) window.__renderActiveTab(); }).catch((x) => { ranks.delete(level); console.warn('transit share of the ranking', x); }).then(() => api.busy(false));
    }
    for (const r of rows) { const d = e.map && e.map.get(String(level === 'state' ? r.state : r.id)); r[key] = e.map ? add(r[key], d === undefined ? 0 : d) : null; }
  };

  /* the map: opacity (paint, by a state of each feature) and size of the circles (layout, by the ids in view) */
  const GET = '["get","' + FIELD + '"]', STATE = '["coalesce",["feature-state","share_now"],' + GET + ']', sizes = new Map(), put = new Map(); let shown = null, running = false, dirty = true;
  const opacityOf = (l) => (l.type === 'fill' ? 'fill-opacity' : l.type === 'symbol' ? 'icon-opacity' : l.type === 'circle' ? 'circle-opacity' : null);
  function uses() {   // the layers on screen that read the share
    const m = map(), z = m.getZoom(); return (m.getStyle().layers || []).filter((l) => /^(hexagons|circles|census):/.test(l.id) && opacityOf(l) && z >= (l.minzoom || 0) && z < (l.maxzoom || 24) && (l.layout || {}).visibility !== 'none')
      .map((l) => ({ l, paint: JSON.stringify((l.paint || {})[opacityOf(l)] || 0), size: l.type === 'symbol' ? JSON.stringify((l.layout || {})['icon-size'] || 0) : '' })).filter((u) => u.paint.indexOf(GET) >= 0 || u.size.indexOf(GET) >= 0);
  }
  function restore() {   // the baked fit is on show again
    const m = map(); put.forEach((v, k) => { const [source, sourceLayer, id] = k.split('\u0001'); try { m.removeFeatureState({ source, sourceLayer, id }, 'share_now'); } catch (e) { /* the tile is gone */ } }); put.clear();
    sizes.forEach((v, id) => { if (m.getLayer(id) && JSON.stringify(m.getLayoutProperty(id, 'icon-size')) === v.now) m.setLayoutProperty(id, 'icon-size', JSON.parse(v.was)); }); sizes.clear(); shown = null;
  }
  async function draw() {
    const m = map(); if (running || !m || !m.getStyle()) return; const ask = api.ask(); if (!ask) { if (shown) restore(); return; } if (!dirty && shown === ask.key) return; const on = uses(); if (!on.length) return;
    running = true; dirty = false; api.busy(true);
    try {
      const db = window.__uSample.inner.db() || (await window.__uSample.load(window.NATION_CFG.area), window.__uSample.inner.db()), b = m.getBounds(), tiles = db.tilesIn([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]), vals = new Map();
      for (const u of on) {
        const level = api.levelOf(u.l['source-layer'] || u.l.source); if (!level) continue; if (!vals.has(level)) vals.set(level, await S.drawn(level, tiles, ask)); if (!same(ask)) return; const V = vals.get(level); if (!V) continue;
        const list = [], seen = new Set();
        for (const f of m.queryRenderedFeatures({ layers: [u.l.id] })) {
          if (f.id == null || seen.has(f.id)) continue; seen.add(f.id); const d = V.get(String(f.id)), v = add(+f.properties[FIELD] || 0, d === undefined ? 0 : d), k = f.source + '\u0001' + f.sourceLayer + '\u0001' + f.id;
          if (put.get(k) !== v) { m.setFeatureState({ source: f.source, sourceLayer: f.sourceLayer, id: f.id }, { share_now: v }); put.set(k, v); } if (u.size && f.properties.h3_cell && d !== undefined && Math.abs(d) > 0.002) list.push(f.properties.h3_cell, +v.toFixed(4));
        }
        if (u.paint.indexOf(GET) >= 0 && u.paint.indexOf('share_now') < 0) m.setPaintProperty(u.l.id, opacityOf(u.l), JSON.parse(u.paint.split(GET).join(STATE)));
        const was = u.size && (sizes.get(u.l.id) || {}).now === u.size ? sizes.get(u.l.id).was : u.size;
        if (was && was.indexOf(GET) >= 0 && list.length) { const now = was.split(GET).join(JSON.stringify(['match', ['get', 'h3_cell'], ...list.slice(0, 8000), ['get', FIELD]])); if (now !== u.size) { m.setLayoutProperty(u.l.id, 'icon-size', JSON.parse(now)); sizes.set(u.l.id, { was, now: JSON.stringify(m.getLayoutProperty(u.l.id, 'icon-size')) }); } }
      }
      shown = ask.key;
    } catch (x) { console.warn('transit share of the map', x); } finally { running = false; api.busy(false); }
  }
  const wait = setInterval(() => { const m = map(); if (!m) return; clearInterval(wait); m.on('moveend', () => { dirty = true; }); m.on('idle', draw); }, 300);
  window.addEventListener('scoringchange', () => { dirty = true; const m = map(); if (m) m.triggerRepaint(); });
  document.addEventListener('change', (e) => { if (e.target && /^(opacitySelect|circleFieldSelect)$/.test(e.target.id)) dirty = true; }, true);
})();
