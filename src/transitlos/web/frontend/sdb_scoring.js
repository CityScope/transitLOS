/* The transit map's scoring from the nested samples (transitlos.web.sample_pack, read with geohierarchy's SampleDB).
 *
 * Two stores of the same kind: `sdb` for the map (the cells that stand for every hexagon and tract, read for the tiles in view at the detail of the zoom) and `sdb_stats` for the statistics (the few
 * thousand rows of the whole area, read when a scoring that is not baked needs them). A piece is fetched once whoever asks and scored here once per scoring. A polygon's score is the
 * people-weighted mean of its rows (each row carries the people it stands for at each level); the scorings baked with the map (fit, literature) are read from the index, without any row.
 *
 *   __uSample.load(areaPath)  -> Promise<bool>;  __uSample.prepare(params, defaults, profiles, presets) -> Promise;  __uSample.value(hexId, res) -> [score, default score] | null  (res 8 and coarser)
 *   __uSample.unit(level, id) -> [score, default score, people] | null;  __uSample.statsRows(areas) then prepare -> unit('stats:' + area, cell id)
 *   __uTiles.prepare(bounds, params, defaults, profiles) / __uTiles.value(hexId, res)  (res 9 and finer; the tiles on screen)
 */
(function () {
  'use strict';
  const CFG = window.SCORE_CFG || {}, G = ['core', 'w', 'stops'];
  const U = window.__uSample = { ready: false, failed: false }, T = window.__uTiles = { ready: false, failed: false };
  const ZOOM_RES = [[6, 5], [8, 7], [10, 8], [11, 9], [12, 10], [99, 11]];   // map zoom -> finest H3 resolution drawn
  const resFor = (z) => { for (const [zm, r] of ZOOM_RES) if (z < zm) return r; return 11; };
  let coarse = { key: null, agg: {} }, db = null, sdb = null, loading = null, statsLoading = null, areaPath = '', stopP = null, agg = {}, aggKey = '', sagg = {}, sKey = '', exact = {}, defName = null, areas = [], lastSetup = null;
  async function bytes(url) {
    for (const u of [url + '.gz', url]) {
      const r = await fetch(u).catch(() => null); if (!r || !r.ok) continue;
      if (u.endsWith('.gz')) return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
      return r.arrayBuffer();
    }
    return null;
  }
  function stops() {
    return stopP || (stopP = (async () => {
      const g = async (f, A) => new A(await bytes(areaPath + f)), [meta, md, hh, vv, np] = await Promise.all([fetch(areaPath + 'meta.json').then((r) => r.json()), g('stop_mode.bin', Int8Array), g('stop_h.bin', Float32Array), g('stop_v.bin', Float32Array), g('stop_np.bin', Int32Array)]);
      return { md, hh, vv, np, S: meta.S, P: meta.P };
    })());
  }
  async function open(dir, base) {
    const d = new SampleDB((base === undefined ? areaPath : base) + dir, { budget: (navigator.deviceMemory || 4) * 60e6 });
    await d.open(); d.byName = {}; d.levels = {};
    for (const l of d.index.levels) { l.res = /^h3_/.test(l.name) ? +l.name.slice(3) : null; d.byName[l.name] = l; if (l.res !== null) d.levels[l.res] = l; }
    return d;
  }
  U.load = T.load = function (path) {
    if (loading) return loading;
    return (loading = (async () => {
      areaPath = path || CFG.areaPath || (window.__scoreIndexPath && window.__scoreIndexPath()) || ((CFG.base || 'web/') + ((window.__scoreArea && window.__scoreArea()) || '') + '/');
      db = await open('sdb/');
      defName = (db.index.baked || [])[0];
      U.baked = db.index.baked; U.areaPath = T.areaPath = areaPath; U.ready = T.ready = true;
      return true;
    })().catch(() => { U.failed = T.failed = true; return false; }));
  };
  const parent = (id, r) => (id & ~(0xFn << 52n)) | (BigInt(r) << 52n) | ((1n << BigInt((15 - r) * 3)) - 1n);
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  async function exactLevel(name) {   // the baked scorings' means of a level's units (a big level's are a file of their own, read when the level is shown)
    const l = db.byName[name]; if (!l || exact[name]) return;
    if (l.lazy) await db.loadLevel(name);
    if (l.exact) { const m = new Map(); l.ids.forEach((h, i) => m.set(h, i)); exact[name] = { l, idx: m }; }
  }
  const stopScore = new Map();   // scoring key -> the score of every stop profile (the last three)
  function scoreRows(pc, cols, n, params, pr, K, key, d, k) {   // the level of service of a piece's rows, kept on the piece under the scoring's key
    pc.sc = pc.sc || {}; if (pc.sc[key]) return pc.sc[key];
    let e = stopScore.get(key);
    if (!e) { const S = Scoring.prepare(params), ss = new Float32Array(pr.S * pr.P); Scoring.stopScores(S, pr.md, pr.hh, pr.vv, pr.S * pr.P, ss); e = { S, ss }; stopScore.set(key, e); if (stopScore.size > 3) stopScore.delete(stopScore.keys().next().value); }
    const out = new Float32Array(n); Scoring.cellScores(e.S, cols.cst, cols.cdist, n, K, pr.P, pr.np, pr.md, e.ss, out, null);
    if (pr.after && d) {   // new stations of the editor: they reach the rows around them
      const core = d.pieces.get(k + '.core') || pc;
      if (!core.ll) { const id = cols.id, ll = core.ll = new Float32Array(2 * n); for (let i = 0; i < n; i++) { const q = h3.cellToLatLng(id[i].toString(16)); ll[2 * i] = q[1]; ll[2 * i + 1] = q[0]; } }
      pr.after(e.S, e.ss, core.ll, n, out);
    }
    const ks = Object.keys(pc.sc); if (ks.length > 3) delete pc.sc[ks[0]];
    return (pc.sc[key] = out);
  }
  const scorer = (d, o) => (c, n, k) => {   // the two values of a row: its score and its score by default
    const pc = d.pieces.get(k + '.stops');
    return [scoreRows(pc, c, n, o.params, o.profiles, d.index.K, o.key, d, k), scoreRows(pc, c, n, o.defaults, o.orig, d.index.K, o.defKey || 'def')];
  };
  const mark = (h) => (h && h.length ? h.length + ':' + h[0] + ':' + h[h.length >> 1] + ':' + h[h.length - 1] : '');
  async function make(params, defaults, profiles, presets) {   // what a scoring needs; `exact`: the baked scoring it is, if any
    const orig = await stops(), hit = (presets || []).find((p) => same(p.params, params)), unchanged = !profiles || profiles === orig;
    const exactly = hit && unchanged && (U.baked || []).indexOf(hit.name) >= 0 ? hit.name : null;
    const base = !presets || !presets[0] || same(presets[0].params, defaults) ? '' : 'd:' + JSON.stringify(defaults);   // compared with another scoring than the baked one (the same scoring before the edits)
    return { exact: exactly, params, defaults, orig, profiles: profiles || orig, defKey: base || 'def', key: base + (hit ? 'p:' + hit.name : JSON.stringify(params)) + (unchanged ? '' : '|' + mark(profiles.hh) + (profiles.version || '')) };
  }
  async function setup(...a) { lastSetup = await make(...a); U.exactName = lastSetup.exact; return lastSetup; }
  /* the coarsest units, of the whole area (their rows are the few that every view reads): the circles are drawn a level coarser than the hexagons, and a cell without a score of its own takes the one around it */
  async function coarseLevels(o, tiles) {
    const lv = db.levels[5]; if (!lv || coarse.key === o.key) return; await db.ensure(tiles, lv.block, G, 'coarse');
    coarse = { key: o.key, agg: db.means(null, lv.block, G, scorer(db, o), db.index.levels.filter((l) => l.block <= lv.block).map((l) => l.name)) };
  }
  /* how the scoring on show reads the baked one: [baked score, score, ...] by rising baked score, from the rows of the whole area. A map draws with it at once, before the exact values of a view are there */
  let curve = { key: null, v: null };
  U.curve = function () {
    if (!db || !lastSetup || coarse.key !== lastSetup.key) return null; if (curve.key === coarse.key) return curve.v;
    const N = 25, s = new Float64Array(3 * N), f = scorer(db, lastSetup);
    db.each(Object.keys(db.index.tiles), db.levels[5].block, G, (c, n, t, b) => { const [v, d] = f(c, n, t + '.' + b); for (let i = 0; i < n; i++) { const w = c.pop[i] || 0, k = d[i] <= 0 ? 0 : Math.min(N - 1, 1 + Math.floor(d[i] / 100 * (N - 1))); s[3 * k] += w; s[3 * k + 1] += w * d[i]; s[3 * k + 2] += w * v[i]; } });
    const out = []; for (let k = 0; k < N; k++) if (s[3 * k] > 0) { const x = s[3 * k + 1] / s[3 * k]; if (!out.length || x > out[out.length - 2]) out.push(x, s[3 * k + 2] / s[3 * k]); }
    curve = { key: coarse.key, v: out.length ? out : null }; return curve.v;
  };
  /* the colours of that estimate for a map layer, over the tiles' column of the baked score; the exact colour of a unit (feature state `access_override`) goes first. One flat scale: a scale inside a scale takes seconds on a map of many layers */
  U.colours = function (column, ramp) {
    const c = U.curve(); if (!c) return null; const s = []; for (let i = 0; i < c.length; i += 2) s.push(+c[i].toFixed(3), ramp(c[i + 1]));
    return ['coalesce', ['feature-state', 'access_override'], s.length > 2 ? ['interpolate', ['linear'], ['coalesce', ['get', column], 0], ...s] : s[1]];
  };
  /* the rows just outside the view, fetched when the map is at rest: a short move then needs no request */
  U.near = async function (pad) {
    const b = bounds(); if (!db || !b || U.exactName) return; const m = window.__mainMap || window.__map, lv = (U.drawn && db.byName[U.drawn()]) || db.levels[Math.max(3, Math.min(resFor(m.getZoom()), 11))]; if (!lv) return;
    const x = (b.east - b.west) * pad, y = (b.north - b.south) * pad, tiles = db.tilesIn([b.west - x, b.south - y, b.east + x, b.north + y]); db.release('near'); if (tiles.length < 400) await db.ensure(tiles, lv.block, G, 'near');
  };
  /* the map: the detail follows the zoom and only the tiles in view are read, so a view costs about the same rows in a town and in a megacity */
  async function run(bounds, o, fine) {
    const m = window.__mainMap || window.__map, z = m ? m.getZoom() : 0, L = db.index.levels, on = U.drawn && db.byName[U.drawn()], lv = on || db.levels[Math.max(3, Math.min(resFor(z), 11))]; if (!lv) return true;   // U.drawn: the name of the level on screen, where the page knows it better than the zoom
    const need = lv.res === null ? 9 : lv.res;
    if (U.exactName && need <= 8) { await exactLevel(lv.name); aggKey = ''; return true; }
    if (fine && need <= 8) return true;
    const all = Object.keys(db.index.tiles).filter((t) => db.index.tiles[t].c === undefined);
    if (lv.res === null && lv.lazy) await db.loadLevel(lv.name);   // which units it has and which tiles they lie in
    await coarseLevels(o, all); if (U.onCoarse) U.onCoarse();
    const view = bounds ? db.tilesFor(lv.name, db.tilesIn([bounds.west, bounds.south, bounds.east, bounds.north])) : all, whole = view.length >= all.length;
    const key = o.key + '#' + need + '#' + (whole ? 'all' : view.slice().sort().join());
    if (aggKey === key) return true;
    db.release('map'); await db.ensure(view, lv.block, G, 'map');
    agg = db.means(whole ? null : view, lv.block, G, scorer(db, o), L.filter((l) => l.block <= lv.block && (l.res === null ? !l.lazy || l.loaded : l.res >= Math.min(need, 6))).map((l) => l.name));
    aggKey = key; return true;
  }
  /* the statistics: the rows of the areas on show, wherever the map is */
  async function runStats(o) {
    if (!areas.length) return;
    try { sdb = await (statsLoading || (statsLoading = open('sdb_stats/'))); } catch (e) { return; }
    const lv = areas.map((a) => sdb.byName[a]).filter(Boolean); if (!lv.length) return;
    const blk = Math.max(...lv.map((l) => l.block)), key = o.key + '#' + blk; if (sKey === key) return;
    await sdb.ensure(Object.keys(sdb.index.tiles), blk, G, 'stats');
    for (const l of lv) if (l.lazy) await sdb.loadLevel(l.name);
    sagg = sdb.means(null, blk, G, scorer(sdb, o)); sKey = key;
  }
  /* the values of a statistics table's cells under the scoring on show: from the sample made for that table (`dir`), or, where there is none (its area is small), from the map's own rows there */
  const rowStores = new Map(), store = (dir) => { if (!rowStores.has(dir)) rowStores.set(dir, fetch(dir + 'index.json', { method: 'HEAD' }).then((r) => (r.ok ? open(dir, '') : null)).catch(() => null)); return rowStores.get(dir); };
  U.inner = { db: () => db, make, scorer, parent, store };   // for what else is worked out from the sampled rows (national_share.js)
  U.rows = async function (dir, ids) {
    if (!db || !lastSetup) return null; const o = lastSetup;
    const d = await store(dir), mean3 = (a) => (a && a[2] > 0 ? [a[0] / a[2], a[1] / a[2], a[2]] : null);
    if (d) {
      const l = d.index.levels[0]; await d.ensure(Object.keys(d.index.tiles), l.block, G, 'rows'); if (l.lazy) await d.loadLevel(l.name);
      const A = d.means(null, l.block, G, scorer(d, o))[l.name], ix = d.unitIndex(l.name); return ids.map((c) => mean3(A.get(ix.get(c))));
    }
    const res = Number((BigInt('0x' + ids[0]) >> 52n) & 15n), lv = db.levels[res], tr = db.index.tile_res, tiles = [...new Set(ids.map((c) => parent(BigInt('0x' + c), tr).toString(16)))].filter((t) => db.index.tiles[t]);
    await db.ensure(tiles, lv.block, G, 'rows'); const A = db.means(tiles, lv.block, G, scorer(db, o), [lv.name])[lv.name]; db.release('rows');
    return ids.map((c) => mean3(A.get(BigInt('0x' + c))));
  };
  /* every unit of a level under a scoring, wherever the map is: Map(id -> [score, score by default, people]) */
  U.all = async function (name, params, defaults, presets, profiles) {
    if (!(await U.load())) return null; const l = db.byName[name]; if (!l) return null; if (l.lazy) await db.loadLevel(name);
    const o = await setup(params, defaults, profiles, presets), tiles = Object.keys(db.index.tiles).filter((t) => db.index.tiles[t].c === undefined), out = new Map();
    if (U.exactName) { await exactLevel(name); for (const id of l.ids) { const v = exact[name] ? exactOf(name, id) : null; if (v) out.set(String(id), v); } return out; }
    await db.ensure(tiles, l.block, G, 'all'); const A = db.means(null, l.block, G, scorer(db, o), [name])[name]; db.release('all');
    db.unitIndex(name).forEach((k, id) => { const v = mean(A.get(k)); if (v) out.set(String(id), v); }); return out;
  };
  const bounds = () => { const m = window.__mainMap || window.__map; if (!m || m.getZoom() < 6) return null; const b = m.getBounds(); return { west: b.getWest(), east: b.getEast(), south: b.getSouth(), north: b.getNorth() }; };
  U.prepare = async (params, defaults, profiles, presets) => { if (!(await U.load())) return false; const o = await setup(params, defaults, profiles, presets); const r = await run(bounds(), o); if (!U.exactName) await runStats(o); return r; };
  T.prepare = async (b, params, defaults, profiles) => { if (!(await U.load())) return false; const o = await setup(params, defaults, profiles, null); return run(b || bounds(), o, true); };
  const mean = (a) => (a && a[2] > 0 ? [a[0] / a[2], a[1] / a[2], a[2]] : null);
  function exactOf(name, id) {
    const e = exact[name], i = e.idx.get(id); if (i === undefined) return null;
    const x = e.l.exact[U.exactName][i], d = e.l.exact[defName] ? e.l.exact[defName][i] : null;
    return x == null ? null : [x, d == null ? x : d, e.l.people[i]];
  }
  function unit(name, key) {   // key: the unit id (census level, statistics row) or the H3 id
    if (name.slice(0, 6) === 'stats:') { const l = sdb && sdb.byName[name.slice(6)], A = l && sagg[l.name]; return A ? mean(A.get(sdb.unitIndex(l.name).get(key))) : null; }
    if (!db) return null;
    const l = db.byName[name]; if (!l || (l.res === null && l.lazy && !l.loaded)) return null;   // a big census level whose units are on their way
    if (U.exactName && exact[name]) return exactOf(name, key);
    const k = l.res === null ? db.unitIndex(name).get(key) : BigInt('0x' + key), A = agg[name], C = coarse.agg[name];
    return mean(A && A.get(k)) || mean(C && C.get(k));
  }
  /* one hexagon under the scoring on show, whatever level the map draws: [score, default score, people] from its own rows, or null (nobody lives there) */
  U.at = async function (id) {
    if (!db || !lastSetup) return null; const res = Number((BigInt('0x' + id) >> 52n) & 15n), l = db.levels[res], tr = db.index.tile_res; if (!l || res < tr) return null;
    const tile = parent(BigInt('0x' + id), tr).toString(16); if (!db.index.tiles[tile]) return null; await db.ensure([tile], l.block, G, 'at'); const A = db.means([tile], l.block, G, scorer(db, lastSetup), [l.name])[l.name]; db.release('at'); return mean(A.get(BigInt('0x' + id)));
  };
  /* the stops that serve a hexagon best under the scoring on show, over all its sampled cells: [{stop, dist (m), score, share, mode, h (min), v (km/h)}]. `share`: part of the people whose best stop it is; the
     other values: their average over the people who have it in reach; the service is the one that gives the score. Stops under half the best score are left out. Most people first, then the best score */
  let lonlatP = null; U.stopLonLat = () => lonlatP || (lonlatP = bytes(areaPath + 'stop_lonlat.bin').then((b) => new Float32Array(b)));   // where the stops of `reach` are
  U.use = async (...a) => { lastSetup = await make(...a); };   // the scoring alone, without reading the cells of a view
  U.reach = async function (id) {
    if (U.beforeReach) await U.beforeReach();
    if (!db || !lastSetup) return null; const o = lastSetup, res = Number((BigInt('0x' + id) >> 52n) & 15n), lv = db.levels[Math.max(res, 9)], tr = db.index.tile_res; if (!lv || res < tr) return null;
    const tile = parent(BigInt('0x' + id), tr).toString(16), want = BigInt('0x' + id); if (!db.index.tiles[tile]) return null;
    await db.ensure([tile], lv.block, G, 'reach');
    const S = Scoring.prepare(o.params), pr = o.profiles, K = db.index.K, q1 = new Float32Array(pr.P), by = new Map(); let all = 0;
    db.each([tile], lv.block, G, (c, n) => {
      const w = c['w_' + lv.name];
      for (let i = 0; i < n; i++) {
        if (parent(c.id[i], res) !== want) continue;
        const p = Math.max(w ? w[i] : c.pop[i], 1e-6); let win = null, top = 0;
        for (let k = 0; k < K; k++) {
          const s = c.cst[i * K + k]; if (s < 0) continue; const d = c.cdist[i * K + k], b = s * pr.P; let v = 0, at = b;
          Scoring.stopScores(S, pr.md.subarray(b, b + pr.P), pr.hh.subarray(b, b + pr.P), pr.vv.subarray(b, b + pr.P), pr.P, q1);
          for (let j = 0; j < pr.np[s]; j++) { const x = Scoring.outValue(S, Scoring.walkValue(S, d, pr.md[b + j], q1[j])); if (x > v) { v = x; at = b + j; } }
          if (!(v > 0)) continue; let e = by.get(s); if (!e) by.set(s, e = { w: 0, d: 0, v: 0, won: 0, top: 0, at }); if (v > e.top) { e.top = v; e.at = at; }
          e.w += p; e.d += p * d; e.v += p * v; if (v > top) { top = v; win = e; }
        }
        all += p; if (win) win.won += p;
      }
    });
    db.release('reach');
    const out = [...by].map(([stop, e]) => ({ stop, dist: e.d / e.w, score: 100 * e.v / e.w, share: e.won / all, mode: pr.md[e.at], h: pr.hh[e.at], v: pr.vv[e.at] })), best = Math.max(0, ...out.map((x) => x.score));
    return out.filter((x) => x.score >= best / 2).sort((x, y) => y.share - x.share || y.score - x.score);
  };
  const value = (id, res) => { const u = unit('h3_' + res, id); return u ? [u[0], u[1]] : null; };
  U.value = (id, res) => (res <= 8 ? value(id, res) : null);
  T.value = (id, res) => (res >= 9 ? value(id, res) : null);
  U.unit = unit;
  U.statsRows = (names) => { areas = names.slice(); };   // the statistics areas on show: their rows are read with the next prepare of a scoring that is not baked
  U.stats = () => ({ key: aggKey, statsKey: sKey, units: Object.fromEntries(Object.entries(agg).map(([r, m]) => [r, m.size])), requests: (db ? db.requests : 0) + (sdb ? sdb.requests : 0), bytes: (db ? db.bytes : 0) + (sdb ? sdb.bytes : 0), held: (db ? db.used : 0) + (sdb ? sdb.used : 0) });
  U.levels = () => (db ? db.index.levels.map((l) => l.name) : []);
  U.debug = () => ({ db, sdb, agg, sagg, aggKey });   // for the page tests
  U.has = (res) => U.ready && !!(db.levels && db.levels[res]) && res <= 8;
})();
