/* The correlation tab for a scoring or scenario that has no precomputed result (a Custom score, a scenario, the map editor's edits): the same quantities as transitlos.stats.correlation
   (held-out gain of each census variable beyond a curve of density, its slope against density's, R2 of density alone and with the top five), computed here from the stats cells and the
   level of service on show. The held-out folds are whole spatial groups (H3 parents), the curves cubic splines at quantile knots, ridge least squares with population weights.
   A country's provinces are each compared only with themselves (`province` of the table), as in the build.
   Variables whose value comes in part from coarse polygons are left out (the Python result reads them only where the source is detailed; the labels are not in the page).
   The local (geographically weighted) reading is not computed here: those columns show their one effect for the whole area. */
(function () {
  const MAX_ROWS = 60000, MIN_ROWS = 120, MIN_GROUPS = 8, GOOD_GROUPS = 120;

  /* the numeric part (no page objects): it runs in a Web Worker built from this function's source, or here when workers are not available */
  function LIB() {
  const REL = 1e-3, ALPHA = 1e-3, FOLDS = 5;
  /* cubic B-spline basis at quantile knots with constant extrapolation, last column dropped (scikit-learn SplineTransformer(n_knots, degree=3, include_bias=False)); -> rows of n_knots + 1 */
  function spline(x, nk) {
    const n = x.length, srt = Float64Array.from(x).sort(), kn = [];
    for (let i = 0; i < nk; i++) { const q = i / (nk - 1) * (n - 1), lo = Math.floor(q), f = q - lo; kn.push(srt[lo] * (1 - f) + srt[Math.min(n - 1, lo + 1)] * f); }
    const d0 = kn[1] - kn[0], d1 = kn[nk - 1] - kn[nk - 2];
    const t = [kn[0] - 3 * d0, kn[0] - 2 * d0, kn[0] - d0, ...kn, kn[nk - 1] + d1, kn[nk - 1] + 2 * d1, kn[nk - 1] + 3 * d1];   // nk + 6 knots -> nk + 2 splines
    const out = new Float64Array(n * (nk + 1)), N = new Float64Array(4);
    for (let r = 0; r < n; r++) {
      const v = Math.min(kn[nk - 1], Math.max(kn[0], x[r]));
      let i = 3; while (i < nk + 1 && v >= t[i + 1]) i++;   // t[i] <= v < t[i+1] (tied knots: the zero-width intervals are skipped), the last interval closed
      while (i > 3 && t[i] === t[i + 1]) i--;   // a tied last knot: the last interval of positive width
      N[0] = 1; const L = [0, 0, 0, 0], R = [0, 0, 0, 0];
      for (let j = 1; j <= 3; j++) {
        L[j] = v - t[i + 1 - j]; R[j] = t[i + j] - v; let saved = 0;
        for (let k = 0; k < j; k++) { const tmp = N[k] / (R[k + 1] + L[j - k]); N[k] = saved + R[k + 1] * tmp; saved = L[j - k] * tmp; }
        N[j] = saved;
      }
      for (let k = 0; k < 4; k++) { const col = i - 3 + k; if (col <= nk) out[r * (nk + 1) + col] = N[k]; }   // the last of the nk + 2 splines is dropped
    }
    return { m: out, p: nk + 1 };
  }
  const hcat = (...bs) => { const n = bs[0].m.length / bs[0].p, p = bs.reduce((a, b) => a + b.p, 0), m = new Float64Array(n * p); let o = 0; for (const b of bs) { for (let r = 0; r < n; r++) for (let c = 0; c < b.p; c++) m[r * p + o + c] = b.m[r * b.p + c]; o += b.p; } return { m, p }; };
  const rowsOf = (B, ix) => { const m = new Float64Array(ix.length * B.p); for (let a = 0; a < ix.length; a++) m.set(B.m.subarray(ix[a] * B.p, (ix[a] + 1) * B.p), a * B.p); return { m, p: B.p }; };

  /* weighted ridge with an intercept on the rows `tr`; the prediction for the rows `te` */
  function fitPredict(B, y, w, tr, te) {
    const p = B.p + 1, G = new Float64Array(p * p), r = new Float64Array(p), z = new Float64Array(p);
    for (let a = 0; a < tr.length; a++) {
      const i = tr[a], wi = w[i], o = i * B.p; z[0] = 1; for (let c = 0; c < B.p; c++) z[c + 1] = B.m[o + c];
      for (let c = 0; c < p; c++) { const wz = wi * z[c]; r[c] += wz * y[i]; for (let d = c; d < p; d++) G[c * p + d] += wz * z[d]; }
    }
    for (let c = 0; c < p; c++) { for (let d = 0; d < c; d++) G[c * p + d] = G[d * p + c]; if (c) G[c * p + c] += ALPHA * (1 + G[c * p + c] * REL); }   // a small ridge relative to each column's scale: columns with almost no weight in the training groups stay near 0
    const beta = solve(G, r, p), pred = new Float64Array(te.length);
    let lo = Infinity, hi = -Infinity; for (let a = 0; a < tr.length; a++) { const v = y[tr[a]]; if (v < lo) lo = v; if (v > hi) hi = v; }   // a held-out group beyond the density the fit has seen cannot be predicted outside the scores it has seen
    for (let a = 0; a < te.length; a++) { const o = te[a] * B.p; let s = beta[0]; for (let c = 0; c < B.p; c++) s += beta[c + 1] * B.m[o + c]; pred[a] = s < lo ? lo : s > hi ? hi : s; }
    return { pred, beta };
  }
  function solve(A, b, n) {   // Cholesky (the Gram matrix is positive definite with the ridge); falls back to a tiny extra ridge
    for (let tries = 0; tries < 4; tries++) {
      const L = new Float64Array(n * n); let ok = true;
      for (let i = 0; i < n && ok; i++) for (let j = 0; j <= i; j++) {
        let s = A[i * n + j]; for (let k = 0; k < j; k++) s -= L[i * n + k] * L[j * n + k];
        if (i === j) { if (s <= 1e-12) { ok = false; break; } L[i * n + i] = Math.sqrt(s); } else L[i * n + j] = s / L[j * n + j];
      }
      if (ok) {
        const y = new Float64Array(n), x = new Float64Array(n);
        for (let i = 0; i < n; i++) { let s = b[i]; for (let k = 0; k < i; k++) s -= L[i * n + k] * y[k]; y[i] = s / L[i * n + i]; }
        for (let i = n - 1; i >= 0; i--) { let s = y[i]; for (let k = i + 1; k < n; k++) s -= L[k * n + i] * x[k]; x[i] = s / L[i * n + i]; }
        return x;
      }
      for (let i = 1; i < n; i++) A[i * n + i] += Math.pow(10, tries - 6);
    }
    return new Float64Array(n);
  }
  /* held-out weighted R2 of B on whole groups (folds filled biggest group first into the lightest fold, as scikit-learn's GroupKFold) */
  function heldout(B, y, w, folds, rows) {
    let sw = 0, sy = 0, num = 0, den = 0;
    const pr = new Float64Array(y.length);
    for (const te of folds) { const tr = []; for (const f of folds) if (f !== te) for (const i of f) tr.push(i); const o = fitPredict(B, y, w, tr, te).pred; te.forEach((i, a) => { pr[i] = o[a]; }); }
    for (const i of rows) { sw += w[i]; sy += w[i] * y[i]; }
    const m = sy / sw; for (const i of rows) { num += w[i] * (y[i] - pr[i]) ** 2; den += w[i] * (y[i] - m) ** 2; }
    return den > 0 ? 1 - num / den : 0;
  }
  function makeFolds(rows, g) {
    const cnt = new Map(); for (const i of rows) cnt.set(g[i], (cnt.get(g[i]) || 0) + 1);
    const first = new Map(); rows.forEach((i, a) => { if (!first.has(g[i])) first.set(g[i], a); });
    const order = [...cnt.entries()].sort((a, b) => b[1] - a[1] || first.get(b[0]) - first.get(a[0])),   // ties: the later group first (a stable ascending sort, reversed)
      load = new Array(FOLDS).fill(0), of = new Map();
    for (const [k, c] of order) { let b = 0; for (let f = 1; f < FOLDS; f++) if (load[f] < load[b]) b = f; load[b] += c; of.set(k, b); }
    const folds = Array.from({ length: FOLDS }, () => []); for (const i of rows) folds[of.get(g[i])].push(i);
    return folds.filter((f) => f.length);
  }
  const yieldNow = () => new Promise((r) => setTimeout(r, 0));

  /* inp: y, w, g (spatial block of each row), ld (log density), vars [{name, x (NaN where missing), cover, cover_ok, res_known}], eqField */
  async function core(inp, cancelled, report) {
    const { w, g, pl } = inp, n = inp.y.length;
    // each place (`pl`: its number for each row) is compared only with itself: its means are taken out of every column
    const within = (m, p) => {
      if (!pl) return m; const k = pl.reduce((a, b) => Math.max(a, b), 0) + 1, s = new Float64Array(k * p), t = new Float64Array(k), o = new Float64Array(m.length);
      for (let a = 0; a < n; a++) { t[pl[a]] += w[a]; for (let c = 0; c < p; c++) s[pl[a] * p + c] += w[a] * m[a * p + c]; }
      for (let a = 0; a < n; a++) for (let c = 0; c < p; c++) o[a * p + c] = m[a * p + c] - s[pl[a] * p + c] / t[pl[a]];
      return o;
    };
    const curve = (x, k) => { const B = spline(x, k); return { m: within(B.m, B.p), p: B.p }; };
    const y = within(inp.y, 1), ld = within(inp.ld, 1), idx = Array.from({ length: n }, (_, a) => a);
    const folds = makeFolds(idx, g);
    const base = curve(inp.ld, 6), r2b = heldout(base, y, w, folds, idx);
    // reference slope: points of level of service per standard deviation of log density (no controls)
    const wmean = (v) => { let s = 0, t = 0; for (let a = 0; a < n; a++) { s += w[a] * v[a]; t += w[a]; } return s / t; };
    const zscore = (v) => { const m = wmean(v); let s = 0, t = 0; for (let a = 0; a < n; a++) { s += w[a] * (v[a] - m) ** 2; t += w[a]; } const sdv = Math.sqrt(s / t) || 1, z = new Float64Array(n); for (let a = 0; a < n; a++) z[a] = (v[a] - m) / sdv; return z; };
    const slope = (z, yy) => { let a1 = 0, a2 = 0; for (let a = 0; a < n; a++) { a1 += w[a] * z[a] * yy[a]; a2 += w[a] * z[a] * z[a]; } return a2 > 0 ? a1 / a2 : 0; };
    const my = wmean(y), yc = Float64Array.from(y, (v) => v - my), ref = slope(zscore(ld), yc);
    // controls projected out of the level of service once (Frisch-Waugh); per variable only its own column is projected
    const all = idx, fullFit = (col) => { const B = { m: base.m, p: base.p }, o = fitPredict(B, col, w, all, all); return Float64Array.from(col, (v, a) => v - o.pred[a]); };
    const yr = fullFit(y);
    const out = [], cols = [];
    for (let k = 0; k < inp.vars.length; k++) {
      if (cancelled && cancelled()) return null;
      const m = inp.vars[k], x = m.x; let fin = 0, sw = 0, sx = 0;
      for (let a = 0; a < n; a++) { const t = x[a]; if (isFinite(t)) { fin++; sw += w[a]; sx += w[a] * t; } }
      if (fin / n < 0.7) continue;
      const mx = sx / sw; for (let a = 0; a < n; a++) if (!isFinite(x[a])) x[a] = mx;
      const z = zscore(within(x, 1)); let ok = false; for (let a = 1; a < n; a++) if (z[a] !== z[0]) { ok = true; break; } if (!ok) continue;
      const xs = curve(x, 4), gain = (heldout(hcat(base, xs), y, w, folds, idx) - r2b) / (m.gain_factor || 1);
      const zr = fullFit(z), sl = slope(zr, yr) / (m.factor || 1);   // slope of the level of service on the standardised variable at the same density
      out.push({ name: m.name, gain, slope: sl, influence: ref ? sl / ref : NaN, n, cover: m.cover, cover_ok: m.cover_ok, res_known: m.res_known, ...(m.factor ? { factor: m.factor, gain_factor: m.gain_factor } : {}) });
      cols.push([m.name, xs]);
      if (report) report((k + 1) / inp.vars.length);
      if (k % 4 === 3) await yieldNow();
    }
    if (!out.length) return null;
    out.sort((a, b) => b.gain - a.gain);
    const top = out.filter((r) => !r.factor).slice(0, 5).map((r) => cols.find((c) => c[0] === r.name)[1]);
    const r2top = top.length ? Math.max(r2b, heldout(hcat(base, ...top), y, w, folds, idx)) : r2b;
    return { n, r2_density: r2b, r2_top: r2top, reference_slope: ref, variables: out };
  }
  return { core };
  }
  const lib = LIB(), blockCache = new WeakMap();
  let worker = null, wid = 0;
  /* the numeric part in the worker: a newer request ends the older one (the worker is stopped and made again), nothing reaches the page's thread but the arrays going in and the result coming out */
  function inWorker(inp, cancelled, onP) {
    if (typeof Worker === 'undefined' || typeof Blob === 'undefined') return undefined;
    try {
      if (!worker) worker = new Worker(URL.createObjectURL(new Blob(['const L=(' + LIB.toString() + ')();onmessage=async(e)=>{const r=await L.core(e.data,null,(p)=>postMessage({__p:p}));postMessage(r);};'], { type: 'text/javascript' })));
    } catch (e) { worker = null; return undefined; }
    const wk = worker;
    return new Promise((res) => {
      const stop = () => { clearInterval(iv); wk.onmessage = null; wk.onerror = null; };
      const iv = setInterval(() => { if (cancelled()) { stop(); wk.terminate(); if (worker === wk) worker = null; res(null); } }, 80);
      wk.onmessage = (e) => { if (e.data && e.data.__p !== undefined) { if (onP) onP(e.data.__p); return; } stop(); res(e.data); };
      wk.onerror = () => { stop(); wk.terminate(); if (worker === wk) worker = null; res(undefined); };   // undefined: the worker failed, compute here
      wk.postMessage(inp);   // copied, not moved: the page keeps its arrays for the case that the worker fails
    });
  }
  const DENSITY = 'population_per_km2_buffer_3km';   // what the correlations hold constant (stats_payload.py)
  /* the user-set limit of variables: the ones with the largest stored gain are tried, the rest are left out (default 100, 0 = all) */
  const maxCols = () => { let v = window.__scoreCorMaxCols; if (v == null) { try { v = localStorage.getItem('scoreCorMaxCols'); } catch (e) { /* no storage */ } } v = v == null || v === '' ? 100 : +v; return isFinite(v) ? v : 100; };


  /* `own`: the data of another place (a compared place under the Custom scoring): its cells' spatial blocks come in `own.__blocks` (the pack already holds them) */
  async function compute(area, d0, cancelled, own, onP) {
    const sd = own || window.__statsData[area], eq = sd.equity_curve, dens = sd[DENSITY] || (eq && eq.field && sd[eq.field]);
    if (!dens || !d0 || !d0.variables || !(Array.isArray(sd.h3_cell) || sd.__blocks) || !sd.population || !sd.level_of_service) return null;
    const cells = sd.h3_cell || sd.__blocks;
    let rows = []; for (let i = 0; i < cells.length; i++) if (isFinite(sd.level_of_service[i]) && dens[i] > 0 && sd.population[i] > 0) rows.push(i);   // the cells the correlation uses
    if (!rows.length) return null;
    /* spatial blocks of those cells (as transitlos.stats.correlation.spatial_groups): the parent at the coarsest resolution (4 up) that gives at least GOOD_GROUPS blocks, the largest holding at most 30 % of the cells;
       a small area without one takes the resolution with the most blocks (at least MIN_GROUPS) */
    let gk = null;
    if (sd.__blocks) gk = sd.__blocks;   // another place: its blocks come with its data
    else if (blockCache.has(sd) && blockCache.get(sd).n === rows.length && blockCache.get(sd).first === rows[0]) gk = blockCache.get(sd).gk;   // the same cells as the last time: the blocks do not depend on the scoring
    else {
      const r0 = window.h3.getResolution(cells[rows[0]]);
      for (let r = Math.min(4, r0); r < r0; r++) {
        const par = new Array(cells.length).fill(''), cnt = new Map();
        for (const i of rows) { par[i] = cells[i] === undefined ? '' : window.h3.cellToParent(cells[i], r); cnt.set(par[i], (cnt.get(par[i]) || 0) + 1); }
        if (cnt.size < MIN_GROUPS) continue;
        const top = Math.max(...cnt.values()) / rows.length;
        gk = par; if (cnt.size >= GOOD_GROUPS && top <= 0.3) break;
      }
    }
    if (gk && !sd.__blocks) blockCache.set(sd, { n: rows.length, first: rows[0], gk });
    if (!gk) return null;
    if (rows.length < MIN_ROWS) return null;
    if (rows.length > MAX_ROWS) { const step = rows.length / MAX_ROWS, pick = []; for (let a = 0; a < MAX_ROWS; a++) pick.push(rows[Math.floor(a * step)]); rows = pick; }
    const n = rows.length, y = new Float64Array(n), w = new Float64Array(n), g = new Array(n), ld = new Float64Array(n);
    rows.forEach((i, a) => { y[a] = sd.level_of_service[i]; w[a] = sd.population[i]; g[a] = gk[i]; ld[a] = Math.log(dens[i]); });
    const names = d0.variables.filter((v) => !/^predicted_|^level_of_service|_resolution$/.test(v.name)).filter((v) => !v.res_known || (v.cover_ok != null && v.cover != null && v.cover_ok >= v.cover - 0.02));
    // (above) a prediction made from the level of service would explain it by itself, and the resolution labels are not census data
    const lim = maxCols();
    if (lim > 0 && names.length > lim) names.sort((p, q) => (isFinite(q.gain) ? q.gain : -1) - (isFinite(p.gain) ? p.gain : -1)), names.length = lim;
    const vars = [];
    for (const m of names) {
      const v = sd[m.name]; if (!v) continue;
      const x = new Float64Array(n); for (let a = 0; a < n; a++) { const t = v[rows[a]]; x[a] = t != null && isFinite(t) ? t : NaN; }
      vars.push({ name: m.name, x, cover: m.cover, cover_ok: m.cover_ok, res_known: m.res_known, factor: m.factor, gain_factor: m.gain_factor });
    }
    const at = new Map(), of = sd.province, pl = of ? Int32Array.from(rows, (i) => { if (!at.has(of[i])) at.set(of[i], at.size); return at.get(of[i]); }) : null;
    const inp = { y, w, g, ld, vars, pl };
    let r = await inWorker(inp, cancelled, onP);   // null: stopped by a newer request; undefined: no worker
    if (r === undefined) r = await lib.core(inp, cancelled, onP);
    if (!r) return null;
    return Object.assign(r, { r2_top_local: null, min_resolution: null, columns: d0.columns, live: true });
  }


  /* score_tab.js: after a scoring that has no precomputed result, the correlation of every stats area is recomputed (the newest request wins) */
  let ver = 0, timer = 0; const base0 = new WeakMap(), cache = new Map(), L0 = (sd) => (sd.level_of_service ? sd.level_of_service.length : 0);
  window.__scoreCorLive = {
    compute,
    schedule: (areas) => {
      clearTimeout(timer); const my = ++ver; if (window.__scoreBusy) window.__scoreBusy.start('corr', 'Updating correlations');
      timer = setTimeout(async () => {
        let ai = -1;
        for (const area of areas) {
          ai++;
          const sd = (window.__statsData || {})[area]; if (!sd) continue;
          if (!base0.has(sd)) base0.set(sd, sd.correlation && sd.correlation.live ? null : sd.correlation);
          const d0 = base0.get(sd);   // the variables (and their coverage) of the map's own result
          if (!d0 || !d0.variables) continue;
          if (window.__corEnsure) { try { await window.__corEnsure(area, d0.variables.map((v) => v.name).concat(['population', 'level_of_service', DENSITY, ((sd.equity_curve || {}).field) || 'population'])); } catch (e) { /* columns missing */ } if (my !== ver) return; }
          /* the result of a level of service seen before (a slider moved back, a scenario switched back) comes from the cache */
          let fp = 0; { const L = sd.level_of_service, P = sd.population; for (let i = 0; i < L.length; i++) if (isFinite(L[i])) fp += L[i] * (1 + (i % 7)) + (P[i] || 0) * 1e-9 * L[i]; }
          const key = area + '|' + maxCols() + '|' + L0(sd) + '|' + fp.toFixed(6);
          let r = cache.get(key); if (r) cache.delete(key);
          if (!r) { try { r = await compute(area, d0, () => my !== ver, undefined, (p) => { if (window.__scoreBusy) window.__scoreBusy.progress('corr', (ai + p) / areas.length); }); } catch (e) { r = null; } }
          if (r) { cache.set(key, r); if (cache.size > 24) cache.delete(cache.keys().next().value); }
          if (my !== ver) return;
          if (r) { sd.correlation = r; try { if (window.__statsTab === 'correlation' && window.__renderActiveTab) window.__renderActiveTab(); } catch (e) { /* the panel is closed */ } }
        }
        if (window.__scoreBusy) window.__scoreBusy.done('corr');
      }, 350);
    },
  };
})();
