/* How the observed transit share goes with the level of service inside groups of areas: the points of share that go with 10 more points of level of service (Transit share tab, under the graph of share_curves.js).
 * ShareResponse.slope(x, y, w, place) -> {value, half, n, places}: points per 10, half of the 90 % range, areas and places used. Every place with PLACE areas or more has its own slope, in which areas far off its line count
 * less (Huber); the slopes are then averaged with the difference between places in their weights and no place above its cap (a random effects mean), so neither one large survey nor a few odd areas decide the result.
 * window.__shareResponse(element, groups, line, name, o): under the name of the grouping, appends one bar per group {name, col, p: [level, share, weight, ...], place: [...]}; line(place): the slope of the map's line there (share per
 * point), the mark on the bar; o: {placeName(place), total: places of the map, find: text searched, none: [names without data]}. Of many groups those without a result are listed only when searched; a few (thirds, countries) are always all there.
 * It compares places: it is no forecast of what better service brings, and nothing else reads it. */
(function (root) {
  'use strict';
  const FEW = 12, PLACE = 8, WIDE = 4, CAP = 0.25;      // fewer areas (in all, in a place), or a range wider than 4 points to each side: no value is shown; largest weight of a place (2 / places with few of them)
  const median = (v) => { const s = v.slice().sort((a, b) => a - b), k = s.length >> 1; return s.length % 2 ? s[k] : (s[k - 1] + s[k]) / 2; };
  function own(x, y, w) {   // the slope of one place and its error
    const n = x.length; let r = w.slice(), k = 0, u = null, v = null, b = 0;
    for (let it = 0; it < 12; it++) {
      let s = 0, mx = 0, my = 0; for (let i = 0; i < n; i++) { s += r[i]; mx += r[i] * x[i]; my += r[i] * y[i]; } mx /= s; my /= s; u = x.map((q) => q - mx); v = y.map((q) => q - my);
      let a = 0; b = 0; for (let i = 0; i < n; i++) { a += r[i] * u[i] * v[i]; b += r[i] * u[i] * u[i]; } if (!(b > 1e-9)) return null; k = a / b;
      const e = v.map((q, i) => q - k * u[i]), sd = 1.4826 * median(e.map(Math.abs)); if (!(sd > 1e-9)) break;
      r = w.map((q, i) => q * Math.min(1, 1.345 * sd / Math.max(1e-12, Math.abs(e[i]))));
    }
    let e = 0; for (let i = 0; i < n; i++) { const q = r[i] * u[i] * (v[i] - k * u[i]); e += q * q; }
    return n > 2 ? { k, se: Math.sqrt(e * n / (n - 2)) / b } : null;
  }
  function slope(x, y, w, place) {
    const at = new Map(); let used = 0; for (let i = 0; i < x.length; i++) { if (!(w[i] > 0)) continue; used++; const t = at.get(place[i]) || [[], [], []]; t[0].push(x[i]); t[1].push(y[i]); t[2].push(w[i]); at.set(place[i], t); }
    const S = []; at.forEach((t, p) => { const r = t[0].length >= PLACE ? own(...t) : null; if (r) S.push({ ...r, p, n: t[0].length }); });
    if (!S.length) return { value: null, half: null, n: used, places: [] };
    const v = S.map((s) => Math.max(s.se * s.se, 1e-12)), mean = (g) => { const a = g.reduce((q, z) => q + z, 0); return S.reduce((q, s, i) => q + g[i] * s.k, 0) / a; }, f = v.map((q) => 1 / q), m = mean(f), Q = S.reduce((q, s, i) => q + f[i] * (s.k - m) ** 2, 0), s1 = f.reduce((q, z) => q + z, 0), s2 = f.reduce((q, z) => q + z * z, 0);
    const tau = S.length > 1 ? Math.max(0, (Q - S.length + 1) / (s1 - s2 / s1)) : 0, cap = Math.min(1, Math.max(CAP, 2 / S.length)); let g = v.map((q) => 1 / (q + tau)); const norm = () => { const a = g.reduce((q, z) => q + z, 0); g = g.map((q) => q / a); }; norm();
    for (let it = 0; it < 50 && Math.max(...g) > cap + 1e-6; it++) { g = g.map((q) => Math.min(q, cap)); norm(); }
    return { value: 1000 * mean(g), half: 1645 * Math.sqrt(g.reduce((q, z, i) => q + z * z * (v[i] + tau), 0)), n: S.reduce((q, s) => q + s.n, 0), places: S.map((s) => s.p) };
  }
  const known = (r) => r.value !== null && r.n >= FEW && r.half <= WIDE;
  function show(el, groups, line, name, o) {
    o = o || {}; const plain = (s) => String(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase(), q0 = plain(o.find || '').trim(), hit = (s) => q0 && plain(s).includes(q0);
    const all = groups.map((q) => {
      const x = [], y = [], w = []; let a = 0, b = 0;
      for (let i = 0; i < q.p.length; i += 3) { x.push(q.p[i]); y.push(q.p[i + 1]); w.push(q.p[i + 2]); const m = line(q.place[i / 3]); if (m !== null && q.p[i + 2] > 0) { a += q.p[i + 2] * m; b += q.p[i + 2]; } }
      return { q, ...slope(x, y, w, q.place), ref: b > 0 ? 1000 * a / b : null };
    });
    const good = all.filter(known), rows = all.filter((r) => (q0 ? hit(r.q.name) : known(r) || (all.length <= 6 && r.n > 0))), none = (o.none || []).filter(hit).slice(0, 8), used = [...new Set(good.flatMap((r) => r.places))], few = o.total > 1 && used.length < o.total / 2; if (!good.length && !none.length && !rows.length) return;
    const lo = Math.floor(Math.min(0, ...good.map((r) => r.value - r.half))), hi = Math.ceil(Math.max(1, ...good.map((r) => Math.max(r.value + r.half, r.ref || 0)))), px = (v) => (100 * (v - lo) / (hi - lo)).toFixed(2), step = hi - lo > 12 ? 5 : hi - lo > 5 ? 2 : 1;
    const ticks = []; for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
    const line1 = 'position:absolute;top:0;bottom:0;', num = (v) => (v > 0 ? '+' : v < 0 ? '\u2212' : '') + Math.abs(v).toFixed(1), grid = 'display:grid;grid-template-columns:minmax(92px,150px) 1fr 44px;gap:0 10px;align-items:center;';
    const bar = (r) => (known(r) ? '<i style="' + line1 + 'top:3px;bottom:3px;left:' + px(Math.min(0, r.value)) + '%;width:' + (px(Math.max(0, r.value)) - px(Math.min(0, r.value))).toFixed(2) + '%;background:' + r.q.col + ';border-radius:3px"></i>' +
      '<i style="position:absolute;top:50%;height:2px;margin-top:-1px;left:' + px(r.value - r.half) + '%;width:' + (px(r.value + r.half) - px(r.value - r.half)).toFixed(2) + '%;background:currentColor;opacity:.75"></i>' : '') +
      (r.ref !== null ? '<i style="' + line1 + 'left:' + px(r.ref) + '%;border-left:2px dotted currentColor"></i>' : '');
    const box = document.createElement('div'); box.setAttribute('data-response', ''); box.style.cssText = 'max-width:560px;margin-top:14px';
    box.innerHTML = '<h4 style="margin:6px 0 6px;font-size:13px;font-weight:650">Transit share per +10 level of service</h4><div style="font-size:12px">' + (name ? '<div data-name style="font-weight:650;margin:0 0 4px">' + name + '</div>' : '') +
      (o.placeName && used.length && !o.ofPlaces ? '<div data-used style="margin:0 0 6px;font-size:11.5px;opacity:.85">' + (few ? '<span style="color:#d9730d">\u26a0</span> <span>Only in</span> ' : '') + used.map(o.placeName).join(', ') + '</div>' : '') +
      rows.map((r) => '<div data-row style="' + grid + 'min-height:26px;' + (known(r) ? '' : 'opacity:.6') + '"><span style="overflow:hidden;text-overflow:ellipsis">' + r.q.name + ' <small style="opacity:.7">(' + r.n.toLocaleString('en') + ')</small></span><span style="position:relative;height:18px;background:rgba(110,125,145,.14);border-radius:3px">' +
        (known(r) ? bar(r) : '<span style="padding-left:8px">' + (r.n >= FEW ? 'Too uncertain' : 'No data') + '</span>') + '</span><b style="text-align:right">' + (known(r) ? num(r.value) : '') + '</b></div>').join('') + none.map((n) => '<div style="' + grid + 'min-height:26px;opacity:.6"><span>' + n + '</span><span>No data</span><span></span></div>').join('') +
      '<div style="' + grid + 'font-size:10.5px;opacity:.75"><span></span><span style="position:relative;height:15px">' + ticks.map((v) => '<span style="position:absolute;left:' + px(v) + '%;transform:translateX(-50%)">' + v + '</span>').join('') + '</span><span></span></div>' +
      '<div style="display:flex;flex-wrap:wrap;gap:4px 14px;font-size:11px;opacity:.8;margin-top:2px"><span><i style="display:inline-block;width:16px;height:2px;background:currentColor;vertical-align:middle;margin-right:5px"></i><span>90% range</span></span>' +
      '<span><i style="display:inline-block;height:12px;border-left:2px dotted currentColor;vertical-align:middle;margin-right:5px"></i><span>Prediction</span></span></div></div>';
    el.appendChild(box);
  }
  root.ShareResponse = { slope, known }; root.__shareResponse = show;
})(typeof window !== 'undefined' ? window : globalThis);
