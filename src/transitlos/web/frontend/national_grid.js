/* The scenarios of a country's page with the reader's own settings (window.__goals: headway factor, level of service goals and transit share goals by settlement class). The country solved a grid of settings
 * beforehand (country/scenario_grid.py: stats_chunks/scenario_grid/<level>.bin.gz); the values between them are worked out here, as the change from the default settings, whose scenarios are solved exactly.
 *   __natGrid.custom()                whether any setting is not the default one
 *   __natGrid.level(name)             Promise of the level's grid
 *   __natGrid.change(grid, today)     {dial, goal, share: {dlos, dsh, veh}} to add to the default scenario of every area (null: that scenario has its default settings) */
(function () {
  'use strict';
  const HX = 0.5, CFG = window.NATION_CFG || {}, files = {};
  const G = () => window.__goals, C = () => window.__urbanClasses || [], KINDS = { goal: ['goals', 'goal'], share: ['shares', 'share'] };
  const own = (kind) => G()[KINDS[kind][0]](), usual = (kind) => C().map((c) => c[KINDS[kind][1]]);
  const moved = (kind) => { if (!G() || !C().length) return false; if (kind === 'dial') return Math.abs(G().headway() - HX) > 1e-6; const u = usual(kind); return own(kind).some((v, i) => +v !== +u[i]); };
  const custom = () => ['dial', 'goal', 'share'].some(moved);

  function parse(buf) {
    const n = new Uint32Array(buf, 0, 1)[0], h = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n))), raw = buf.slice(4 + n), P = h.pairs, H = h.headways.length;
    const S = Object.values(h.goals).reduce((s, v) => s + v.length * C().length, 0);
    let at = 4 * P;
    const next = (T, k) => { const a = new T(raw, at, k); at += k * T.BYTES_PER_ELEMENT; return a; };
    return { ...h, pair: new Uint32Array(raw, 0, P), S, los: { goals: next(Int16Array, S * P), headways: next(Int16Array, H * P) }, sh: { goals: next(Int16Array, S * P), headways: next(Int16Array, H * P) }, fleet: next(Uint16Array, S * 3 * h.areas) };
  }
  const level = (name) => files[name] || (files[name] = fetch('stats_chunks/scenario_grid/' + name + '.bin.gz').then((r) => { if (!r.ok) throw new Error(r.status); return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer(); }).then(parse)
    .catch((e) => { delete files[name]; throw e; }));

  /* [[place, weight], ...] of the values around x; no goal weighs nothing, beyond the last value counts as the last */
  function between(values, x) {
    x = Math.min(x, values[values.length - 1]);
    const j = values.findIndex((v) => v >= x), lo = j ? values[j - 1] : 0, t = (x - lo) / (values[j] - lo);
    return [[j - 1, 1 - t], [j, t]].filter((q) => q[0] >= 0 && q[1] > 0);
  }
  /* the most of the goals of each class alone: `table` has `w` numbers for every setting (combined in scenario_grid.py) */
  function combined(g, table, w, kind, wanted) {
    const n = wanted.length, first = kind === 'goal' ? 0 : g.goals.goal.length * n, values = g.goals[kind], best = new Float32Array(w);
    wanted.forEach((x, c) => {
      if (!(x > 0)) return;
      const q = between(values, x).map(([i, t]) => [(first + c * values.length + i) * w, t]);
      for (let i = 0; i < w; i++) { let v = 0; for (const [o, t] of q) v += t * table[o + i]; if (v > best[i]) best[i] = v; }
    });
    return best;
  }
  /* a headway factor between those of the grid, along its logarithm; 1 changes nothing */
  function faster(g, table, w, x) {
    const xs = g.headways.map((v, i) => [Math.log(v), i]).concat([[0, -1]]).sort((a, b) => a[0] - b[0]), l = Math.min(Math.max(Math.log(x), xs[0][0]), xs[xs.length - 1][0]);
    const j = Math.max(1, xs.findIndex((q) => q[0] >= l - 1e-9)), a = xs[j - 1], b = xs[j], t = (l - a[0]) / (b[0] - a[0]), out = new Float32Array(w);
    [[a[1], 1 - t], [b[1], t]].forEach(([i, k]) => { if (i >= 0 && k) for (let q = 0; q < w; q++) out[q] += k * table[i * w + q]; });
    return out;
  }
  const minus = (a, b) => a.map((v, i) => v - b[i]);
  /* from pairs of an area and a class to areas */
  function areas(g, v, unit) { const out = new Float64Array(g.areas); for (let i = 0; i < g.pairs; i++) out[(g.pair[i] / g.classes) | 0] += v[i] * unit; return out; }

  function change(g, today) {
    const [uLos, uSh, uVeh] = g.units, out = { dial: null, goal: null, share: null };
    if (moved('dial')) {
      const x = G().headway(), d = (t, u) => areas(g, minus(faster(g, t.headways, g.pairs, x), faster(g, t.headways, g.pairs, HX)), u);
      out.dial = { dlos: d(g.los, uLos), dsh: d(g.sh, uSh), veh: today.map((v) => v && v.map((n) => n * (1 / x - 1 / HX))) };
    }
    ['goal', 'share'].filter(moved).forEach((kind) => {
      const d = (t, w) => minus(combined(g, t, w, kind, own(kind)), combined(g, t, w, kind, usual(kind))), A = g.areas, v = d(g.fleet, 3 * A);
      out[kind] = { dlos: areas(g, d(g.los.goals, g.pairs), uLos), dsh: areas(g, d(g.sh.goals, g.pairs), uSh), veh: today.map((t, i) => t && t.map((n, m) => n * uVeh * v[m * A + i])) };
    });
    return out;
  }
  window.__natGrid = { custom, level, change, parse, combined, faster };
})();
