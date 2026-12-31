// ---------------------------------------------------------------------------------------------------------------------------------------------
// "Density & potential" tab: the two curves between density and level of service (window.__statsData[area].equity_curve) and what they say about every cell.
// A cell has transit potential when its level of service is among the worst of the cells of about its density and well below their typical value (and it is dense enough),
// housing potential when its density is among the lowest of the cells of about its level of service and well below theirs. The same rule as the map's
// "More transit/housing" overlay (transitlos.stats.potential); the level of service follows the editor's scenario, so an edit shows its effect here.
// ---------------------------------------------------------------------------------------------------------------------------------------------
function __potInterp(xs, ys, x) {
  var n = xs.length;
  if (x <= xs[0]) return ys[0];
  if (x >= xs[n - 1]) return ys[n - 1];
  var lo = 0, hi = n - 1;
  while (hi - lo > 1) { var mid = (lo + hi) >> 1; if (xs[mid] <= x) lo = mid; else hi = mid; }
  return ys[lo] + (ys[hi] - ys[lo]) * (x - xs[lo]) / (xs[hi] - xs[lo]);
}

// A cell is marked below the worst __POT.worst of its peers (`peers` groups of equal people along the curve), at least `gap` below their typical value: the numbers of transitlos.stats.potential
var __POT = { worst: 0.15, gap: 0.25, peers: 8, own: { population_per_km2_buffer_1km: ['pop_density'], pop_workplaces_total_per_km2_buffer_1km: ['pop_workplaces_density', 'workplaces_and_population_density', 'pop_density'] } };

function __potPeers(x, r, w) {   // the worst residuals of each group of peers (transitlos.stats.potential.peer_limit) -> [middle of each group, limit]
  var o = x.map(function(v, i) { return i; }).sort(function(a, b) { return x[a] - x[b] || a - b; }), W = 0, cum = 0, g = [], at = [], lim = [];
  o.forEach(function(i) { W += w[i]; });
  o.forEach(function(i) { var k = Math.min(__POT.peers - 1, Math.floor((cum + 0.5 * w[i]) / W * __POT.peers)); cum += w[i]; (g[k] = g[k] || []).push(i); });
  g.forEach(function(q) {
    var s = 0, m = 0, u = 0, v = 0; q.forEach(function(i) { s += w[i]; m += w[i] * x[i]; }); q.sort(function(a, b) { return r[a] - r[b]; });
    for (var k = 0; k < q.length; k++) { u += w[q[k]]; if (u >= __POT.worst * s) { v = r[q[k]]; break; } }
    at.push(m / s); lim.push(Math.min(0, v));
  });
  return [at, lim];
}

// ---- the curves of a scoring the build did not fit (a Custom score, a scenario with other settings): the same logistic, rows and weights as transitlos.stats.potential, fitted here ----
function __potWeight(data, i) {   // people by the share of the cell that takes housing (none when half of it or more does not), as in the fit
  var p = data.population, u = data.unbuildable_share ? +data.unbuildable_share[i] || 0 : 0;
  return (p ? (p[i] > 0 ? p[i] : 0) : 1) * (u >= 0.5 ? 0 : 1 - u);
}

function __potLogistic(x, y, w) {   // c + a / (1 + exp(-(x - x0) / s)) with a >= 0 by weighted least squares: c and a are exact for each (x0, s), which are searched -> {x, y, qx, qy} or null
  var n = x.length, srt = Array.from(x).sort(function(a, b) { return a - b; }), i;
  if (n < 24 || !(srt[n - 1] > srt[0])) return null;
  var lo = srt[Math.round(0.01 * (n - 1))], hi = srt[Math.round(0.99 * (n - 1))], span = Math.max(hi - lo, 1e-6);
  var solve = function(x0, s) {
    var W = 0, Z = 0, Y = 0, ZZ = 0, ZY = 0, YY = 0;
    for (var k = 0; k < n; k++) { var z = 1 / (1 + Math.exp(-(x[k] - x0) / s)), q = w[k]; W += q; Z += q * z; Y += q * y[k]; ZZ += q * z * z; ZY += q * z * y[k]; YY += q * y[k] * y[k]; }
    var vz = ZZ - Z * Z / W, vzy = ZY - Z * Y / W, a = vz > 1e-12 * W ? Math.max(0, vzy / vz) : 0;
    return { x0: x0, s: s, a: a, c: (Y - a * Z) / W, sse: YY - Y * Y / W - 2 * a * vzy + a * a * vz, w: W };
  };
  var best = null, take = function(x0, s) {
    if (x0 < lo - span || x0 > hi + span || s < span / 50 || s > span * 5) return false;
    var r = solve(x0, s); if (best && !(r.sse < best.sse)) return false; best = r; return true;
  };
  for (i = 0; i <= 24; i++) for (var j = 0; j <= 13; j++) take(lo - span + 3 * span * i / 24, span / 50 * Math.pow(250, j / 13));
  if (!best) return null;
  for (var dx = span / 8, ds = 1.5, it = 0; it < 60 && dx > span * 1e-4; it++) {
    var b = best, moved = take(b.x0 + dx, b.s) || take(b.x0 - dx, b.s) || take(b.x0, b.s * ds) || take(b.x0, b.s / ds) || take(b.x0 + dx, b.s * ds) || take(b.x0 - dx, b.s * ds) || take(b.x0 + dx, b.s / ds) || take(b.x0 - dx, b.s / ds);
    if (!moved) { dx /= 2; ds = Math.sqrt(ds); }
  }
  var f = best, at = function(v) { return f.c + f.a / (1 + Math.exp(-(v - f.x0) / f.s)); }, gx = [], gy = [], q;
  if (!(f.sse > 0)) return null;
  for (i = 0; i < 60; i++) { gx.push(srt[0] + (srt[n - 1] - srt[0]) * i / 59); gy.push(at(gx[i])); }
  q = __potPeers(x, x.map(function(v, k) { return y[k] - at(v); }), w);
  return { x: gx, y: gy, qx: q[0], qy: q[1] };
}

function __potCurve(data, c) {   // c with its curves and `r2`. `fitOn`: the level of service they belong to (default: the one on show; under an edit, the one before it). Done once per curve.
  if (c.r2 !== undefined && c.x) return c;
  var los = c.fitOn || data.level_of_service, dens = data[c.field], own = __potOwn(data, c.field), x = [], y = [], w = [], ho = [], hy = [], hw = [], i;
  for (i = 0; i < dens.length; i++) {
    var q = __potWeight(data, i); if (!(dens[i] > 0) || !(los[i] > 0) || !(q > 0)) continue;
    x.push(Math.log(dens[i])); y.push(los[i]); w.push(q); var o = own ? own[i] : dens[i]; if (o > 0) { ho.push(Math.log(o)); hy.push(los[i]); hw.push(q); }
  }
  if (!c.x) {
    var f = __potLogistic(x, y, w), b = f && __potLogistic(hy, ho, hw), a = !own ? b : b && __potLogistic(y, x, w); if (!a) return null;   // housing: the cell's own density; `a`: the density around it given the level, for the limit of more transit
    c.x = f.x; c.y = f.y; c.qx = f.qx; c.qy = f.qy; c.bx = b.x; c.by = b.y; c.bqx = b.qx; c.bqy = b.qy; c.ax = a.x; c.ay = a.y; 
  }
  var W = 0, my = 0, e = 0, t = 0; for (i = 0; i < x.length; i++) { W += w[i]; my += w[i] * y[i]; } my /= W;
  for (i = 0; i < x.length; i++) { var p = __potInterp(c.x, c.y, x[i]); e += w[i] * (y[i] - p) * (y[i] - p); t += w[i] * (y[i] - my) * (y[i] - my); }
  c.r2 = t > 0 ? 1 - e / t : NaN; if (Math.abs(c.r2) < 0.005) c.r2 = 0;
  return c;
}

function __potLimit(data, c) {   // the lower limit: the 75th percentile (by people) of the level of service of the cells with a real service (above 5); follows the scenario. `c.limT`: the same of the level their density predicts, for "more transit"; `c.limD`: the density typical for their median level of service, the least "more transit" asks for
  if (c.ref0 != null) return c.ref0;   // those of the country (__potOfCountry)
  var los = data.level_of_service, pop = data.population, a = [], i, dens = data[c.field];
  c.limT = 5; c.limD = Infinity; var q75 = function(v) { v.sort(function(p, q) { return p[0] - q[0]; }); var t = 0, k; for (k = 0; k < v.length; k++) t += v[k][1]; for (var m = 0, u = 0; m < v.length; m++) { u += v[m][1]; if (u >= 0.75 * t) return v[m][0]; } return 5; };
  if (dens && c.x) {
    var e = []; for (i = 0; i < los.length; i++) if (los[i] > 5 && dens[i] > 0) e.push([__potInterp(c.x, c.y, Math.log(dens[i])), pop && pop[i] > 0 ? pop[i] : 1]);
    c.limT = Math.max(5, q75(e));
  }
  for (i = 0; i < los.length; i++) if (los[i] != null && los[i] > 5) a.push([los[i], pop && pop[i] > 0 ? pop[i] : 1]);
  if (!a.length) return 5;
  a.sort(function(p, q) { return p[0] - q[0]; });
  var tot = 0; for (i = 0; i < a.length; i++) tot += a[i][1];
  var half = 0; for (i = 0; i < a.length && (c.ax || c.bx); i++) { half += a[i][1]; if (half >= 0.5 * tot) { c.limD = Math.exp(__potInterp(c.ax || c.bx, c.ay || c.by, a[i][0])); break; } }
  var cum = 0; for (i = 0; i < a.length; i++) { cum += a[i][1]; if (cum >= 0.75 * tot) return a[i][0]; }
  return a[a.length - 1][0];
}

function __potOfCountry(data) {   // a national map: the curves and limits of the whole country, for the cells of any place in it; null on the other maps or while they load
  var d = window.__potCountry && window.__potCountry(), q = d && d.equity_curve; if (!q || !d[q.field] || !data[q.field]) return null;
  var c = __potCurve(d, q); if (!c) return null;
  var ref = __potLimit(d, c), out = {}; Object.keys(c).forEach(function(k) { out[k] = c[k]; }); out.ref0 = ref; return out;
}

function __potOne(c, ref, d, y, ub, own) {   // one cell: density around it `d`, level of service `y`, unbuildable share `ub`, its own density `own` (more transit: the lower of both counts; more housing: its own) -> {ex, tp, hp, flag}
  var lx = Math.log(own != null ? own : d), dt = own != null && own < d ? Math.max(own, 1e-9) : d, lt = Math.log(dt), ex = __potInterp(c.x, c.y, lt), tp = ex - y, hp = y > 0 && isFinite(lx) ? __potInterp(c.bx, c.by, y) - lx : -Infinity;
  var tz = tp / Math.max(1e-6, -__potInterp(c.qx, c.qy, lt)), hz = y > 0 ? hp / Math.max(1e-6, -__potInterp(c.bqx, c.bqy, y)) : -Infinity;   // above 1 = among the worst of its peers
  var moreT = tz > 1 && y <= (1 - __POT.gap) * ex && dt > c.limD && ex >= (c.limT > 0 ? Math.min(ref, c.limT) : ref), moreH = hz > 1 && Math.exp(hp) * (1 - __POT.gap) >= 1 && y >= Math.max(ref, 15) && !(ub >= 0.5);   // only where the density predicts, or the cell has, at least the 75th percentile of the level of service of the served cells
  return { ex: ex, tp: tp, hp: hp, flag: moreT && !(moreH && hz > tz) ? 1 : moreH ? 2 : 0 };
}

function __potOwn(data, field) { var f = (__POT.own[field] || []).filter(function(k) { return data[k]; })[0]; return f ? data[f] : null; }   // the cells' own density that goes with the density around them

function __potZone(c, ref, x, y) {   // the side of the drawn limits a point of the graph is on: 1 more transit, 2 more housing, 0 neither
  return __potOne(c, ref, Math.exp(x), y, 0, null).flag;
}

function __potCells(data, c) {
  var dens = data[c.field], ub = data.unbuildable_share, los = data.level_of_service, pop = data.population, own = __potOwn(data, c.field), ref = __potLimit(data, c), out = { ref: ref, n: 0, bare: [], x: [], y: [], w: [], flag: [], tp: [], hf: [], e: [], row: [] };
  for (var i = 0; i < dens.length; i++) {
    var d = dens[i], y = los[i];
    if (d == null || y == null || !(d > 0)) continue;
    var w = pop ? (pop[i] > 0 ? pop[i] : 0) : 1;   // the people the row stands for, as in the other tabs
    if (!(w > 0)) continue;
    var q = __potOne(c, ref, d, y, ub ? ub[i] : 0, own ? own[i] : null);
    var o = own && own[i] > 0 ? own[i] : d, a = Math.log(Math.min(o, d)), park = !!ub && ub[i] >= 0.5;   // housing at the cell's own density, transit at the lower of both, as they are judged; another cell where it is in neither zone
    out.x.push(q.flag === 2 || (!q.flag && !park && __potZone(c, ref, a, y) === 2) ? Math.log(o) : a); out.bare.push(!q.flag && park); out.y.push(y); out.e.push(q.ex); out.row.push(i); out.w.push(w); out.flag.push(q.flag); out.tp.push(q.tp); out.hf.push(isFinite(q.hp) ? Math.exp(q.hp) : NaN); out.n++;
  }
  return out;
}

window.__potRule = { curve: __potCurve, limit: __potLimit, one: __potOne, cells: __potCells, own: __POT.own, draw: __potDraw };   // the markers of the map use the same rule (web/frontend/potflags.js), the all-cities page the same graph

function __potShare(sh, los) {   // the place's transit share at a level of service (the model's values at 0 ... 100, linear between)
  var x = Math.max(0, Math.min(100, los)), i = Math.min(99, Math.floor(x));
  return sh[i] + (sh[i + 1] - sh[i]) * (x - i);
}

// The transit share of a cell by the line `m` of its place {slope, base} and its own shift of the log-odds: the same steps as scoring/share_link.py.
function __potEstShare(score, off, m) {
  var p = Math.min(1, (m.base || 0) + m.slope * Math.max(0, score) / 100), o;
  if (!off) return p; o = p * Math.exp(off); return o / (1 - p + o);
}
// The riders of some cells of a place whose web folder is `dir` (scoring.json, share_shift.json: {cells: {h3 of a row: shift}, near: {res-7 h3: shift}, links: {scoring: its relation}}) under the scoring `name`.
var __potPlaces = {};
function __potRidersOf(dir, name, rows) {
  var get = function(f, none) { return fetch(dir + f).then(function(r) { return r.ok ? r.json() : none; }).catch(function() { return none; }); };
  return (__potPlaces[dir] = __potPlaces[dir] || Promise.all([get('scoring.json', null), get('share_shift.json', {})])).then(function(p) {
    var k = name === 'Literature' ? name : 'Fit', m = (p[1].links || {})[k] || (p[0] && p[0].scorings && (p[0].scorings[k] || {}).share_mapping), at = p[1].cells || {}, near = p[1].near || {}, a = 0, b = 0; if (!m || m.slope == null) return null;
    rows.forEach(function(r) { var o = at[r.id] !== undefined ? at[r.id] : (r.id && window.h3 && near[window.h3.cellToParent(r.id, 7)]) || 0; a += r.w * __potEstShare(r.now, o, m); b += r.w * __potEstShare(r.then, o, m); });
    return [a, b];
  });
}

// The people of the whole area who use transit by the page's share model: now, and when the "more transit" cells have the level of service the curve predicts for their density -> promise of [now, then], null without a model.
// `window.__shareRiders(area, data, rows)` is the page's model, rows = [{id, w: people, now, then: levels of service}]; else the share at a level of service that came with the curve (`c.sh`).
function __potRiders(area, data, c, cells) {
  var rows = []; for (var i = 0; i < cells.n; i++) rows.push({ id: data.h3_cell && data.h3_cell[cells.row[i]], w: cells.w[i], now: cells.y[i], then: cells.flag[i] === 1 ? cells.e[i] : cells.y[i] });
  var plain = function() { if (!c.sh) return null; var a = 0, b = 0; rows.forEach(function(r) { a += r.w * __potShare(c.sh, r.now); b += r.w * __potShare(c.sh, r.then); }); return [a, b]; };
  if (!rows.length) return Promise.resolve(null);
  return window.__shareRiders ? window.__shareRiders(area, data, rows).then(function(v) { return v || plain(); }, function(e) { console.warn('riders', e); return plain(); }) : Promise.resolve(plain());
}
window.__potRidersOf = __potRidersOf; window.__potEstShare = __potEstShare;   // for the page around it
var __potTurn = 0;

function renderPotential() {
  var host = document.getElementById('potPlot'), sum = document.getElementById('potSummary'), tb = document.getElementById('potTable');
  var area = __mainArea('pot'), data = __mainData('pot'), table = typeof __areaTable === 'function' ? __areaTable(area) : (window.__statsData || {})[area], c = table && table.equity_curve;
  if (data && (!c || !data[c.field])) { var alt = ['pop_workplaces_total', 'population'].reduce(function(o, b) { return o.concat(['1km', '2km', '3km', '4km', '5km'].map(function(r) { return b + '_per_km2_buffer_' + r; })); }, []).filter(function(f) { return data[f]; })[0]; if (alt) c = { field: alt }; }   // the curve is fitted here when the page has none
  if (!data) { host.innerHTML = '<div style="padding:8px;color:#666;">Loading\u2026</div>'; sum.innerHTML = ''; tb.innerHTML = ''; return; }   // drawn again when the statistics arrive
  if (!c || !data[c.field]) {
    host.innerHTML = '<div style="padding:8px;color:#666;">The curve between density and level of service needs a density column and enough cells with service in this area.</div>';
    sum.innerHTML = ''; tb.innerHTML = ''; return;
  }
  if (window.__potCountry && !window.__potCountry()) { host.innerHTML = '<div style="padding:8px;color:#666;">Loading\u2026</div>'; return; }
  __potDraw(host, sum, tb, area, data, __potOfCountry(data) || __potCurve(data, c), {});
}

// The graph, its R2 and its table in three elements. `o`: {riders(cells): promise of [now, then] in place of the page's model, field: label of the density, city(row), where(row, lon, lat): of a graph with the cells of several places}
function __potDraw(host, sum, tb, area, data, c, o) {
  var turn = ++__potTurn;
  if (!c) { host.innerHTML = '<div style="padding:8px;color:#666;">Too few cells with a density.</div>'; sum.innerHTML = ''; tb.innerHTML = ''; return; }
  var cells = __potCells(data, c), n = cells.n;
  if (n < 20) { host.innerHTML = '<div style="padding:8px;color:#666;">Too few cells with a density.</div>'; sum.innerHTML = ''; tb.innerHTML = ''; return; }
  var r2 = c.r2, i;   // what the curve explains of the level of service it was fitted on, on the cells of the fit
  var w = 320, h = 230, padL = 38, padR = 8, padT = 8, padB = 30;
  var srt = cells.x.slice().sort(function(a, b) { return a - b; }), q = function(f) { return srt[Math.min(srt.length - 1, Math.max(0, Math.round(f * (srt.length - 1))))]; };
  var xMin = Math.max(Math.min.apply(null, c.x), q(0.005)), xMax = Math.min(Math.max.apply(null, c.x), q(0.995));   // the bounds follow the cells (not the whole fitted curve)
  if (!(xMax > xMin)) { xMin = Math.min.apply(null, c.x); xMax = Math.max.apply(null, c.x); }
  var top = 0; for (i = 0; i < n; i++) if (cells.x[i] >= xMin && cells.x[i] <= xMax && cells.y[i] > top) top = cells.y[i];
  for (i = 0; i < c.x.length; i++) if (c.x[i] >= xMin && c.x[i] <= xMax) top = Math.max(top, c.y[i]);
  var yMin = 0, yMax = Math.min(100, Math.max(4, Math.ceil(top * 1.08 / 4) * 4));
  var px = function(v) { return padL + (v - xMin) / (xMax - xMin || 1) * (w - padL - padR); };
  var py = function(v) { return h - padB - (v - yMin) / (yMax - yMin) * (h - padT - padB); };
  var dots = '';   // every row of the sample, as the other tabs use it
  var colour = ['#9aa5b1', '#e67e22', '#2980b9'];
  var meanW = cells.w.reduce(function(p, q) { return p + q; }, 0) / n, size = function(q) { return 1.6 * Math.min(2.6, Math.max(0.5, Math.sqrt(q / meanW))); };   // the surface of a dot follows its people: its weight in the curve
  [0, 1, 2].forEach(function(f) {
    for (var k = 0; k < n; k++) if (cells.flag[k] === f && !cells.bare[k] && cells.x[k] >= xMin && cells.x[k] <= xMax)
      dots += '<circle cx="' + px(cells.x[k]).toFixed(1) + '" cy="' + py(Math.max(yMin, Math.min(yMax, cells.y[k]))).toFixed(1) + '" r="' + (size(cells.w[k]) * (f ? 1.25 : 1)).toFixed(1) + '" fill="' + colour[f] + '" opacity="' + (f ? 0.45 : 0.35) + '"></circle>';
  });
  var trace = function(pts, colour, dash) { return pts.length < 2 ? '' : '<polyline points="' + pts.join(' ') + '" fill="none" stroke="' + colour + '" stroke-width="' + (dash ? 1 : 2) + '"' + (dash ? ' stroke-dasharray="4,3"' : '') + '></polyline>'; };
  var line = function(low) {   // the level typical of a density; `low`: the level below which a cell is marked
    return trace(c.x.map(function(x, q) { var v = low ? Math.min(c.y[q] + __potInterp(c.qx, c.qy, x), (1 - __POT.gap) * c.y[q]) : c.y[q]; return x >= xMin && x <= xMax ? px(x).toFixed(1) + ',' + py(Math.max(yMin, Math.min(yMax, v))).toFixed(1) : null; }).filter(Boolean), '#e67e22', low);
  };
  var bline = function(low) {   // the same the other way: the density typical of a level of service
    if (!c.bx || !c.by) return '';
    return trace(c.bx.map(function(yv, q) { var xv = c.by[q] + (low ? Math.min(__potInterp(c.bqx, c.bqy, yv), Math.log(1 - __POT.gap)) : 0); return xv >= xMin && xv <= xMax && yv >= yMin && yv <= yMax ? px(xv).toFixed(1) + ',' + py(yv).toFixed(1) : null; }).filter(Boolean), '#2980b9', low);
  };
  var refv = Math.max(cells.ref, 15), refT = c.limT > 0 ? Math.min(cells.ref, c.limT) : cells.ref, limit = '', limX = Infinity, DLIM;   // the level-of-service limit ends where the expected curve reaches it; the density limit ends where the density-given-level curve passes it
  for (i = 0; i < c.x.length; i++) if (c.y[i] >= refT) { limX = i > 0 && c.y[i] > c.y[i - 1] ? c.x[i - 1] + (c.x[i] - c.x[i - 1]) * (refT - c.y[i - 1]) / (c.y[i] - c.y[i - 1]) : c.x[i]; break; }
  DLIM = Math.max(Math.log(c.limD), limX);   // more transit asks for both
  limX = Math.max(xMin, Math.min(xMax, limX));
  if (refv >= yMin && refv <= yMax && limX > xMin) limit = '<line x1="' + padL + '" x2="' + px(limX) + '" y1="' + py(refv) + '" y2="' + py(refv) + '" stroke="#37424d" stroke-width="1.2" stroke-dasharray="6,3"></line>';
  var dTop = yMax;
  var ax = c.ax || c.bx, ay = c.ay || c.by; if (ax && ay) for (i = 1; i < ay.length; i++) if ((ay[i - 1] - DLIM) * (ay[i] - DLIM) <= 0 && ay[i] !== ay[i - 1]) { dTop = Math.max(yMin, Math.min(yMax, ax[i - 1] + (ax[i] - ax[i - 1]) * (DLIM - ay[i - 1]) / (ay[i] - ay[i - 1]))); break; }
  if (DLIM > xMin && DLIM < xMax) limit += '<line x1="' + px(DLIM) + '" x2="' + px(DLIM) + '" y1="' + py(yMin) + '" y2="' + py(dTop) + '" stroke="#37424d" stroke-width="1.2" stroke-dasharray="6,3"></line>';
  var axes = '<line x1="' + padL + '" y1="' + (h - padB) + '" x2="' + (w - padR) + '" y2="' + (h - padB) + '" stroke="#999"></line><line x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (h - padB) + '" stroke="#999"></line>';
  __logTicks(xMin, xMax, 4).forEach(function(t) { var x = px(t); axes += '<line x1="' + x + '" y1="' + (h - padB) + '" x2="' + x + '" y2="' + (h - padB + 4) + '" stroke="#999"></line><text x="' + x + '" y="' + (h - padB + 15) + '" font-size="9" text-anchor="middle">' + __short(Math.exp(t)) + '</text>'; });
  __niceTicks(yMin, yMax, 4).forEach(function(t) { var y = py(t); axes += '<line x1="' + padL + '" y1="' + y + '" x2="' + (w - padR) + '" y2="' + y + '" stroke="#eee"></line><text x="' + (padL - 5) + '" y="' + (y + 3) + '" font-size="9" text-anchor="end">' + t + '</text>'; });
  var axis = (__POT.own[c.field] || []).filter(function(k) { return data[k]; })[0] || c.field;   // the housing dots and curve are at the cell's own density, the others at that around it
  axes += '<text x="' + ((padL + w - padR) / 2) + '" y="' + (h - 4) + '" font-size="10" text-anchor="middle" fill="#444">' + (o.field || __fieldLabel(axis) || axis) + '</text>';
  axes += '<text x="10" y="' + ((padT + h - padB) / 2) + '" font-size="10" text-anchor="middle" fill="#444" transform="rotate(-90 10 ' + ((padT + h - padB) / 2) + ')">Level of service</text>';
  host.innerHTML = '<svg width="100%" viewBox="0 0 ' + w + ' ' + h + '" style="max-width:100%;">' + axes + dots + line(true) + line(false) + limit + bline(true) + bline(false) + '</svg>' +
    '<div style="font-size:12px;color:#666;margin:2px 0 6px;line-height:1.5;"><span style="color:#e67e22;">&#9679;</span> more transit &nbsp; <span style="color:#2980b9;">&#9679;</span> more housing &nbsp; <span style="color:#9aa5b1;">&#9679;</span> other &nbsp; <span style="color:#37424d;font-weight:700;">&#9473;&#9473;</span> lower limits (level ' + refv.toFixed(0) + ', density ' + Math.round(Math.exp(DLIM)).toLocaleString('en-US') + ')</div>';
  if (window.__dotCard && data.h3_cell && window.h3) window.__dotCard(host.querySelector('svg'), function(x, y) {   // the cell under the pointer, a flagged one before the others
    var at = -1, bd = 36; for (var k = 0; k < n; k++) { if (cells.bare[k]) continue; var a = px(cells.x[k]) - x, b = py(Math.max(yMin, Math.min(yMax, cells.y[k]))) - y, e = (a * a + b * b) * (cells.flag[k] ? 1 : 1.7); if (e < bd && cells.x[k] >= xMin && cells.x[k] <= xMax) { bd = e; at = k; } }
    if (at < 0) return null;
    var ll = window.h3.cellToLatLng(data.h3_cell[cells.row[at]]), f = cells.flag[at];
    return { x: px(cells.x[at]), y: py(Math.max(yMin, Math.min(yMax, cells.y[at]))), color: colour[f], text: Math.round(Math.exp(cells.x[at])).toLocaleString('en-US') + '/km\u00b2 \u2192 ' + cells.y[at].toFixed(1) + (f === 1 ? ' (' + cells.e[at].toFixed(1) + ')' : ''), lon: ll[1], lat: ll[0], city: o.city && o.city(cells.row[at]), where: function() { return o.where ? o.where(cells.row[at], ll[1], ll[0]) : window.__placeText(ll[1], ll[0]); } };
  });
  sum.innerHTML = '<div style="font-size:12px;font-weight:600;color:#444;line-height:1.1;">R&sup2; = ' + (isFinite(r2) ? r2.toFixed(2) : 'n/a') + '</div>';
  // what the flags add up to
  var tot = { 0: [0, 0, 0], 1: [0, 0, 0], 2: [0, 0, 0] }, popAll = 0;
  for (i = 0; i < n; i++) {
    var f = cells.flag[i], t = tot[f]; t[0]++; t[1] += cells.w[i]; popAll += cells.w[i];
    if (f === 1) t[2] += cells.tp[i] * cells.w[i];
    if (f === 2 && isFinite(cells.hf[i])) t[2] += (cells.hf[i] - 1) * cells.w[i];
  }
  var pct = function(a, b) { return b > 0 ? (100 * a / b).toFixed(1) + '%' : '-'; }, num = function(v) { return __fmtLegendNum(v); };
  var short = tot[1][1] > 0 ? (tot[1][2] / tot[1][1]).toFixed(0) + ' points short' : '-';
  tb.innerHTML = '<table style="width:100%;border-collapse:collapse;font-size:12px;margin-top:4px;"><tr style="text-align:right;color:#555;"><th style="text-align:left;">Cells</th><th>people</th><th>potential</th></tr>' +
    '<tr style="text-align:right;"><td style="text-align:left;color:#e67e22;">more transit</td><td>' + num(tot[1][1]) + ' (' + pct(tot[1][1], popAll) + ')</td><td data-riders>' + (!(tot[1][1] > 0) ? '-' : c.sh || o.riders || window.__shareRiders ? '\u2026' : short) + '</td></tr>' +
    '<tr style="text-align:right;"><td style="text-align:left;color:#2980b9;">more housing</td><td>' + num(tot[2][1]) + ' (' + pct(tot[2][1], popAll) + ')</td><td>' + (tot[2][1] > 0 ? '+' + num(tot[2][2]) + ' residents at typical density' : '-') + '</td></tr>' +
    '<tr style="text-align:right;color:#777;"><td style="text-align:left;">other</td><td>' + num(tot[0][1]) + ' (' + pct(tot[0][1], popAll) + ')</td><td></td></tr></table>';
  if (tot[1][1] > 0) (o.riders ? o.riders(cells) : __potRiders(area, data, c, cells)).then(function(v) {   // new transit users, and the transit share of the area now and then
    var digits = v && 100 * (v[1] - v[0]) / popAll < 0.1 ? 2 : 1, share = function(a) { return (100 * a / popAll).toFixed(digits) + '%'; };
    var el = tb.querySelector('[data-riders]'); if (turn !== __potTurn || !el) return;
    el.innerHTML = v ? '<div>+' + num(Math.max(0, v[1] - v[0])) + ' transit users</div><div style="color:#777;">' + share(v[0]) + ' \u2192 ' + share(v[1]) + '</div>' : short;
  });
}
