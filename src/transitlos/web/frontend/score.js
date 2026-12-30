/* Front-end scoring: the SAME definition as scoring/scoring.py (numpy) and search_core.c (C) -- parameters, curve SHAPES and aggregation -- so the map can
 * recompute scores after the user changes anything. `params` is the JSON of ScoreParams (see ScoreParams.to_json / the meta.json of an export):
 *   {mrc:[bus,tram,rail], v_anchor, v_bonus, v_n, h_sat, h_p, h_q, walk_speed, plateau_m, t0_base:[..3], k, p_shape, w_mode, w_speed, w_headway,
 *    agg:"nested"|"product"|"power_mean", agg_p, headway_curve|speed_curve|walk_curve: {kind:"default"|"table", lo, hi, scale:"lin"|"log", y:[...]}}
 * Typed arrays only; prepare() once per parameter change (precomputes tables/constants), then stopScores() over [S*P] and cellScores() over [nc*K].
 */
(function (root) {
  function prep(c) {
    if (!c || c.kind !== 'table') return null;
    const y = Float64Array.from(c.y), n = y.length, log = c.scale === 'log';
    const a = log ? Math.log(c.lo) : c.lo, b = log ? Math.log(c.hi) : c.hi;
    return { y, n, log, a, span: b - a };
  }
  function tab(t, x) {
    let pos = (t.log ? Math.log(x < 1e-300 ? 1e-300 : x) : x) - t.a;
    pos = pos / t.span * (t.n - 1);
    if (pos < 0) pos = 0; else if (pos > t.n - 1) pos = t.n - 1;
    let i = Math.floor(pos); if (i > t.n - 2) i = t.n - 2;
    const f = pos - i;
    return t.y[i] * (1 - f) + t.y[i + 1] * f;
  }
  /* the curves from a few named parameters (same formulas and grids as scoring/curve_specs.py): params.curve_specs = {headway|speed|walk: {kind, ref, ...}}
   * replaces that curve's table, so the Custom score can change a parameter and call prepare() again */
  const V_LOW = 5;   // km/h: slower services score as this speed, with every curve
  const GRID = { headway: [1, 1440, 'log', 256], speed: [0, 120, 'lin', 241], walk: [0, 6, 'lin', 241] };  /* walk: u = metres / 780 */
  function curveValue(name, sp, x) {
    if (sp.max && x > sp.max) return 0;
    const k = sp.kind, r = sp.ref;
    if (name === 'walk') {
      const z = Math.max(x - r, 0) / sp.scale;
      return k === 'exp' ? Math.exp(-z) : k === 'lomax' ? Math.pow(1 + z, -sp.b) : k === 'weibull' ? Math.exp(-Math.pow(z, sp.b)) : Math.exp(-z * z);
    }
    if (name === 'speed') {
      if (k === 'none') return 1;
      const v = Math.min(Math.max(x, V_LOW), sp.top || 100);
      const y = k === 'power' ? Math.pow(v / r, sp.b) : sp.floor + (1 - sp.floor) * v / r, q = sp.tail; if (!q) return y;
      let i = 1; while (i < q.x.length - 1 && x > q.x[i]) i++;   // a factor over speeds, log-log between its points
      const f = Math.max(0, Math.min(1, (Math.log(Math.max(x, V_LOW)) - Math.log(q.x[i - 1])) / (Math.log(q.x[i]) - Math.log(q.x[i - 1]))));
      return y * Math.exp(Math.log(q.y[i - 1]) + f * (Math.log(q.y[i]) - Math.log(q.y[i - 1])));
    }
    if (k === 'hill') return 1 / (1 + Math.pow(Math.max(x - r, 0) / sp.h0, sp.b));
    let lo = r, out = 1;
    for (let i = 0; i <= sp.edges.length; i++) {
      const hi = i < sp.edges.length ? sp.edges[i] : null;
      const top = hi === null ? x : Math.min(x, Math.max(hi, lo));
      out *= Math.pow(Math.max(top, lo) / lo, -sp.e[i]);
      if (hi !== null) lo = Math.max(hi, lo);
    }
    return out;
  }
  function curveTable(name, sp) {
    let g = GRID[name]; if (name === 'speed' && sp.hi) g = [g[0], sp.hi, g[2], Math.round((g[3] - 1) * sp.hi / g[1]) + 1];
    const n = g[3], y = new Array(n);
    for (let i = 0; i < n; i++) {
      const f = i / (n - 1), x = g[2] === 'log' ? Math.exp(Math.log(g[0]) + f * (Math.log(g[1]) - Math.log(g[0]))) : g[0] + f * (g[1] - g[0]);
      y[i] = curveValue(name, sp, name === 'walk' ? x * 780 : x);
    }
    return { kind: 'table', lo: g[0], hi: g[1], scale: g[2], y };
  }
  function withSpecs(p) {
    if (!p.curve_specs) return p;
    const q = Object.assign({}, p);
    for (const name of ['headway', 'speed', 'walk']) if (p.curve_specs[name]) q[name + '_curve'] = curveTable(name, p.curve_specs[name]);
    return q;
  }
  function prepare(p0) {
    const p = withSpecs(p0);
    const m = 1 + p.v_bonus, kk = p.v_anchor * Math.pow(m - 1, 1 / p.v_n);
    return {
      p, m, kn: Math.pow(kk, p.v_n), eps: p.h_p + p.h_q * Math.log(p.h_sat), wms: p.w_mode + p.w_speed,
      wsum: p.w_mode + p.w_speed + p.w_headway,
      th: prep(p.headway_curve), tv: prep(p.speed_curve), tw: prep(p.walk_curve),
      ws: p.walk_speed, tp: p.plateau_m / p.walk_speed / 60,
      cap: p.cap !== false, top: p.stop_top == null ? Infinity : p.stop_top,
      ot: p.out_transform && p.out_transform.kind === 'log1p' ? { eps: p.out_transform.eps, ref: p.out_transform.ref } : null,
    };
  }
  /* the optional last step on a cell value v (0-1): params.out_transform {kind:'log1p', eps, ref} shows min(1, log(1 + v/eps)/ref) (the city science score), which never passes 1 even where the stop scores do (a speed score above 1) */
  function outValue(S, v) {
    if (!S.ot) return v;
    const r = Math.log1p(v / S.ot.eps) / S.ot.ref;
    return r > 1 ? 1 : r;
  }
  function stopScores(S, mode, h, v, n, out) {
    const p = S.p;
    for (let i = 0; i < n; i++) {
      if (mode[i] < 0) { out[i] = 0; continue; }
      const mr = p.mrc[mode[i]];
      let sp;
      const vi = Math.max(v[i], V_LOW); if (S.tv) sp = tab(S.tv, vi); else { const vn = Math.pow(vi, p.v_n); sp = S.m * vn / (vn + S.kn); }
      let f;
      if (S.th) f = tab(S.th, h[i]);
      else if (h[i] <= p.h_sat) f = 1;
      else { const lr = Math.log(h[i] / p.h_sat); f = Math.exp(-S.eps * lr - (p.h_q / 2) * lr * lr); }
      if (mr <= 0 || sp <= 0 || f <= 0) { out[i] = 0; continue; }
      let r;
      if (p.agg === 'power_mean') {
        if (S.wsum <= 0) { out[i] = 0; continue; }
        const w0 = p.w_mode / S.wsum, w1 = p.w_speed / S.wsum, w2 = p.w_headway / S.wsum;
        r = p.agg_p === 0 ? Math.exp(w0 * Math.log(mr) + w1 * Math.log(sp) + w2 * Math.log(f))
                          : Math.pow(w0 * Math.pow(mr, p.agg_p) + w1 * Math.pow(sp, p.agg_p) + w2 * Math.pow(f, p.agg_p), 1 / p.agg_p);
      } else if (p.agg === 'product') {   // mode^wm * speed^ws * headway^wh
        r = Math.pow(mr, p.w_mode) * Math.pow(sp, p.w_speed) * Math.pow(f, p.w_headway);
      } else {
        const core = S.wms === 0 ? 1 : Math.pow(Math.pow(mr, p.w_mode) * Math.pow(sp, p.w_speed), 1 / S.wms);
        r = core * Math.pow(f, p.w_headway);
      }
      out[i] = Math.min(r > 1 && S.cap ? 1 : r, S.top);
    }
    return out;
  }
  /* the three components of one profile (mode, speed, headway), on the scale of stopScores */
  function stopParts(S, mode, h, v) {
    const p = S.p;
    const mr = mode < 0 ? 0 : p.mrc[mode];
    let sp;
    const vi = Math.max(v, V_LOW); if (S.tv) sp = tab(S.tv, vi); else { const vn = Math.pow(vi, p.v_n); sp = S.m * vn / (vn + S.kn); }
    let f;
    if (S.th) f = tab(S.th, h);
    else if (h <= p.h_sat) f = 1;
    else { const lr = Math.log(h / p.h_sat); f = Math.exp(-S.eps * lr - (p.h_q / 2) * lr * lr); }
    return { mode: mr, speed: sp, headway: f };
  }
  /* cell value 0-100 = max over its stations and their profiles of stop_score * walk decay. np[s] = profiles of station s. */
  function cellScores(S, cellStation, cellDist, nc, K, P, np, mode, ss, outLos, outSlot) {
    const p = S.p, t0 = p.t0_base, kq = p.k, pp = p.p_shape, tp = S.tp;
    for (let c = 0; c < nc; c++) {
      let best = 0, bs = -1;
      for (let k = 0; k < K; k++) {
        const s = cellStation[c * K + k];
        if (s < 0) continue;
        const t = cellDist[c * K + k] / S.ws / 60, base = s * P, cnt = np[s];
        for (let j = 0; j < cnt; j++) {
          const q = ss[base + j];
          let val = q;
          if (t > tp) {
            const u = (t - tp) / (t0[mode[base + j]] * (1 + kq * q));
            val = q * (S.tw ? tab(S.tw, u) : Math.pow(1 + u, -pp));
          }
          if (val > best) { best = val; bs = k; }
        }
      }
      outLos[c] = outValue(S, best) * 100; if (outSlot) outSlot[c] = bs;
    }
    return outLos;
  }
  /* cellScores on some cells only (Int32Array `cells`): the map editor rescores the cells of the stations it changed */
  function cellScoresAt(S, cellStation, cellDist, cells, K, P, np, mode, ss, outLos) {
    const p = S.p, t0 = p.t0_base, kq = p.k, pp = p.p_shape, tp = S.tp;
    for (let i = 0; i < cells.length; i++) {
      const c = cells[i];
      let best = 0;
      for (let k = 0; k < K; k++) {
        const s = cellStation[c * K + k];
        if (s < 0) continue;
        const t = cellDist[c * K + k] / S.ws / 60, base = s * P, cnt = np[s];
        for (let j = 0; j < cnt; j++) {
          const q = ss[base + j];
          let val = q;
          if (t > tp) {
            const u = (t - tp) / (t0[mode[base + j]] * (1 + kq * q));
            val = q * (S.tw ? tab(S.tw, u) : Math.pow(1 + u, -pp));
          }
          if (val > best) best = val;
        }
      }
      outLos[c] = outValue(S, best) * 100;
    }
    return outLos;
  }
  /* value (0-1) of one station profile of stop score q and mode `mode` at walking distance `dist` (m): the inner step of cellScores (the map
   * editor scores the cells of its new stations with it) */
  function walkValue(S, dist, mode, q) {
    const p = S.p, t = dist / S.ws / 60;
    if (t <= S.tp) return q;
    const u = (t - S.tp) / (p.t0_base[mode] * (1 + p.k * q));
    return q * (S.tw ? tab(S.tw, u) : Math.pow(1 + u, -p.p_shape));
  }
  /* Catchment: the sum of the census counts (counts[nc*ncol]) of the cells each station WINS (the station of the winning slot of the cell).
   * totals[S*ncol] and won[S] (number of cells won) are filled; cells without a station are not attributed. */
  function catchment(cellStation, slot, nc, K, counts, ncol, S, totals, won) {
    totals.fill(0); won.fill(0);
    for (let c = 0; c < nc; c++) {
      const sl = slot[c];
      if (sl < 0) continue;
      const s = cellStation[c * K + sl];
      won[s]++;
      for (let j = 0; j < ncol; j++) totals[s * ncol + j] += counts[c * ncol + j];
    }
  }
  root.Scoring = { curveTable, curveValue, prepare, stopScores, stopParts, cellScores, cellScoresAt, catchment, walkValue, outValue };
})(typeof window !== 'undefined' ? window : globalThis);
