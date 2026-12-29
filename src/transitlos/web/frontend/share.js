/* Level of service -> transit share of a city under any curves: the same steps as scoring/share_fit.py, with what the fit found.
 * City c = {unit (cell -> area), pop (people of a cell), obs, weight (areas), near: [first pair of every area, areas around it], around: what the service around counts, base: part of the mean share without service, moved: {model: log-odds of every area}}.
 * ScoreShare.relate(S, c, model) -> {slope, base, pred, r2}; .shifts(S, c, line) -> the log-odds that take the plain line to pred; .shares(S, c, line, shifts); .levels(S, c) -> R2 of the three models. */
(function (root) {
  function neighbours(lon, lat, KM) {
    const n = lon.length, first = new Int32Array(n + 1), at = []; let mid = 0; for (const v of lat) mid += v / n;
    const kx = Math.cos(mid * Math.PI / 180) * 111.3, x = Float64Array.from(lon, (v) => v * kx), y = Float64Array.from(lat, (v) => v * 111.3);
    for (let i = 0; i < n; i++) { for (let j = 0; j < n; j++) { const a = x[i] - x[j], b = y[i] - y[j]; if (a * a + b * b <= KM * KM) at.push(j); } first[i + 1] = at.length; }
    return [first, Int32Array.from(at)];
  }
  function mean(c, v) {
    const nu = c.obs.length, a = new Float64Array(nu), b = new Float64Array(nu);
    for (let i = 0; i < v.length; i++) { const u = c.unit[i]; a[u] += c.pop[i] * v[i]; b[u] += c.pop[i]; }
    for (let u = 0; u < nu; u++) a[u] /= Math.max(b[u], 1e-12);
    return [a, b];
  }
  const dot = (a, b) => { let s = 0; for (let i = 0; i < a.length; i++) s += a[i] * b[i]; return s; };
  function r2(pred, obs, w) {
    let sw = 0, m = 0, a = 0, b = 0;
    for (let i = 0; i < obs.length; i++) { sw += w[i]; m += w[i] * obs[i]; }
    m /= sw;
    for (let i = 0; i < obs.length; i++) { a += w[i] * (obs[i] - pred[i]) * (obs[i] - pred[i]); b += w[i] * (obs[i] - m) * (obs[i] - m); }
    return 1 - a / Math.max(b, 1e-300);
  }
  function relate(S, c, model) {
    const nu = c.obs.length, sw = dot(c.weight, new Float64Array(nu).fill(1)), w = Float64Array.from(c.weight, (x) => x / sw), [own, people] = mean(c, S.map((s) => Math.max(0, s))), [first, at] = c.near;
    const add = new Float64Array(nu); for (let u = 0; u < nu; u++) { let a = 0, b = 0; for (let k = first[u]; k < first[u + 1]; k++) { const j = at[k]; a += people[j] * own[j]; b += people[j]; } add[u] = c.around * a / Math.max(b, 1e-12); }
    const us = own.map((v, u) => v + add[u]), m = Math.max(dot(w, us), 1e-9), y0 = dot(w, c.obs), dx = us.map((v) => v - m), wx = w.map((v, u) => v * dx[u]), v2 = dot(wx, dx), slope = y0 / m * (1 - c.base), base = y0 * c.base;
    const rest = (q) => { const l = dot(w, q), t = dot(wx, q) / (v2 + 1e-6); return q.map((v, u) => v - l - t * dx[u]); };
    const q = (c.moved || {})[model], odds = q ? rest(Float64Array.from(q)).map((v) => Math.exp(Math.max(-4, Math.min(4, v)))) : null, p = new Float64Array(S.length);
    for (let i = 0; i < S.length; i++) { const u = c.unit[i]; let v = Math.min(1, Math.max(1e-6, base + slope * (Math.max(0, S[i]) + add[u]))); if (odds) { const o = v * odds[u]; v = o / (1 - v + o); } p[i] = v; }
    const mu = mean(c, p)[0]; let a0 = 0, a1 = 0, a2 = 0; for (let u = 0; u < nu; u++) { const z = w[u] * mu[u]; a0 += z; a1 += z * dx[u]; a2 += z * dx[u] * dx[u]; }
    const r0 = y0 - a0, r1 = slope * v2 - a1, det = a0 * a2 - a1 * a1 + 1e-9, level = (r0 * a2 - r1 * a1) / det, tilt = (a0 * r1 - a1 * r0) / det;
    const pred = mu.map((v, u) => Math.min(1, Math.max(0, v * Math.max(0, 1 + level + tilt * dx[u]))));
    return { slope: slope * (1 + c.around), base, pred, r2: r2(pred, c.obs, c.weight) };
  }
  const plain = (S, line) => Float64Array.from(S, (s) => Math.min(1, line.base + line.slope * Math.max(0, s)));
  function shifted(p, c, off) { const e = off.map(Math.exp); return mean(c, p.map((v, i) => { const o = v * e[c.unit[i]]; return o / (1 - v + o); }))[0]; }
  function shifts(S, c, line) {
    const p = plain(S, line), nu = c.obs.length, lo = new Float64Array(nu).fill(-6), hi = new Float64Array(nu).fill(6), some = mean(c, p)[0];
    for (let it = 0; it < 30; it++) { const mid = lo.map((v, u) => (v + hi[u]) / 2), y = shifted(p, c, mid); for (let u = 0; u < nu; u++) if (y[u] < line.pred[u]) lo[u] = mid[u]; else hi[u] = mid[u]; }
    return lo.map((v, u) => (some[u] > 1e-6 ? (v + hi[u]) / 2 : 0));
  }
  const shares = (S, c, line, off) => shifted(plain(S, line), c, off);
  function levels(S, c) { const f = (m) => (m === 'los' || (c.moved && c.moved[m]) ? relate(S, c, m).r2 : null); return { los: f('los'), density: f('density'), census: f('census') }; }
  root.ScoreShare = { neighbours, relate, shifts, shares, levels, r2 };
})(typeof window !== 'undefined' ? window : globalThis);
