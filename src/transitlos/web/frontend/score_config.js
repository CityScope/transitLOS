/* "Configure" popup of the Custom score: the curves of the fitted score as a few named parameters (walk, speed, headway) and the mode factors. It starts from the Fit and
 * hands every change to the page (window.__scoreApi.setParams), which rescores all cells. The curves are Scoring.curveTable of params.curve_specs (the same
 * formulas as transitlos.scoring.curve_specs). Labels and controls only. */
(function () {
  const $ = (id) => document.getElementById(id);
  const FAMILIES = {
    walk: { exp: ['Exponential', { scale: 738 }], lomax: ['Lomax', { scale: 400, b: 2 }], gauss: ['Gaussian', { scale: 600 }], weibull: ['Stretched exponential', { scale: 700, b: 0.8 }] },
    speed: { power: ['Power', { b: 0.3 }], linear: ['Linear', { floor: 0.15 }], none: ['None', {}] },
    headway: { pieces: ['Elasticities', { edges: [15, 40], e: [0.3, 0.6, 1] }], hill: ['Hill', { h0: 10, b: 1 }] },
  };
  const PARAMS = {   // [key, label, min, max, step]
    'walk.exp': [['scale', 'Scale (m)', 100, 3000, 10]], 'walk.lomax': [['scale', 'Scale (m)', 50, 3000, 10], ['b', 'Exponent', 0.3, 8, 0.1]], 'walk.gauss': [['scale', 'Scale (m)', 100, 4000, 10]],
    'walk.weibull': [['scale', 'Scale (m)', 50, 4000, 10], ['b', 'Exponent', 0.3, 3, 0.01]], 'headway.hill': [['h0', 'Half (min)', 1, 120, 0.1], ['b', 'Exponent', 0.2, 4, 0.01]],
    'speed.power': [['b', 'Exponent', 0, 2, 0.01]], 'speed.linear': [['floor', 'Floor', 0, 0.5, 0.01]], 'speed.none': [],
  };
  const REF = { walk: ['Floor (m)', 0, 600, 5], speed: ['Reference (km/h)', 10, 150, 0.5], headway: ['Start (min)', 1, 15, 0.1] };
  let cur = null, timer = 0, shown = false;

  function fitParams() {
    const pr = window.__scoreApi.presets().find((p) => p.params.curve_specs) || window.__scoreApi.presets()[0];
    return JSON.parse(JSON.stringify(pr.params));
  }
  /* nothing is rescored while the curves are being set up: the changes wait for the Compute button (or the answer to the question when the panel closes) */
  const PEND = window.__scorePending = window.__scorePending || { scoring: false, settings: false, commit: {} };
  function pendUI() {
    let b = $('scoreComputeBtn');
    if (!b) {
      b = document.createElement('button'); b.id = 'scoreComputeBtn'; b.textContent = 'Compute changes';
      b.style.cssText = 'position:fixed;top:56px;left:50%;transform:translateX(-50%);z-index:40;padding:5px 12px;font:600 12px sans-serif;background:#2a6fdb;color:#fff;border:0;border-radius:6px;cursor:pointer;display:none';
      b.onclick = () => window.__scoreComputeAll(); document.body.appendChild(b);
    }
    const open = !!($('scoreCfg') && $('scoreCfg').style.display !== 'none');
    b.style.display = (PEND.scoring || PEND.settings) && !open ? 'block' : 'none';   // inside the open popup its own Compute button serves
    const c = $('scoreCfgCompute'); if (c) { const on = PEND.scoring || PEND.settings; c.disabled = !on; c.style.opacity = on ? '1' : '0.45'; c.style.background = on ? '#2a6fdb' : ''; c.style.color = on ? '#fff' : ''; }
  }
  window.__scorePendingUI = pendUI;
  window.__scoreComputeAll = () => {
    const sc = PEND.scoring, st = PEND.settings; PEND.scoring = false; PEND.settings = false; pendUI();
    if (sc && PEND.commit.scoring) PEND.commit.scoring();
    if (st && PEND.commit.settings) PEND.commit.settings();
  };
  window.__scoreAskCompute = () => { if ((PEND.scoring || PEND.settings) && confirm('Compute the changes?')) window.__scoreComputeAll(); };
  function push() { PEND.scoring = true; PEND.commit.scoring = () => { window.__scoreApi.setParams(cur); }; pendUI(); }
  function pushNow() { PEND.scoring = false; pendUI(); clearTimeout(timer); window.__scoreApi.setParams(cur); }
  function plot(name) {
    const sp = cur.curve_specs[name], g = { walk: [0, 2000, 'lin', [0, 500, 1000, 1500, 2000], 'distance (m)'], speed: [0, 150, 'lin', [0, 30, 60, 90, 120, 150], 'speed (km/h)'], headway: [3, 120, 'log', [3, 5, 15, 60, 120], 'headway (min)'] }[name], n = 60;
    const L = 32, R = 8, T = 6, B = 28, W = 250, H = 104, pw = W - L - R, ph = H - T - B, YM = 1.6;
    const px = (x) => L + (g[2] === 'log' ? (Math.log(x) - Math.log(g[0])) / (Math.log(g[1]) - Math.log(g[0])) : (x - g[0]) / (g[1] - g[0])) * pw, py = (y) => T + ph - Math.max(0, Math.min(YM, y)) / YM * ph;
    let pts = '', ax = '';
    for (let i = 0; i < n; i++) {
      const t = i / (n - 1), x = g[2] === 'log' ? Math.exp(Math.log(g[0]) + t * (Math.log(g[1]) - Math.log(g[0]))) : g[0] + t * (g[1] - g[0]);
      pts += (i ? ' ' : '') + px(x).toFixed(1) + ',' + py(Scoring.curveValue(name, sp, x)).toFixed(1);
    }
    [0, 0.5, 1, 1.5].forEach((y) => { ax += '<line x1="' + L + '" x2="' + (L + pw) + '" y1="' + py(y).toFixed(1) + '" y2="' + py(y).toFixed(1) + '" stroke="#eee"/><line x1="' + (L - 3) + '" x2="' + L + '" y1="' + py(y).toFixed(1) + '" y2="' + py(y).toFixed(1) + '" stroke="#888"/><text x="' + (L - 5) + '" y="' + (py(y) + 3).toFixed(1) + '" text-anchor="end" font-size="9" fill="#555">' + y + '</text>'; });
    g[3].forEach((x) => { ax += '<line x1="' + px(x).toFixed(1) + '" x2="' + px(x).toFixed(1) + '" y1="' + (T + ph) + '" y2="' + (T + ph + 3) + '" stroke="#888"/><text x="' + px(x).toFixed(1) + '" y="' + (T + ph + 12) + '" text-anchor="middle" font-size="9" fill="#555">' + x + '</text>'; });
    ax += '<text x="' + (L + pw / 2) + '" y="' + (H - 3) + '" text-anchor="middle" font-size="9" fill="#555">' + g[4] + '</text>';
    return '<svg width="' + W + '" height="' + H + '" style="display:block;margin:2px 0"><rect x="' + L + '" y="' + T + '" width="' + pw + '" height="' + ph + '" fill="none" stroke="#ccc"/>' + ax + '<polyline points="' + pts + '" fill="none" stroke="#2a6fdb" stroke-width="2"/></svg>';
  }
  function slider(id, label, v, lo, hi, step) {
    return '<label style="display:flex;align-items:center;gap:6px;margin:2px 0"><span style="flex:1">' + label + '</span><input type="range" data-k="' + id + '" min="' + lo + '" max="' + hi + '" step="' + step + '" value="' + v + '" style="flex:2">' +
      '<input type="number" data-k="' + id + '" min="' + lo + '" max="' + hi + '" step="' + step + '" value="' + (+v).toFixed(3).replace(/\.?0+$/, '') + '" style="width:64px"></label>';
  }
  function section(name, title) {
    const sp = cur.curve_specs[name], fam = FAMILIES[name], ps = PARAMS[name + '.' + sp.kind] || [];
    let h = '<div class="cfgsec"><div class="cfgt">' + title + '</div>';
    if (Object.keys(fam).length > 1) h += '<select data-k="' + name + '.kind">' + Object.keys(fam).map((k) => '<option value="' + k + '"' + (k === sp.kind ? ' selected' : '') + '>' + fam[k][0] + '</option>').join('') + '</select>';
    if (!(name === 'speed' && sp.kind === 'none')) h += slider(name + '.ref', REF[name][0], sp.ref, REF[name][1], REF[name][2], REF[name][3]);
    ps.forEach((q) => { h += slider(name + '.' + q[0], q[1], sp[q[0]], q[2], q[3], q[4]); });
    if (name === 'headway' && sp.kind === 'pieces') {
      sp.e.forEach((e, i) => { h += slider('headway.e' + i, 'Elasticity ' + (i + 1) + (i < sp.edges.length ? ' (to ' + sp.edges[i] + ' min)' : ' (beyond)'), e, 0, 2.5, 0.01); });
      sp.edges.forEach((e, i) => { h += slider('headway.edge' + i, 'Edge ' + (i + 1) + ' (min)', e, 5, 120, 1); });
    }
    return h + plot(name) + '</div>';
  }
  function modes() {
    const lab = ['Bus', 'Tram', 'Rail'];
    return '<div class="cfgsec"><div class="cfgt">Mode</div>' + [0, 1].map((i) => slider('mrc.' + i, lab[i], cur.mrc[i], 0.1, 1.5, 0.01)).join('') + '<div style="color:#666;margin:2px 0">Rail 1</div></div>';
  }
  function setKey(k, v) {
    const [a, b] = k.split('.');
    if (a === 'mrc') cur.mrc[+b] = v;
    else if (a === 'headway' && /^e\d$/.test(b)) cur.curve_specs.headway.e[+b[1]] = v;
    else if (a === 'headway' && /^edge\d$/.test(b)) cur.curve_specs.headway.edges[+b[4]] = v;
    else if (b === 'kind') cur.curve_specs[a] = Object.assign({ kind: v, ref: cur.curve_specs[a].ref }, JSON.parse(JSON.stringify(FAMILIES[a][v][1])), a === 'speed' ? { top: 150, hi: 150 } : {}, cur.curve_specs[a].max ? { max: cur.curve_specs[a].max } : {});
    else cur.curve_specs[a][b] = v;
  }
  function render() {
    const el = $('scoreCfgBody'); if (!el) return;
    const mc = (() => { const v = window.__scoreCorMaxCols != null ? window.__scoreCorMaxCols : (localStorage.getItem('scoreCorMaxCols') || 100); return +v; })();
    el.innerHTML = section('walk', 'Walk') + section('speed', 'Speed') + section('headway', 'Headway') + modes() +
      '<div class="cfgsec"><label style="display:flex;align-items:center;gap:6px"><span style="flex:1">Census columns in the live correlation (0 = all)</span><input type="number" id="scoreCorMax" min="0" max="1000" step="10" value="' + mc + '" style="width:64px"></label></div>' +
      '<div style="display:flex;gap:6px;margin-top:6px"><button id="scoreCfgCompute" style="font-weight:600">Compute</button><button id="scoreCfgReset">Reset</button><button id="scoreCfgClose">Close</button></div>';
    el.querySelectorAll('input,select').forEach((i) => {
      const on = (e) => {
        const k = i.dataset.k, v = i.tagName === 'SELECT' ? i.value : +i.value;
        if (i.type === 'range') el.querySelectorAll('input[type=number][data-k="' + k + '"]').forEach((n) => { n.value = v; });
        else if (i.type === 'number') el.querySelectorAll('input[type=range][data-k="' + k + '"]').forEach((n) => { n.value = v; });
        setKey(k, v); push();
        if (e.type === 'change') render();   // redraw the plots (and the parameters of a new curve family)
      };
      i.onchange = on; i.oninput = on;
    });
    $('scoreCorMax').onchange = (e) => { const v = Math.max(0, Math.round(+e.target.value) || 0); window.__scoreCorMaxCols = v; try { localStorage.setItem('scoreCorMaxCols', String(v)); } catch (x) { /* no storage */ } window.__statsVersion = (window.__statsVersion || 0) + 1; window.dispatchEvent(new Event('scoringchange')); };
    $('scoreCfgCompute').onclick = () => window.__scoreComputeAll();
    pendUI();
    $('scoreCfgReset').onclick = () => { cur = fitParams(); render(); pushNow(); };   // the defaults are precomputed: at once
    $('scoreCfgClose').onclick = close;
  }
  function open() {
    if (!window.__scoreApi || !window.__scoreApi.presets().length) return;
    if (!cur) cur = fitParams();
    let box = $('scoreCfg');
    if (!box) {
      box = document.createElement('div'); box.id = 'scoreCfg';
      box.style.cssText = 'position:fixed;top:60px;left:50%;transform:translateX(-50%);z-index:1100;width:360px;max-height:80vh;overflow:auto;background:#fff;color:#222;border:1px solid #ccc;border-radius:8px;padding:10px;font:12px/1.4 sans-serif;box-shadow:0 4px 18px rgba(0,0,0,.25)';
      box.innerHTML = '<div style="font-weight:600;font-size:14px;margin-bottom:6px;padding-right:24px">Custom score</div><button id="scoreCfgX" title="Close" style="position:absolute;top:4px;right:6px;border:0;background:none;font:20px/20px sans-serif;color:#666;cursor:pointer;padding:0 4px">&times;</button><div id="scoreCfgBody"></div>';
      document.body.appendChild(box); $('scoreCfgX').onclick = () => close();
      const st = document.createElement('style'); st.textContent = '#scoreCfg .cfgsec{border-top:1px solid #eee;padding:4px 0}#scoreCfg .cfgt{font-weight:600;margin-bottom:2px}html.mapdark #scoreCfg{background:#1b1b1b;color:#e6e6e6;border-color:#444}';
      document.head.appendChild(st);
    }
    box.style.display = 'block'; shown = true; render(); pendUI();
  }
  function close() { const b = $('scoreCfg'); if (b) b.style.display = 'none'; shown = false; pendUI(); if (window.__scoreAskCompute) window.__scoreAskCompute(); }
  document.addEventListener('click', (e) => { if (e.target && e.target.id === 'scoreConfigure') (shown ? close : open)(); });

  /* the curves of the scorings side by side, one at a time (headway, mode, distance, speed, level of service -> share), with their parameters. series: [{name, cur: parameters, map: share mapping | null, band: the range of the curves that explain the shares about as well (share_model.band), hatched | undefined}]; fnSt.what: the one on show */
  window.__scoreCurves = function (el, series, fnSt) {
    const cols = { Fit: '#2b6cb0', Literature: '#d9822b', Custom: '#2e9d5b' };
    const W = 300, H = 168, pl = 44, pb = 32, pt = 12, pr2 = 14, w = fnSt.what;
    let xs = null, xl = '', yl = 'Factor', xlog = false, ymax = 1.1;
    const dash = { Fit: '', Literature: '6,3', Custom: '2,3' };
    series.forEach((q) => {
      const sp = q.cur.curve_specs || {}, c = q.cur; q.f = null; q.pars = [];
      if (!c.curve_specs && c.h_sat != null) {   // the literature scoring: formulas of a few named parameters (score.js), not fitted curves
        const m = 1 + c.v_bonus, kn = Math.pow(c.v_anchor * Math.pow(m - 1, 1 / c.v_n), c.v_n), eps = c.h_p + c.h_q * Math.log(c.h_sat);
        if (w === 'headway') { xs = [3, 120]; xlog = true; xl = 'Headway (min)'; q.f = (x) => (x <= c.h_sat ? 1 : Math.exp(-eps * Math.log(x / c.h_sat) - (c.h_q / 2) * Math.pow(Math.log(x / c.h_sat), 2))); q.pars = [['h_sat', c.h_sat], ['h_p', c.h_p], ['h_q', c.h_q]]; return; }
        if (w === 'speed') { xs = [0, 150]; xl = 'Speed (km/h)'; q.f = (x) => { const vn = Math.pow(Math.max(x, 5), c.v_n); return m * vn / (vn + kn); }; q.pars = [['v_anchor', c.v_anchor], ['v_bonus', c.v_bonus], ['v_n', c.v_n]]; return; }
        if (w === 'distance') { const S = Scoring.prepare(c); xs = [0, 2000]; xl = 'Walk distance (m)'; q.f = (x) => Scoring.walkValue(S, x, 0, 1); q.pars = [['plateau_m', c.plateau_m], ['k', c.k], ['p_shape', c.p_shape]]; return; }
      }
      if (w === 'headway' && sp.headway) { xs = [3, 120]; xlog = true; q.f = (x) => Scoring.curveValue('headway', sp.headway, x); xl = 'Headway (min)'; q.pars = Object.entries(sp.headway).filter(([, v]) => !Array.isArray(v) || v.length < 6); }
      else if (w === 'distance' && sp.walk) { xs = [0, 2000]; q.f = (x) => Scoring.curveValue('walk', sp.walk, x); xl = 'Walk distance (m)'; q.pars = Object.entries(sp.walk); }
      else if (w === 'speed' && sp.speed) { xs = [0, 150]; q.f = (x) => Scoring.curveValue('speed', sp.speed, x); xl = 'Speed (km/h)'; q.pars = Object.entries(sp.speed); }
      else if (w === 'mode') { xs = [0, 3]; q.pars = [['Bus', (q.cur.mrc || [])[0]], ['Tram', (q.cur.mrc || [])[1]], ['Rail', (q.cur.mrc || [])[2]]]; }
      else if (w === 'share' && q.map) { xs = [0, 100]; const m = q.map; ymax = Math.max(ymax === 1.1 ? 0.05 : ymax, Math.ceil(__potEstShare(100, 0, m) * 20) / 20); q.f = (x) => __potEstShare(x, 0, m); xl = 'Level of service'; yl = 'Transit share'; q.pars = [['slope', m.slope], ['base', m.base || 0]]; }
    });
    if (!xs) { fnSt.what = 'headway'; if (w !== 'headway') return window.__scoreCurves(el, series, fnSt); }
    if (w !== 'share') { let top = 1; series.forEach((q) => { if (w === 'mode') q.pars.forEach((p) => { top = Math.max(top, p[1] || 0); }); if (q.f && xs) for (let i = 0; i <= 40; i++) { const t = i / 40, y = q.f(xlog ? Math.exp(Math.log(xs[0]) + t * Math.log(xs[1] / xs[0])) : xs[0] + t * (xs[1] - xs[0])); if (isFinite(y)) top = Math.max(top, y); } const b = (q.band || {})[w === 'distance' ? 'walk' : w]; if (b) top = Math.max(top, ...(w === 'mode' ? b.flat() : b[2])); }); ymax = Math.ceil(top * 4 - 0.02) / 4; }
    const opt = (v, t) => '<option value="' + v + '"' + (fnSt.what === v ? ' selected' : '') + '>' + t + '</option>';
    const fmt = (v) => (typeof v === 'number' ? (Math.abs(v) >= 100 ? v.toFixed(0) : +v.toPrecision(3)) : Array.isArray(v) ? '[' + v.map((q) => (typeof q === 'number' ? +q.toPrecision(3) : q)).join(', ') + ']' : String(v));
    let svg = '';
    if (xs) {
      const px = (x) => pl + (xlog ? (Math.log(x) - Math.log(xs[0])) / (Math.log(xs[1]) - Math.log(xs[0])) : (x - xs[0]) / (xs[1] - xs[0])) * (W - pl - pr2), py = (y) => H - pb - Math.min(1, Math.max(0, y / ymax)) * (H - pb - pt);
      let body = '';
      series.forEach((q) => {   // under the curves: the hatched band of every fitted one
        const b = (q.band || {})[w === 'distance' ? 'walk' : w]; if (!b || w === 'mode') return; const at = (ys) => b[0].map((x, i) => [x, ys[i]]).filter((v) => v[0] >= xs[0] && v[0] <= xs[1]).map((v) => px(v[0]).toFixed(1) + ',' + py(v[1]).toFixed(1));
        body += '<defs><pattern id="scBand' + q.name + '" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="5" height="5" fill="' + cols[q.name] + '" fill-opacity="0.12"/><line x1="0" y1="0" x2="0" y2="5" stroke="' + cols[q.name] + '" stroke-opacity="0.45" stroke-width="1.4"/></pattern></defs><polygon class="scBand" points="' + at(b[1]).concat(at(b[2]).reverse()).join(' ') + '" fill="url(#scBand' + q.name + ')"/>';
      });
      series.forEach((q, si) => {
        if (q.f) { let d = ''; for (let i = 0; i <= 80; i++) { const t = i / 80, x = xlog ? Math.exp(Math.log(xs[0]) + t * (Math.log(xs[1]) - Math.log(xs[0]))) : xs[0] + t * (xs[1] - xs[0]); d += (i ? 'L' : 'M') + px(x).toFixed(1) + ',' + py(q.f(x)).toFixed(1); }
          body += '<path d="' + d + '" fill="none" stroke="' + cols[q.name] + '" stroke-width="2"' + (dash[q.name] ? ' stroke-dasharray="' + dash[q.name] + '"' : '') + '/>'; }
        else q.pars.forEach(([n, v], i) => { if (v == null) return; const bw = 46 / series.length, x0 = pl + 20 + i * 80 + si * bw; body += '<rect x="' + x0.toFixed(1) + '" y="' + py(v).toFixed(1) + '" width="' + (bw - 1).toFixed(1) + '" height="' + (H - pb - py(v)).toFixed(1) + '" fill="' + cols[q.name] + '" rx="2"/><text x="' + (x0 + (bw - 1) / 2).toFixed(1) + '" y="' + (py(Math.max(v, ...((q.band || {}).mode || []).map((x) => x[i]))) - 3).toFixed(1) + '" font-size="' + (series.length > 2 ? 6 : 8) + '" text-anchor="middle" fill="#444">' + (+v).toFixed(2) + '</text>'; const e = ((q.band || {}).mode || []).map((x) => x[i]), xm = (x0 + (bw - 1) * 0.8).toFixed(1); if (e.length && e[1] - e[0] > 0.005) body += '<path class="scBand" d="M' + xm + ',' + py(e[0]).toFixed(1) + 'V' + py(e[1]).toFixed(1) + 'm-2.5,0h5M' + (xm - 2.5) + ',' + py(e[0]).toFixed(1) + 'h5" stroke="#333" stroke-width="1" fill="none"/>'; if (si === 0) body += '<text x="' + (pl + 20 + i * 80 + 23) + '" y="' + (H - pb + 13) + '" font-size="10" text-anchor="middle" fill="#444">' + n + '</text>'; });
      });
      const xt = xlog ? [3, 5, 15, 60, 120] : w === 'mode' ? [] : w === 'speed' ? [0, 30, 60, 90, 120, 150] : [0, 0.25, 0.5, 0.75, 1].map((q) => xs[0] + q * (xs[1] - xs[0])), yt = w === 'share' ? ((st) => Array.from({ length: Math.floor(ymax / st + 1e-6) + 1 }, (_, i) => i * st))([0.01, 0.02, 0.05, 0.1, 0.2].find((q) => ymax / q <= 7) || 0.2) : Array.from({ length: Math.round(ymax * 4) + 1 }, (_, i) => i / 4);
      svg = '<svg width="100%" viewBox="0 0 ' + W + ' ' + H + '" style="max-width:560px"><line x1="' + pl + '" y1="' + (H - pb) + '" x2="' + (W - pr2) + '" y2="' + (H - pb) + '" stroke="#999"/><line x1="' + pl + '" y1="' + pt + '" x2="' + pl + '" y2="' + (H - pb) + '" stroke="#999"/>' +
        xt.map((x) => '<text x="' + px(x).toFixed(1) + '" y="' + (H - pb + 12) + '" font-size="9" text-anchor="middle" fill="#555">' + fmt(x) + '</text>').join('') +
        yt.map((y) => '<line x1="' + pl + '" y1="' + py(y).toFixed(1) + '" x2="' + (W - pr2) + '" y2="' + py(y).toFixed(1) + '" stroke="#eee"/><text x="' + (pl - 4) + '" y="' + (py(y) + 3).toFixed(1) + '" font-size="9" text-anchor="end" fill="#555">' + (w === 'share' ? +(100 * y).toFixed(1) + '%' : +y.toFixed(2)) + '</text>').join('') +
        '<text x="9" y="' + (pt + H - pb) / 2 + '" font-size="9" text-anchor="middle" fill="#444" transform="rotate(-90 9 ' + (pt + H - pb) / 2 + ')">' + yl + '</text>' +
        body + '<text x="' + ((pl + W - pr2) / 2) + '" y="' + (H - 5) + '" font-size="9" text-anchor="middle" fill="#444">' + xl + '</text></svg>';
    }
    const leg = series.map((q) => '<span style="display:inline-flex;align-items:center;gap:4px"><svg width="22" height="8"><line x1="0" y1="4" x2="22" y2="4" stroke="' + cols[q.name] + '" stroke-width="2"' + (dash[q.name] ? ' stroke-dasharray="' + dash[q.name] + '"' : '') + '/></svg>' + q.name + '</span>').join('');
    const pars = series.map((q) => '<div style="display:flex;flex-wrap:wrap;gap:2px 12px;margin-top:2px"><b style="color:' + cols[q.name] + '">' + q.name + '</b>' + q.pars.filter(([, v]) => v !== null && (typeof v !== 'object' || Array.isArray(v))).map(([n, v]) => '<span><span style="color:#777">' + n + '</span> ' + fmt(v) + '</span>').join('') + '</div>').join('');
    const anyMap = series.some((q) => q.map);
    el.innerHTML = '<div style="display:flex;gap:8px;margin-bottom:4px;font:12px sans-serif;align-items:flex-end"><label style="flex:1">Curve<select id="scoreFnSel" style="width:100%">' + opt('headway', 'Headway') + opt('mode', 'Mode') + opt('distance', 'Walk') + opt('speed', 'Speed') + (anyMap ? opt('share', 'Level of service → share') : '') + '</select></label></div>' + svg +
      '<div style="font:12px sans-serif;display:flex;gap:12px;margin-top:2px">' + leg + '</div><div style="font:12px sans-serif;color:#444">' + pars + '</div>';
    const fs = el.querySelector('#scoreFnSel'); if (fs) fs.addEventListener('change', (e) => { fnSt.what = e.target.value; window.__scoreCurves(el, series, fnSt); });
  };
})();
