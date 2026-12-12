
// ---------------------------------------------------------------------------------------------------------------------------------------------
// "Density & potential" tab: the two curves between density and level of service (window.__statsData[area].equity_curve) and what they say about every cell.
// A cell has transit potential when its level of service is more than one standard deviation below the curve of its density (and it is dense enough),
// housing potential when its density is more than one standard deviation below the curve of its level of service. The same rule as the map's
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

function __potTrend(t, p, u, v) {   // curve value p moved by [a0 + a1 u + a2 v] + [b0 + b1 u + b2 v] (p - gbar)
  var c = t.c, g = p - t.gbar;
  return p + c[0] + c[1] * u + c[2] * v + g * (c[3] + c[4] * u + c[5] * v);
}

function __potCells(data, c) {
  var dens = data[c.field], los = data.level_of_service, pop = data.population, T = c.trend, out = { n: 0, x: [], y: [], w: [], flag: [], tp: [], hf: [], e: [] };
  for (var i = 0; i < dens.length; i++) {
    var d = dens[i], y = los[i];
    if (d == null || y == null || !(d > 0)) continue;
    var lx = Math.log(d), w = (pop && pop[i] != null && pop[i] > 0) ? pop[i] : 1;
    var ex = __potInterp(c.x, c.y, lx), sd = c.sd, bex = y > 0 ? __potInterp(c.bx, c.by, y) : NaN, bsd = c.bsd;
    if (T) {   // the curve moved by the trend: its level and its steepness are planes over the map
      if (T.forward) ex = __potTrend(T.forward, ex, T.u[i], T.v[i]);
      if (T.backward && y > 0) bex = __potTrend(T.backward, bex, T.u[i], T.v[i]);
    }
    var tp = ex - y, tz = tp / sd;
    var hp = y > 0 ? bex - lx : -Infinity, hz = hp / bsd;
    var moreT = tz > 1 && d > 1000, moreH = hz > 1, flag = 0;
    if (moreT && !(moreH && hz > tz)) flag = 1; else if (moreH) flag = 2;
    out.x.push(lx); out.y.push(y); out.e.push(ex); out.w.push(w); out.flag.push(flag); out.tp.push(tp); out.hf.push(isFinite(hp) ? Math.exp(hp) : NaN); out.n++;
  }
  return out;
}

function renderPotential() {
  var host = document.getElementById('potPlot'), sum = document.getElementById('potSummary'), tb = document.getElementById('potTable');
  var area = __mainArea('pot'), data = __mainData('pot'), c = ((window.__statsData || {})[area] || {}).equity_curve;
  if (!c || !data || !data[c.field]) {
    host.innerHTML = '<div style="padding:8px;color:#666;">The curve between density and level of service needs a density column and enough cells with service in this area.</div>';
    sum.innerHTML = ''; tb.innerHTML = ''; return;
  }
  var cells = __potCells(data, c), n = cells.n;
  if (n < 20) { host.innerHTML = '<div style="padding:8px;color:#666;">Too few cells with a density.</div>'; sum.innerHTML = ''; tb.innerHTML = ''; return; }
  // the curve explains this much of the variance of the level of service (all cells, equal weight)
  var my = 0, sst = 0, sse = 0, i;
  for (i = 0; i < n; i++) my += cells.y[i];
  my /= n;
  for (i = 0; i < n; i++) { var r = cells.y[i] - cells.e[i]; sse += r * r; sst += (cells.y[i] - my) * (cells.y[i] - my); }
  var r2 = sst > 0 ? 1 - sse / sst : NaN;
  var w = 320, h = 230, padL = 38, padR = 8, padT = 8, padB = 30;
  var xMin = Math.min.apply(null, c.x), xMax = Math.max.apply(null, c.x), yMin = 0, yMax = 100;
  var px = function(v) { return padL + (v - xMin) / (xMax - xMin || 1) * (w - padL - padR); };
  var py = function(v) { return h - padB - (v - yMin) / (yMax - yMin) * (h - padT - padB); };
  var step = Math.max(1, Math.floor(n / 2500)), dots = '';
  var colour = ['#9aa5b1', '#e67e22', '#2980b9'];
  [0, 1, 2].forEach(function(f) {
    for (var k = 0; k < n; k += (f === 0 ? step : 1)) if (cells.flag[k] === f && cells.x[k] >= xMin && cells.x[k] <= xMax)
      dots += '<circle cx="' + px(cells.x[k]).toFixed(1) + '" cy="' + py(Math.max(yMin, Math.min(yMax, cells.y[k]))).toFixed(1) + '" r="' + (f ? 2.2 : 1.6) + '" fill="' + colour[f] + '" opacity="' + (f ? 0.75 : 0.35) + '"></circle>';
  });
  var line = function(off, dash) {
    var pts = c.x.map(function(x, q) { return px(x).toFixed(1) + ',' + py(Math.max(yMin, Math.min(yMax, c.y[q] + off))).toFixed(1); });
    return '<polyline points="' + pts.join(' ') + '" fill="none" stroke="#555" stroke-width="' + (dash ? 1 : 2) + '"' + (dash ? ' stroke-dasharray="4,3"' : '') + '></polyline>';
  };
  var axes = '<line x1="' + padL + '" y1="' + (h - padB) + '" x2="' + (w - padR) + '" y2="' + (h - padB) + '" stroke="#999"></line><line x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (h - padB) + '" stroke="#999"></line>';
  __niceTicks(xMin, xMax, 4).forEach(function(t) { var x = px(t); axes += '<line x1="' + x + '" y1="' + (h - padB) + '" x2="' + x + '" y2="' + (h - padB + 4) + '" stroke="#999"></line><text x="' + x + '" y="' + (h - padB + 15) + '" font-size="9" text-anchor="middle">' + __fmtLegendNum(Math.exp(t)) + '</text>'; });
  [0, 25, 50, 75, 100].forEach(function(t) { var y = py(t); axes += '<line x1="' + padL + '" y1="' + y + '" x2="' + (w - padR) + '" y2="' + y + '" stroke="#eee"></line><text x="' + (padL - 5) + '" y="' + (y + 3) + '" font-size="9" text-anchor="end">' + t + '</text>'; });
  axes += '<text x="' + ((padL + w - padR) / 2) + '" y="' + (h - 4) + '" font-size="10" text-anchor="middle" fill="#444">' + (__fieldLabel(c.field) || c.field) + ' (log scale)</text>';
  axes += '<text x="10" y="' + ((padT + h - padB) / 2) + '" font-size="10" text-anchor="middle" fill="#444" transform="rotate(-90 10 ' + ((padT + h - padB) / 2) + ')">Level of service</text>';
  host.innerHTML = '<svg width="100%" viewBox="0 0 ' + w + ' ' + h + '" style="max-width:100%;">' + axes + dots + line(c.sd, true) + line(-c.sd, true) + line(0, false) + '</svg>' +
    '<div style="font-size:10px;color:#666;margin:2px 0 6px;"><span style="color:#e67e22;">&#9679;</span> more transit &nbsp; <span style="color:#2980b9;">&#9679;</span> more housing &nbsp; <span style="color:#9aa5b1;">&#9679;</span> other</div>';
  sum.innerHTML = '<div style="font-size:15px;font-weight:800;color:#c0392b;line-height:1.1;">R&sup2; = ' + (isFinite(r2) ? r2.toFixed(2) : 'n/a') + '</div><div style="font-weight:400;">' + 'density curve' + '</div>';
  // what the flags add up to
  var tot = { 0: [0, 0, 0], 1: [0, 0, 0], 2: [0, 0, 0] }, popAll = 0;
  for (i = 0; i < n; i++) {
    var f = cells.flag[i], t = tot[f]; t[0]++; t[1] += cells.w[i]; popAll += cells.w[i];
    if (f === 1) t[2] += cells.tp[i] * cells.w[i];
    if (f === 2 && isFinite(cells.hf[i])) t[2] += (cells.hf[i] - 1) * cells.w[i];
  }
  var pct = function(a, b) { return b > 0 ? (100 * a / b).toFixed(1) + '%' : '-'; }, num = function(v) { return __fmtLegendNum(v); };
  tb.innerHTML = '<table style="width:100%;border-collapse:collapse;font-size:11px;margin-top:4px;"><tr style="text-align:right;color:#555;"><th style="text-align:left;">Cells</th><th>cells</th><th>people</th><th>potential</th></tr>' +
    '<tr style="text-align:right;"><td style="text-align:left;color:#e67e22;">more transit</td><td>' + num(tot[1][0]) + ' (' + pct(tot[1][0], n) + ')</td><td>' + num(tot[1][1]) + ' (' + pct(tot[1][1], popAll) + ')</td><td>' + (tot[1][1] > 0 ? (tot[1][2] / tot[1][1]).toFixed(0) + ' points short' : '-') + '</td></tr>' +
    '<tr style="text-align:right;"><td style="text-align:left;color:#2980b9;">more housing</td><td>' + num(tot[2][0]) + ' (' + pct(tot[2][0], n) + ')</td><td>' + num(tot[2][1]) + ' (' + pct(tot[2][1], popAll) + ')</td><td>' + (tot[2][1] > 0 ? '+' + num(tot[2][2]) + ' residents at typical density' : '-') + '</td></tr>' +
    '<tr style="text-align:right;color:#777;"><td style="text-align:left;">other</td><td>' + num(tot[0][0]) + ' (' + pct(tot[0][0], n) + ')</td><td>' + num(tot[0][1]) + ' (' + pct(tot[0][1], popAll) + ')</td><td></td></tr></table>';
}
