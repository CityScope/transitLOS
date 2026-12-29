/* Scenarios of the  map, as logic without the page (the page wires them to ScoreEdit routes and the score):
 *
 *   custom    the editor: users draw lines, delete or add stops, edit the headway of lines (edit.js).
 *   dial      "Frequency dial": one slider per mode multiplies the headway of every route of that mode by the same factor; the extra (or freed)
 *             vehicles and their purchase cost are shown, and the whole map is re-scored (so the ranking of every place changes with the sliders).
 *   share     "Share goal": the goal is a transit share per group (the same 4 groups); the fitted link turns each share into the score it needs.
 *   equality  "Equality": a count column (any share column times its population is a count: `asCounts`); headways are raised until the median
 *             score of the people counted equals that of the whole population.
 * Every scenario that raises headways itself never raises a frequency beyond MAX_FREQ_X (3) times: a headway is never cut below a third.
 *   goal      "Service goal": a column (default density within 2 km) is cut into 4 groups of equal numbers of cells; each group gets a minimum score; the
 *             cheapest headway reductions that bring every cell to its goal are searched, no route beyond MAX_FREQ_X times its frequency (a cell whose
 *             goal needs more is reported as out of reach, and gets as near to it as the limit allows).
 *
 * Vehicles: a route needs  cycle / headway  vehicles per direction pair, cycle = 2 x length / speed x (1 + LAYOVER). Changing the headway of a route from h to
 * h' needs  cycle x (1/h' - 1/h)  more vehicles; the cost is that times the price of a vehicle of its mode in the area's country (COSTS, USD, bought new,
 * a typical vehicle of each mode; reasonable assumptions, not quotes: replace them with an agency's own through `ScoreScenarios.setCosts`).
 */
(function (root) {
  const LAYOVER = 0.15, MAX_FREQ_X = 3, STEP_X = 1.25, MAX_HEADWAY_X = 2;
  /* the headway factors of the table (precomputed per route): 2 levels of less service (headway x2, x1.41: half the frequency at most), the
   * timetable as it is (1) and 5 levels of more (frequency x1.25 steps up to x3). The dial's sliders move over all of them; the searches only go
   * to the more-service side (never beyond MAX_FREQ_X). */
  const LEVELS = [MAX_HEADWAY_X, Math.SQRT2, 1].concat([1, 2, 3, 4, 5].map((k) => Math.pow(STEP_X, -k)).map((x) => Math.max(x, 1 / MAX_FREQ_X)));
  LEVELS[LEVELS.length - 1] = 1 / MAX_FREQ_X;
  const snap = (f) => LEVELS.reduce((a, b) => (Math.abs(Math.log(b / f)) < Math.abs(Math.log(a / f)) ? b : a));
  // vehicle price (thousand market USD): [bus, tram, train] by country code of the area: `COSTS` of scenarios/headway.py, from costs/params.py (tests/test_costs.py compares them)
  const COSTS = {
    US: [650, 5500, 26500], CA: [650, 4400, 21800], ES: [400, 3300, 9400], DE: [450, 4500, 11200], IL: [420, 3800, 10700], TW: [350, 3300, 9600],
    CN: [250, 2500, 7000], CL: [320, 3300, 9300], MX: [300, 3300, 9300], default: [420, 3800, 9800], AD: [400, 3300, 9400],
  };
  let costs = COSTS;
  function setCosts(c) { costs = Object.assign({}, COSTS, c); }
  const price = (cc, mode) => (costs[cc] || costs.default)[mode] * 1000;

  function haversine(a, b) {
    const R = 6371008.8, p = Math.PI / 180, dy = (b[1] - a[1]) * p, dx = (b[0] - a[0]) * p * Math.cos((a[1] + b[1]) * p / 2);
    return R * Math.hypot(dx, dy);
  }
  /* length (m) of every route from lines.json (the longest shape of the route), by route index */
  function routeLengths(lines, n) {
    const L = new Float64Array(n);
    for (const f of lines.features || []) {
      const c = f.geometry.coordinates; let s = 0;
      for (let i = 1; i < c.length; i++) s += haversine(c[i - 1], c[i]);
      if (s > L[f.properties.r]) L[f.properties.r] = s;
    }
    return L;
  }
  /* vehicles needed by a route at headway h (min): its round trip time over the headway. v: km/h, length: m */
  const vehicles = (length, v, h) => (isFinite(h) && h > 0 && v > 0 ? (2 * length / 1000 / v * 60 * (1 + LAYOVER)) / h : 0);

  /* the cost of a set of headway factors: routes [{mode, length, v, h}] (h = base headway), factor[r] multiplies the headway (< 1 = more frequent).
   * Returns {vehicles:[bus,tram,rail], cost, byMode:[...]} for the CHANGE (negative vehicles = freed, valued at the price: sold at the price) */
  function cost(routes, factor, cc) {
    const veh = [0, 0, 0];
    routes.forEach((r, i) => { const f = factor[i] == null ? 1 : factor[i]; if (f !== 1) veh[r.mode] += vehicles(r.length, r.v, r.h * f) - vehicles(r.length, r.v, r.h); });
    const byMode = veh.map((x, m) => x * price(cc, m));
    return { vehicles: veh, byMode, cost: byMode[0] + byMode[1] + byMode[2] };
  }

  /* the 4 groups of the goal: values of one column cut at the quartiles of the cells (log for a column of positive values spanning over a decade),
   * the thresholds rounded to 2 significant digits. Returns {edges:[3], group:Uint8Array, log} */
  function groups(values, positive) {
    const v = Array.from(values).filter(Number.isFinite).sort((a, b) => a - b);
    const q = (p) => v[Math.min(v.length - 1, Math.floor(p * v.length))];
    const log = !!positive && v.length > 0 && v[0] > 0 && q(0.99) / v[0] > 10;
    const r2 = (x) => +x.toPrecision(2);
    const edges = [q(0.25), q(0.5), q(0.75)].map(r2);
    const g = new Uint8Array(values.length);
    for (let i = 0; i < values.length; i++) { const x = values[i]; g[i] = !Number.isFinite(x) ? 0 : x < edges[0] ? 0 : x < edges[1] ? 1 : x < edges[2] ? 2 : 3; }
    return { edges, group: g, log };
  }

  /* The goal search. Greedy on the cost: every step raises the frequency of the route with the best (cells brought nearer their goal) per cost, by STEP_X,
   * until all cells reach it or no route can help (frequency x MAX_FREQ_X is the limit).
   *   ctx.routes  [{mode, length, v, h}]
   *   ctx.cells   {goal: Float32Array (the minimum score of each cell, 0 = none)}
   *   ctx.score(factor) -> Float32Array of the cells' scores with those headway factors (the map's own scoring through ScoreEdit)
   *   ctx.touch(r) -> indices of the cells a route can change (its stations' cells)
   * Returns {factor, met, unreachable, cost, steps} */
  async function solveGoal(ctx, cc, opt = {}) {
    const n = ctx.routes.length, factor = new Float64Array(n).fill(1), lo = 1 / (opt.maxX || MAX_FREQ_X), step = 1 / (opt.stepX || STEP_X);
    const G = ctx.cells.goal;
    let s = ctx.score(factor), steps = 0;
    const deficit = (sc, idx) => { let d = 0; for (let i = 0; i < idx.length; i++) { const c = idx[i], x = G[c] - sc[c]; if (x > 0) d += x; } return d; };
    const total = (sc) => { let d = 0; for (let i = 0; i < sc.length; i++) { const x = G[i] - sc[i]; if (x > 0) d += x; } return d; };
    const cellsOf = ctx.routes.map((_, r) => ctx.touch(r));
    const t0 = Date.now(); let timedOut = false; const def0 = total(s); let lastY = Date.now();   // the share of the starting deficit removed is the search's progress
    /* lazy greedy: the efficiency (deficit removed per cost) of a route only falls as others are raised, so the last one worked out is an upper bound. The route with the best bound is worked
       out again against the current state; when it is still the best against the next bound it is taken, otherwise its bound is lowered. Most steps rescore one or two routes, not all of them. */
    const bound = new Float64Array(n).fill(Infinity);
    let curCost = cost(ctx.routes, factor, cc).cost;
    const evalRoute = (r) => {
      const idx = cellsOf[r];
      if (!idx.length || factor[r] <= lo + 1e-9) return null;
      const d0 = deficit(s, idx); if (!(d0 > 0)) return null;
      const f2 = factor.slice(); f2[r] = Math.max(lo, factor[r] * step);
      const s2 = ctx.score(f2, r), gain = d0 - deficit(s2, idx);
      if (!(gain > 0)) return null;
      const dc = cost(ctx.routes, f2, cc).cost - curCost;
      return { eff: gain / Math.max(dc, 1), f: f2[r], s: s2, cost: curCost + dc };
    };
    for (; steps < (opt.maxSteps || 400); steps++) {
      if (opt.maxMs && Date.now() - t0 > opt.maxMs) { timedOut = true; break; }   // the page's time budget: the best found so far
      if (opt.onStep) opt.onStep(steps);
      if (Date.now() - lastY > 80) { await new Promise((r) => setTimeout(r, 0)); lastY = Date.now(); }   // the page gets a turn (the progress bar moves)
      const tt = total(s); if (opt.onProgress) opt.onProgress(def0 > 0 ? Math.min(1, Math.max(1 - tt / def0, opt.maxMs ? (Date.now() - t0) / opt.maxMs : 0)) : 1);   // the deficit closed or the share of the time budget used, whichever is further
      if (tt <= 0) break;
      let pick = null, pr = -1;
      for (;;) {
        let r = -1, bb = 0;
        for (let i = 0; i < n; i++) if (bound[i] > bb) { bb = bound[i]; r = i; }
        if (r < 0) break;
        const ev = evalRoute(r);
        if (!ev) { bound[r] = 0; continue; }
        bound[r] = ev.eff;
        let nxt = 0; for (let i = 0; i < n; i++) if (i !== r && bound[i] > nxt) nxt = bound[i];
        if (ev.eff >= nxt) { pick = ev; pr = r; break; }
      }
      if (!pick) break;
      factor[pr] = pick.f; s = pick.s; curCost = pick.cost;
      for (let i = 0; i < n; i++) if (bound[i] === 0 && factor[i] > lo + 1e-9) { /* a route without a gain stays out: a later step cannot give it one */ }
    }
    const unreachable = []; for (let i = 0; i < s.length; i++) if (G[i] > 0 && s[i] < G[i] - 1e-6) unreachable.push(i);
    const shortfall = Float32Array.from(s, (x, i) => Math.max(0, G[i] - x));   // how far each out-of-reach cell stays below its goal
    return { factor, score: s, unreachable, shortfall, cost: cost(ctx.routes, factor, cc), steps, timedOut };
  }


  /* a share column (0-1) times the population of each cell is a count: every column of the picker is then a count */
  const asCounts = (share, pop) => Float64Array.from(share, (s, i) => (Number.isFinite(s) ? s * pop[i] : 0));

  /* the transit share of a cell at score s (the map's 0-1 value) by the line of its place {slope, base} and the shift `offset` of its density and census: the steps of scoring/share_link.py */
  function shareAt(s, link, offset = 0) {
    const p = Math.min(1, (link.base || 0) + link.slope * Math.max(0, s));
    const o = p * Math.exp(offset); return o / (1 - p + o);
  }
  /* the score (0-1) a transit share needs: 0 when the place's base already gives p, Infinity when even a score of 1 would not reach it */
  function scoreForShare(p, link, offset = 0) {
    const o = p * Math.exp(-offset), q = o / (1 - p + o), s = (q - (link.base || 0)) / link.slope;
    return s <= 0 ? 0 : s <= 1 ? s : Infinity;
  }
  /* goals of a share scenario: targets[g] = share wanted in group g -> a minimum score per cell, for solveGoal (Infinity cells are left to the search to
   * report as out of reach: set to the map's top value) */
  function shareGoals(group, targets, link, offsets) {
    const g = new Float32Array(group.length);
    for (let i = 0; i < g.length; i++) {
      const t = targets[group[i]];
      if (!(t > 0)) continue;
      const v = scoreForShare(t, link, offsets ? offsets[i] : 0);
      g[i] = isFinite(v) ? v : 1;   // beyond the map's cap: the goal is the cap, and the search gets as near as it can
    }
    return g;
  }

  function wmedian(x, w) {
    const o = Array.from(x.keys()).filter((i) => w[i] > 0 && Number.isFinite(x[i])).sort((a, b) => x[a] - x[b]);
    let tot = 0; for (const i of o) tot += w[i];
    let c = 0; for (const i of o) { c += w[i]; if (c >= tot / 2) return x[i]; }
    return 0;
  }
  /* The equality search: raise route frequencies (greedy on the cost, STEP_X at a time, never beyond MAX_FREQ_X) until the weighted median score of the
   * people counted in ctx.count equals the median of everyone (ctx.pop), the latter taken at the start. ctx.score(f), ctx.touch(r) as in solveGoal. */
  function solveEquality(ctx, cc, opt = {}) {
    const n = ctx.routes.length, factor = new Float64Array(n).fill(1), lo = 1 / (opt.maxX || MAX_FREQ_X), step = 1 / (opt.stepX || STEP_X);
    let s = ctx.score(factor);
    const target = wmedian(s, ctx.pop), cellsOf = ctx.routes.map((_, r) => ctx.touch(r));
    const above = (sc, idx) => { let a = 0; for (const c of idx) if (sc[c] >= target) a += ctx.count[c]; return a; };
    let tot = 0; for (let i = 0; i < ctx.count.length; i++) tot += ctx.count[i];
    const all = Array.from({ length: s.length }, (_, i) => i);
    let steps = 0; const t0 = Date.now(); let timedOut = false;
    for (; steps < (opt.maxSteps || 400) && above(s, all) < tot / 2; steps++) {
      if (opt.maxMs && Date.now() - t0 > opt.maxMs) { timedOut = true; break; }
      if (opt.onStep) opt.onStep(steps);
      let best = -1, bestEff = 0, keep = null;
      const c0 = cost(ctx.routes, factor, cc).cost;
      for (let r = 0; r < n; r++) {
        if (factor[r] <= lo + 1e-9) continue;
        const idx = cellsOf[r]; if (!idx.length) continue;
        const f2 = factor.slice(); f2[r] = Math.max(lo, factor[r] * step);
        const s2 = ctx.score(f2, r), gain = above(s2, idx) - above(s, idx);
        const eff = gain / Math.max(cost(ctx.routes, f2, cc).cost - c0, 1);
        if (gain > 0 && eff > bestEff) { best = r; bestEff = eff; keep = { f: f2[r], s: s2 }; }
      }
      if (best < 0) break;
      factor[best] = keep.f; s = keep.s;
    }
    const reached = above(s, all) >= tot / 2;
    return { factor, score: s, target, medianGroup: wmedian(s, ctx.count), reached, cost: cost(ctx.routes, factor, cc), steps, timedOut };
  }


  /* ---- the scenario record and the comparison -------------------------------------------------------------------------------------------------
   * record(kind, name, routes, factor, score, cc): everything a run leaves: the headway factor of every route, the score of every cell, the vehicles
   * and the investment (USD) of the change. The comparison reads only records. */
  function record(kind, name, routes, factor, score, cc, extra) {
    const c = cost(routes, factor, cc);
    return Object.assign({ kind, name, factor: Float64Array.from(factor), score: Float32Array.from(score), vehicles: c.vehicles, investment: c.cost }, extra || {});
  }
  /* rows of the comparison: places = [{name, cells:[cell indices]}]; pop[c] = people of cell c. Per scenario and place: investment per person (the
   * investment of the scenario's routes whose stations are in the place, divided by the TOTAL people of the place) and the people-weighted mean score.
   * routePlace[r] = the place indices a route serves (its investment is split over them by the cells it touches: `share[r][place]`, summing to 1). */
  function compare(records, places, pop, routes, share, cc) {
    const tot = places.map((pl) => { let t = 0; for (const c of pl.cells) t += pop[c]; return t; });
    return places.map((pl, k) => {
      const row = { name: pl.name, population: tot[k], scenarios: {} };
      for (const r of records) {
        let inv = 0;
        for (let i = 0; i < routes.length; i++) {
          const f = r.factor[i]; if (f === 1 || !share[i] || !share[i][k]) continue;
          const one = new Array(routes.length).fill(1); one[i] = f;
          inv += cost([routes[i]], [f], cc).cost * share[i][k];
        }
        let sw = 0; for (const c of pl.cells) sw += pop[c] * r.score[c];
        row.scenarios[r.name] = { investmentPerPerson: tot[k] > 0 ? inv / tot[k] : 0, level: tot[k] > 0 ? sw / tot[k] : 0 };
      }
      return row;
    });
  }

  const api = { record, compare, LEVELS, snap, MAX_HEADWAY_X, asCounts, shareAt, scoreForShare, shareGoals, wmedian, solveEquality, COSTS, LAYOVER, MAX_FREQ_X, setCosts, price, routeLengths, vehicles, cost, groups, solveGoal };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.ScoreScenarios = api;
})(typeof self !== 'undefined' ? self : this);
