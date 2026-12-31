/* The transit share of a national map under any scoring and any edit of the services, by the model of transitlos/country/share_model.py: a straight line of the level of service of a place
 * and of that around it, moved for each place by its density and census. web/<area>/share.bin.gz (country/share_pack.py) has the hexagons of the baked scorings; the change of the level of service under another scoring comes from the
 * national sample (sdb_scoring.js), so that a changed line also moves the share of the places around.
 *
 *   __nationShare.level(name, ask) / .rows(dir, ids, ask) / .cell(id, ask) -> the share under `ask` minus the baked one, per unit; .drawn(levels, tiles, ask) for the hexagons and polygons on screen
 *   ask = {key, params, profiles, presets, model: 'Fit' | 'Literature'}: `params` null = the baked scoring of `model`
 */
(function () {
  'use strict';
  const CFG = window.NATION_CFG; if (!CFG || !window.__uSample) return;
  const G = ['core', 'w', 'stops'], TYPES = { uint64: BigUint64Array, uint16: Uint16Array, uint32: Uint32Array, float32: Float32Array };
  let loading = null, last = { key: null, p: null };
  async function read() {
    const buf = await new Response((await fetch(CFG.area + 'share.bin.gz')).body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer(), h = new Uint32Array(buf, 0, 1)[0];
    const D = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, h))); let at = 8 + h;
    for (const [name, type, n] of D.arrays) { const T = TYPES[type]; D[name] = new T(buf, at, n); at += Math.ceil(n * T.BYTES_PER_ELEMENT / 8) * 8; }
    const max = (a) => { let m = 0; for (const v of a) if (v > m) m = v; return m; }, W = D.wide;
    D.n = D.id.length; D.at = new Map(); D.id.forEach((h3id, i) => D.at.set(h3id, i)); D.nj = max(D.j) + 2 * W + 2; D.ni = max(D.i) + 2 * W + 1;
    D.pos = new Uint32Array(D.n); for (let i = 0; i < D.n; i++) D.pos[i] = (D.i[i] + W) * D.nj + D.j[i] + W + 1;
    D.people = {}; for (const m of Object.values(D.models)) if (!D.people[m.disk]) D.people[m.disk] = disk(D, D.pop, m.disk); return D;
  }
  const data = () => loading || (loading = read().catch((e) => { loading = null; throw e; }));
  /* sums over the disk of radius k around every hexagon: running sums along the rows of the hexagon grid, one difference per row of the disk */
  function disk(D, x, k) {
    const run = new Float64Array(D.ni * D.nj), out = new Float64Array(D.n), nj = D.nj; for (let i = 0; i < D.n; i++) run[D.pos[i]] = x[i];
    for (let r = 0; r < D.ni; r++) { let s = 0; for (let c = r * nj, e = c + nj; c < e; c++) { s += run[c]; run[c] = s; } }
    for (let i = 0; i < D.n; i++) { let s = 0; const p = D.pos[i]; for (let a = -k; a <= k; a++) { const q = p + a * nj; s += run[q + Math.min(k, a + k)] - run[q + Math.max(-k, a - k) - 1]; } out[i] = s; }
    return out;
  }
  /* what every hexagon adds to the level of service of its cells, to the log-odds of their share, and what it multiplies it by (share_model.around); `change`: the change of the mean level of service (0-1) of every
     hexagon from the baked scoring of the model, or null */
  function around(D, model, change) {
    const M = D.models[model], s0 = D['score_' + model], moved = D['moved_' + model], n = D.n, own = new Float64Array(n), ps = new Float64Array(n), add = new Float64Array(n), odds = new Float64Array(n), times = new Float64Array(n);
    for (let i = 0; i < n; i++) { own[i] = Math.max(0, s0[i] + (change ? change[i] : 0)); ps[i] = D.pop[i] * own[i]; }
    const near = disk(D, ps, M.disk), people = D.people[M.disk], [c, d] = M.moved_line, [UP, DOWN, FULL] = D.limits || [4, 4, 0];
    for (let i = 0; i < n; i++) {
      add[i] = M.near * near[i] / Math.max(people[i], 1e-6); const both = own[i] + add[i]; odds[i] = Math.exp(Math.max(-DOWN, Math.min(UP * (FULL ? Math.min(1, both / (FULL * M.m)) : 1), moved[i] - c - d * both))); times[i] = Math.max(0, 1 + M.level + M.tilt * (both - M.m));
    }
    return { M, add, odds, times };
  }
  const shareOf = (C, i, s) => { const p = Math.min(1, Math.max(0, C.M.k * (s + C.add[i]))); return Math.min(1, p * C.odds[i] / (1 - p + p * C.odds[i]) * C.times[i]); };   // scoring/share_link.py
  /* the two situations a request compares: {D, old: the baked fit, now: the one asked for} */
  async function prepare(ask) {
    if (last.key === ask.key) return last.p; const I = window.__uSample.inner;
    const p = (async () => {
      const [D] = await Promise.all([data(), window.__uSample.load(CFG.area)]), old = D.old || (D.old = around(D, ask.presets[0].name, null)), base = ask.presets[0].params;
      if (!ask.params) return { D, old, now: around(D, ask.model, null), model: ask.model, change: null, o: await I.make(ask.presets.find((q) => q.name === ask.model).params, base, null, ask.presets) };
      const o = await I.make(ask.params, base, ask.profiles, ask.presets), db = I.db(), l = db.byName.h3_8, tiles = Object.keys(db.index.tiles).filter((t) => db.index.tiles[t].c === undefined);
      await db.ensure(tiles, l.block, G, 'share'); const A = db.means(null, l.block, G, I.scorer(db, o), ['h3_8']).h3_8, change = new Float32Array(D.n); db.release('share');
      A.forEach((a, id) => { const i = D.at.get(id), d = a[2] > 0 ? (a[0] - a[1]) / a[2] / 100 : 0; if (i !== undefined && Math.abs(d) > 1e-5) change[i] = d; });
      return { D, old, now: around(D, ask.presets[0].name, change), model: ask.presets[0].name, change, o };
    })();
    last = { key: ask.key, p }; p.catch(() => { if (last.p === p) last = { key: null, p: null }; }); return p;
  }
  /* the shares of the rows of a piece: [asked, baked] */
  function values(P, db) {
    const score = window.__uSample.inner.scorer(db, P.o), up = window.__uSample.inner.parent;
    return (c, n, k) => {
      const [now, was] = score(c, n, k), a = new Float32Array(n), b = new Float32Array(n); let id = null, i;
      for (let r = 0; r < n; r++) { const q = up(c.id[r], 8); if (q !== id) { id = q; i = P.D.at.get(q); } if (i === undefined) continue; a[r] = shareOf(P.now, i, now[r] / 100); b[r] = shareOf(P.old, i, was[r] / 100); }
      return [a, b];
    };
  }
  const change = (a) => (a && a[2] > 0 ? (a[0] - a[1]) / a[2] : null);
  const API = window.__nationShare = {
    /* the people of some places who use transit, now and with other levels of service there: rows [{id, w: people, now, then}] -> [now, then]. The places around them are raised together:
       each row adds what its people gain to its res-8 hexagon. ask: the scoring on show, null = the baked one */
    riders: async (rows, ask) => {
      const D = await data(), I = window.__uSample.inner, P = ask ? await prepare(ask) : null, model = P ? P.model : 'Fit', was = P ? P.now : D.old || (D.old = around(D, model, null));
      const more = P && P.change ? Float64Array.from(P.change) : new Float64Array(D.n), at = rows.map((r) => D.at.get(I.parent(BigInt('0x' + r.id), 8)));
      rows.forEach((r, k) => { if (at[k] !== undefined && D.pop[at[k]] > 0) more[at[k]] += r.w * (r.then - r.now) / 100 / D.pop[at[k]]; });
      const then = around(D, model, more); let a = 0, b = 0; rows.forEach((r, k) => { if (at[k] === undefined) return; a += r.w * shareOf(was, at[k], r.now / 100); b += r.w * shareOf(then, at[k], r.then / 100); }); return [a, b];
    },
    /* every unit of a level: Map(id -> change of its share) */
    level: async (name, ask) => {
      const P = await prepare(ask), db = window.__uSample.inner.db(), l = db.byName[name]; if (!l) return null; if (l.lazy) await db.loadLevel(name);
      const tiles = Object.keys(db.index.tiles).filter((t) => db.index.tiles[t].c === undefined), out = new Map(); await db.ensure(tiles, l.block, G, 'share'); const A = db.means(null, l.block, G, values(P, db), [name])[name]; db.release('share');
      db.unitIndex(name).forEach((k, id) => { const v = change(A.get(k)); if (v !== null) out.set(String(id), v); }); return out;
    },
    /* the cells of a statistics table, from the sample made for it or from the map's own rows there */
    rows: async (dir, ids, ask) => {
      const P = await prepare(ask), I = window.__uSample.inner, d = await I.store(dir);
      if (d) { const l = d.index.levels[0]; await d.ensure(Object.keys(d.index.tiles), l.block, G, 'rows'); if (l.lazy) await d.loadLevel(l.name); const A = d.means(null, l.block, G, values(P, d), [l.name])[l.name], ix = d.unitIndex(l.name); return ids.map((c) => change(A.get(ix.get(c)))); }
      return API.cells(ids, ask);
    },
    /* hexagons of one resolution */
    cells: async (ids, ask) => {
      const P = await prepare(ask), I = window.__uSample.inner, db = I.db(), res = Number((BigInt('0x' + ids[0]) >> 52n) & 15n), l = db.levels[res], T = db.index.tile_res; if (!l) return ids.map(() => null);
      const tiles = [...new Set(ids.flatMap((c) => (res >= T ? [I.parent(BigInt('0x' + c), T).toString(16)] : h3.cellToChildren(c, T))))].filter((t) => db.index.tiles[t]);
      await db.ensure(tiles, l.block, G, 'cells'); const A = db.means(tiles, l.block, G, values(P, db), [l.name])[l.name]; db.release('cells'); return ids.map((c) => change(A.get(BigInt('0x' + c))));
    },
    /* the units of a level that lie in some tiles (what a view shows): Map(id -> change) */
    drawn: async (name, tiles, ask) => {
      const P = await prepare(ask), db = window.__uSample.inner.db(), l = db.byName[name]; if (!l) return null; if (l.lazy) await db.loadLevel(name); const use = db.tilesFor(name, tiles);
      await db.ensure(use, l.block, G, 'drawn'); const A = db.means(use, l.block, G, values(P, db), [name])[name], out = new Map(); db.release('drawn');
      if (l.res !== null) A.forEach((a, id) => { const v = change(a); if (v !== null) out.set(id.toString(16), v); }); else db.unitIndex(name).forEach((k, id) => { const v = change(A.get(k)); if (v !== null) out.set(String(id), v); }); return out;
    },
  };
})();
