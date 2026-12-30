/* The transit share of each city by its mean level of service, all the cities in one graph (Transit share tab of the city pages and of the worldwide map): the same service is used more in one place than in another.
 * window.__shareCurves(element, rows, me, nameOf, scoring, pointsUrl): rows carry `curve` {Fit | Literature: [[level, share], ...]} (scoring/map_data.py) and los_<scoring>, observed: where the city is today (the
 * large dot). pointsUrl: share_points.json (scoring/share_points.py), the areas with a real transit share behind the fit (the small dots, sized by their weight in the fit of the city's curve). Every city has its own colour; the buttons below the graph switch
 * cities on and off (window.__pickToggle); a click on a curve or its name brings it to the front.
 * `where` of the file ({city: [[text, lon, lat] per area]}): where each area is (web/area_names.py), for the card of its dot (dotcard.js).
 * Under both graphs: how many points of transit share go with 10 more points of level of service in each group (share_response.js). `by` of the file: the groupings beside the city.
 * window.__shareDots(element, url, scoring, mapping): the same graph for one country, with one curve and the colour chosen by the reader.
 * window.__shareTab(draw): the Transit share tab, before the Scoring one; draw(element) fills it whenever it is opened. */
/* A click on one of a row of on/off buttons (`off`: the Set of those switched off, `all`: every key): with everything on it leaves only the clicked one, on the only one left it brings all back, else it switches it. */
window.__pickToggle = function (off, all, k) {
  const on = all.filter((a) => !off.has(a));
  if (on.length === all.length) all.forEach((a) => { if (a !== k) off.add(a); });
  else if (on.length === 1 && on[0] === k) off.clear();
  else if (!off.delete(k)) off.add(k);
};
(function () {
  'use strict';
  const W = 420, H = 290, L = 40, T = 20, B = 36, INK = '#5c6875';
  const COLORS = ['#2a6fdb', '#e07b00', '#1a9850', '#c2255c', '#7b4fc9', '#b8860b', '#0fa3b1', '#e0569b', '#9c6b4e', '#6b8e23', '#5c6875', '#d64933'];
  const SIZES = [0.45, 0.7, 1, 1.4, 1.9, 2.6];   // diameters of the dots: the surface follows the weight of the area in the fit of the curve, 1 = the mean weight
  const sizeOf = (w) => { const d = Math.sqrt(Math.max(0, w)); let k = 0; for (let i = 1; i < SIZES.length; i++) if (Math.abs(SIZES[i] - d) < Math.abs(SIZES[k] - d)) k = i; return k; };
  const state = {}, files = {};
  function load(url, again) {
    if (!url) return null; if (files[url]) return files[url].data;
    const e = files[url] = { data: null }; fetch(url).then((r) => (r.ok ? r.json() : null)).then((d) => { e.data = d; if (d) setTimeout(again, 0); }).catch(() => 0); return null;
  }
  /* The graph. groups: [{c: key, name, col, m: its own curve | null, los, sh: its average, p: [level, share, weight (1 = the mean), ...] of its areas, est: Set of the areas whose share is converted (hollow)}];
   * o: {title, key: the graph's memory, curve: one curve for all, me: the group in front at first, tools: html above the plot} */
  function plot(el, groups, o, again) {
    const st = state[o.key] || (state[o.key] = { off: new Set() }), off = st.off, own = groups.some((q) => q.m), R = own ? 118 : 12, C = groups.filter((q) => !off.has(q.c)), want = st.pick === undefined ? o.me : st.pick, cur = C.some((q) => q.c === want) ? want : null;
    let most = 0.1; C.forEach((q) => { q.end = q.m ? q.m[q.m.length - 1][1] : 0; most = Math.max(most, q.end, q.sh || 0); for (let i = 1; i < q.p.length; i += 3) if (q.p[i] > most) most = q.p[i]; }); (o.curve || []).forEach((v) => { most = Math.max(most, v[1]); });
    const top = Math.min(1, Math.ceil(most * 10 - 1e-6) / 10), px = (x) => L + Math.min(100, x) / 100 * (W - L - R), py = (y) => H - B - y / top * (H - B - T);
    const lab = own ? C.slice().sort((a, b) => b.end - a.end) : []; let y0 = T - 9; lab.forEach((q) => { q.y = Math.max(py(q.end), y0 + 13); y0 = q.y; }); let y1 = H - B + 6; for (let i = lab.length - 1; i >= 0; i--) { lab[i].y = Math.min(lab[i].y, y1); y1 = lab[i].y - 13; }   // names one below the other
    const d = (m) => m.map((v, i) => (i ? 'L' : 'M') + px(v[0]).toFixed(1) + ' ' + py(v[1]).toFixed(1)).join('');
    const order = C.slice().sort((a, b) => (a.c === cur) - (b.c === cur)), dim = (q) => cur !== null && q.c !== cur;
    const path = (t, col, w, op) => (t ? '<path d="' + t + '" fill="none" stroke="' + col + '" stroke-linecap="round" stroke-width="' + w + '" stroke-opacity="' + op + '" pointer-events="none"/>' : '');
    const dots = (q) => { const few = q.p.length < 300, full = SIZES.map(() => ''), part = SIZES.map(() => '');   // one path of round points per size: quick with thousands
      for (let i = 0; i < q.p.length; i += 3) { const t = 'M' + px(q.p[i]).toFixed(1) + ' ' + py(q.p[i + 1]).toFixed(1) + 'h0', k = sizeOf(q.p[i + 2]); if (q.est && q.est.has(i / 3)) part[k] += t; else full[k] += t; }
      let h = ''; for (let k = SIZES.length - 1; k >= 0; k--) { const w = (few ? 4.6 : 3) * SIZES[k]; h += path(full[k], q.col, w.toFixed(1), dim(q) ? 0.16 : few ? 0.7 : 0.4) + path(part[k], q.col, (w + 1.6).toFixed(1), dim(q) ? 0.16 : 0.9) + path(part[k], '#fff', Math.max(1, w - 1).toFixed(1), 1); }
      return h; };
    const one = (q) => { const on = q.c === cur;
      return '<g data-c="' + q.c + '" style="cursor:pointer" opacity="' + (dim(q) ? 0.45 : 1) + '">' + (q.m ? '<path d="' + d(q.m) + '" fill="none" stroke="#000" stroke-opacity="0" stroke-width="10"/><path d="' + d(q.m) + '" fill="none" stroke="' + q.col + '" stroke-width="' + (on ? 3 : 1.6) + '" stroke-linejoin="round"/>' +
        '<path d="M' + px(100) + ' ' + py(q.end).toFixed(1) + 'L' + (px(100) + 8) + ' ' + q.y.toFixed(1) + '" stroke="' + q.col + '" stroke-width="1" fill="none"/>' : '') +
        (q.los != null && q.sh != null ? '<circle cx="' + px(q.los).toFixed(1) + '" cy="' + py(q.sh).toFixed(1) + '" r="' + (on ? 6.5 : 5) + '" fill="' + q.col + '" stroke="#fff" stroke-width="1.8"/>' : '') +
        (q.m ? '<text x="' + (px(100) + 11) + '" y="' + (q.y + 3.5).toFixed(1) + '" font-size="11"' + (on ? ' font-weight="700"' : '') + ' fill="' + INK + '">' + q.name + '</text><text x="' + W + '" y="' + (q.y + 3.5).toFixed(1) + '" font-size="10.5" text-anchor="end" fill="' + INK + '">' + Math.round(100 * q.end) + '%</text>' : '') + '</g>'; };
    const mid = (q) => { let a = 0, x = 0, y = 0; for (let i = 0; i < q.p.length; i += 3) { a += q.p[i + 2]; x += q.p[i + 2] * q.p[i]; y += q.p[i + 2] * q.p[i + 1]; } return a > 0 ? [x / a, y / a] : null; };
    const trend = (q) => {   // the observed line of a group: the slope of its bar below, through its mean, as far as its areas go
      if (q.m || !q.place || !window.ShareResponse) return ''; const x = [], y = [], w = []; for (let i = 0; i < q.p.length; i += 3) { x.push(q.p[i]); y.push(q.p[i + 1]); w.push(q.p[i + 2]); }
      const s = ShareResponse.slope(x, y, w, q.place), c = mid(q); if (!c || !ShareResponse.known(s)) return ''; const k = s.value / 1000, v = x.slice().sort((a, b) => a - b); let a = v[Math.floor(0.01 * v.length)], b = v[Math.ceil(0.99 * v.length) - 1];
      if (k > 0) { a = Math.max(a, c[0] - c[1] / k); b = Math.min(b, c[0] + (top - c[1]) / k); } const t = 'M' + [a, b].map((u) => px(u).toFixed(1) + ' ' + py(c[1] + k * (u - c[0])).toFixed(1)).join('L');
      return path(t, '#fff', q.c === cur ? 6 : 4.5, dim(q) ? 0.3 : 0.8) + path(t, q.col, q.c === cur ? 3.4 : 2.4, dim(q) ? 0.4 : 1); };
    const trends = order.map(trend).join('');
    const yt = [], step = top > 0.5 ? 0.2 : top > 0.2 ? 0.1 : 0.05; for (let y = 0; y <= top + 1e-9; y += step) yt.push(y);
    const btn = 'display:inline-flex;align-items:center;gap:5px;font:12px/1 inherit;min-height:30px;padding:0 10px;border:1px solid rgba(110,125,145,.45);border-radius:15px;background:transparent;color:inherit;cursor:pointer', roll = (el.querySelector('[data-groups]') || {}).scrollTop || 0;
    el.innerHTML = (o.tools || '') + '<div style="position:relative;max-width:560px"><svg viewBox="0 0 ' + W + ' ' + H + '" style="display:block;width:100%;font-family:inherit" role="img" aria-label="' + o.title + '">' +
      yt.map((y) => '<line x1="' + L + '" x2="' + px(100) + '" y1="' + py(y).toFixed(1) + '" y2="' + py(y).toFixed(1) + '" stroke="rgba(110,125,145,.22)"/><text x="' + (L - 6) + '" y="' + (py(y) + 3.5).toFixed(1) + '" font-size="10.5" text-anchor="end" fill="' + INK + '">' + Math.round(100 * y) + '%</text>').join('') +
      [0, 25, 50, 75, 100].map((x) => '<text x="' + px(x) + '" y="' + (H - B + 15) + '" font-size="10.5" text-anchor="' + (x === 100 ? 'end' : 'middle') + '" fill="' + INK + '">' + x + '</text>').join('') +
      '<text x="' + (L + px(100)) / 2 + '" y="' + (H - 5) + '" font-size="11" text-anchor="middle" fill="' + INK + '">Level of service</text><text transform="rotate(-90)" x="' + -(T + H - B) / 2 + '" y="10" font-size="11" text-anchor="middle" fill="' + INK + '">Transit share</text>' + (window.__modeSplit ? __modeSplit.axis(4, 1) : '') +
      order.map(dots).join('') + (o.curve ? '<path d="' + d(o.curve) + '" fill="none" stroke="#fff" stroke-width="5" stroke-opacity=".75" pointer-events="none"/><path d="' + d(o.curve) + '" fill="none" stroke="#1f2937" stroke-width="2.6" pointer-events="none"/>' : '') + trends + order.map(one).join('') +
      '</svg></div>' + (o.curve || trends ? '<div style="display:flex;align-items:center;gap:4px 14px;font-size:11px;opacity:.8;margin-top:2px">' + [[o.curve, '#1f2937', 'Model'], [trends, 'linear-gradient(90deg,' + C.slice(0, 3).map((q, i, a) => q.col + ' ' + 100 * i / a.length + '%,' + q.col + ' ' + 100 * (i + 1) / a.length + '%').join(',') + ')', 'Observed']].map(([on, bg, t]) => (on ? '<span style="display:flex;align-items:center;gap:6px"><i style="display:inline-block;width:18px;height:3px;border-radius:2px;background:' + bg + '"></i><span>' + t + '</span></span>' : '')).join('') + '</div>' : '') +
      (groups.length > MANY ? '<input type="search" data-find autocomplete="off" placeholder="Search..." value="' + String(st.find || '').replace(/[&"<]/g, '') + '" style="display:block;width:100%;max-width:560px;box-sizing:border-box;min-height:32px;margin-top:8px;padding:4px 8px;font:inherit">' : '') +
      '<div data-groups style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;max-width:560px;max-height:176px;overflow:auto">' +
      [['1', 'All', C.length === groups.length], ['0', 'None', !C.length]].map(([v, t, is]) => '<button type="button" data-all="' + v + '" style="' + btn + ';font-weight:650' + (is ? ';opacity:.5" disabled' : '"') + '>' + t + '</button>').join('') +
      groups.filter((q) => groups.length <= MANY || (st.find ? plain(q.name).includes(plain(st.find)) : q.p.length / 3 >= FEW)).map((q) => { const on = !off.has(q.c); return '<button type="button" data-t="' + q.c + '" aria-pressed="' + on + '" style="' + btn + (on ? '' : ';opacity:.5') + '"><span style="width:10px;height:10px;border-radius:50%;box-sizing:border-box;border:2px solid ' + q.col + ';background:' + (on ? q.col : 'transparent') + '"></span>' + q.name + '</button>'; }).join('') + '</div>';
    el.querySelector('[data-groups]').scrollTop = roll; const find = el.querySelector('[data-find]');
    if (find) find.addEventListener('input', () => { clearTimeout(st.wait); st.wait = setTimeout(() => { st.find = find.value.trim(); again(); const n = el.querySelector('[data-find]'); if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); } }, 250); });
    el.querySelectorAll('[data-t]').forEach((b) => b.addEventListener('click', () => { const c = b.dataset.t; window.__pickToggle(off, groups.map((q) => q.c), c); again(); const n = el.querySelector('[data-t="' + c + '"]'); if (n) n.focus({ preventScroll: true }); }));
    el.querySelectorAll('[data-all]').forEach((b) => b.addEventListener('click', () => { const all = b.dataset.all === '1'; off.clear(); if (!all) groups.forEach((q) => off.add(q.c)); again(); }));
    el.querySelectorAll('[data-c]').forEach((g) => g.addEventListener('click', () => { st.pick = cur === g.dataset.c ? null : g.dataset.c; again(); }));
    window.__dotCard(el.querySelector('svg'), (x, y) => {   // the dot nearest to the pointer: a group's average before an area
      let best = null, bd = 49;
      const see = (q, a, b, gain, est, i) => { const dx = px(a) - x, dy = py(b) - y, e = (dx * dx + dy * dy) / gain; if (e < bd) { bd = e; best = [q, a, b, est, i]; } };
      order.forEach((q) => { for (let i = 0; i < q.p.length; i += 3) see(q, q.p[i], q.p[i + 1], dim(q) ? 0.6 : 1, q.est && q.est.has(i / 3), i / 3); if (q.los != null && q.sh != null) see(q, q.los, q.sh, 4); });
      if (!best) return null; const [q, a, b, est, i] = best, at = i === undefined ? null : (q.at || [])[i] || null;
      return { x: px(a), y: py(b), color: q.col, text: q.name + ' · ' + a.toFixed(1) + ' → ' + (est ? '~' : '') + (100 * b).toFixed(1) + '%', where: at && at[0], lon: at ? at[1] : null, lat: at ? at[2] : null, city: q.c };
    });
  }
  const pick = (list, g) => '<label style="display:flex;align-items:center;gap:8px;margin:0 0 6px;font-size:12px">Color by<select data-by style="flex:1;max-width:260px">' + list.map((q) => '<option value="' + q.key + '"' + (q === g ? ' selected' : '') + '>' + q.name + '</option>').join('') + '</select></label>';
  const listen = (el, again) => el.querySelector('[data-by]').addEventListener('change', (e) => { by = e.target.value; again(); });
  /* the bars of the groups that are switched on; line(place): the slope of the line of a place; g: the grouping */
  const answer = (el, G, key, line, g, o) => { if (window.__shareResponse) window.__shareResponse(el, G.filter((q) => !state[key].off.has(q.c)), line, g.name, Object.assign({ find: state[key].find }, o)); };
  const MANY = 14, FEW = 12;   // more groups than MANY: only those with FEW areas have a button, the others appear when searched
  const plain = (s) => String(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  /* the lines of several cities as one: their mean, each with the weight of its areas in the graph */
  const meanLine = (G) => { const C = G.filter((q) => q.m && q.p.length); if (!C.length) return null; const w = C.map((q) => { let s = 0; for (let i = 2; i < q.p.length; i += 3) s += q.p[i]; return s; }), all = w.reduce((a, b) => a + b, 0); return all > 0 ? C[0].m.map((v, i) => [v[0], C.reduce((a, q, k) => a + w[k] * q.m[i][1], 0) / all]) : null; };
  let by = null;
  /* The tab: made once, its button before that of the scoring; the rows about the level and the area shown do not apply to it. Returns its element, or null while the panel or the scoring's button is not there */
  window.__shareTab = function (draw) {
    let el = document.getElementById('scoreShare'); if (el) return el;
    const next = ['scoring_all', 'scoring', 'discretization'].map((k) => document.querySelector('.statsTabBtn[data-tab="' + k + '"]')).find((b) => b); if (!next) return null;
    const bar = next.parentNode, btn = document.createElement('button'), panel = document.createElement('div'), st = document.createElement('style');
    btn.className = 'statsTabBtn'; btn.setAttribute('data-tab', 'share'); btn.textContent = 'Transit share'; if (window.__modeSplit) { __modeSplit.style(); btn.insertAdjacentHTML('beforeend', '<span class="msi">' + __modeSplit.icon + '</span>'); } bar.insertBefore(btn, next);
    panel.id = 'statsTab_share'; panel.className = 'statsTabPanel'; panel.style.display = 'none'; panel.innerHTML = '<div id="scoreShare"></div>'; bar.parentNode.appendChild(panel); el = panel.firstChild;
    st.textContent = '.shareHide{display:none !important}'; document.head.appendChild(st);
    bar.addEventListener('click', (e) => { const t = e.target.closest('.statsTabBtn'); if (t) ['scopeBar', 'extCensusRow', 'statsAreaBtnRow'].forEach((id) => { const r = document.getElementById(id); if (r) r.classList.toggle('shareHide', t === btn); }); });
    btn.addEventListener('click', () => {
      window.__statsTab = 'share';
      document.querySelectorAll('.statsTabBtn').forEach((b) => b.classList.toggle('active', b === btn));
      document.querySelectorAll('.statsTabPanel').forEach((p) => { p.style.display = p === panel ? 'block' : 'none'; });
      draw(el);
    });
    return el;
  };
  /* Whose areas the graph shows: one city (at first the one of the page) or all of them; the groups of a census variable are then those inside that city */
  const scopes = (G, now) => '<label style="display:flex;align-items:center;gap:8px;margin:0 0 6px;font-size:12px">Areas of<select data-scope style="flex:1;max-width:260px"><option value=""' + (now ? '' : ' selected') + '>All cities</option>' + G.map((q) => '<option value="' + q.c + '"' + (q.c === now ? ' selected' : '') + '>' + q.name + '</option>').join('') + '</select></label>';
  let scope = null;
  window.__shareCurves = function (el, rows, me, nm, sc, url) {
    if (!el) return; const again = () => { if (el.isConnected) window.__shareCurves(el, rows, me, nm, sc, url); }, F = load(url, again) || {}, D = F[sc] || {}, N = F.where || {};
    const all = rows.filter((r) => r.curve && r.curve[sc]).map((r, i) => ({ c: r.city, name: nm(r.city), col: COLORS[i % COLORS.length], m: r.curve[sc], los: r['los_' + sc.toLowerCase()], sh: r.observed != null ? r.observed : r['share_' + sc.toLowerCase()], p: D[r.city] || [], at: N[r.city] }));
    if (all.length < 2) { el.innerHTML = ''; return; }
    if (scope === null) scope = me || ''; const one = all.some((q) => q.c === scope) ? scope : '', G = one ? all.filter((q) => q.c === one) : all, name = one ? G[0].name : 'All cities';
    const holds = (g) => (one ? new Set((g.of[one] || []).filter((k) => k >= 0)).size > 1 : Object.values(g.of).filter((o) => o.some((k) => k >= 0)).length > 1), list = [{ key: 'city', name: one ? 'None' : 'City' }].concat((F.by || []).filter(holds)), g = list.find((q) => q.key === by) || list[0];
    const line = (c) => { const m = (rows.find((r) => r.city === c) || { curve: {} }).curve[sc]; return m && m.length > 1 ? (m[1][1] - m[0][1]) / (m[1][0] - m[0][0]) : null; }, tools = scopes(all, one) + (F.by && list.length > 1 ? pick(list, g) : ''), titled = (t) => ({ name: one ? name + (t ? ' · ' + t : '') : t });
    if (!g.of) { const model = one ? G[0].m : null; G.forEach((q) => { q.place = Array(q.p.length / 3).fill(q.c); if (one) q.m = null; }); plot(el, G, { title: 'Transit share by level of service in each city', key: 'cities' + one, me: one ? '' : me, tools, curve: model }, again); answer(el, G, 'cities' + one, line, titled(one ? '' : g.name), { ofPlaces: true }); }
    else {
      const K = g.names.map((name, i) => ({ c: String(i), name, col: g.colors[i], p: [], at: [], place: [] }));
      G.forEach((q) => (g.of[q.c] || []).forEach((k, i) => { const t = K[k]; if (!t) return; t.p.push(q.p[3 * i], q.p[3 * i + 1], q.p[3 * i + 2]); t.at.push((q.at || [])[i] || null); t.place.push(q.c); }));
      const U = K.filter((q) => q.p.length), key = 'cities ' + one + ' ' + g.key; plot(el, U, { title: 'Transit share by level of service', key, tools, curve: meanLine(G.filter((q) => (g.of[q.c] || []).some((k) => k >= 0))) }, again); answer(el, U, key, line, titled(g.name), one ? {} : { placeName: nm, total: all.length });
    }
    if (el.querySelector('[data-by]')) listen(el, again);
    el.querySelector('[data-scope]').addEventListener('change', (e) => { scope = e.target.value; again(); });
  };
  /* A country: one curve and the areas of its surveys, coloured by one of the groupings of the file (transitlos.country.share_points): {areas: {share, people, weight, converted, los: {scoring: []}}, by: [{key, name, names, of, colors}]} */
  window.__shareDots = function (el, url, sc, mapping) {
    if (!el) return; const again = () => { if (el.isConnected) window.__shareDots(el, url, sc, mapping); }, D = load(url, again), A = D && D.areas; if (!A || !A.los[sc]) { el.innerHTML = ''; return; }
    const g = D.by.find((q) => q.key === by) || D.by[0], G = g.names.map((name, i) => ({ c: String(i), name, col: (g.colors || [])[i] || 'hsl(' + Math.round(i * 137.508) % 360 + ',' + [68, 48, 80][i % 3] + '%,' + [42, 56, 34][(i >> 1) % 3] + '%)', p: [], at: [], est: new Set(), w: 0, x: 0, y: 0 }));
    g.of.forEach((k, i) => { const q = G[k], w = A.people[i], x = A.los[sc][i], y = A.share[i]; if (!q) return; if (A.converted[i]) q.est.add(q.p.length / 3); q.p.push(x, y, A.weight ? A.weight[i] : 1); q.at.push(A.where ? A.where[i] : null); q.w += w; q.x += w * x; q.y += w * y; });
    G.forEach((q) => { if (q.w > 0) { q.los = q.x / q.w; q.sh = q.y / q.w; } });
    const curve = mapping ? Array.from({ length: 51 }, (_, i) => [2 * i, window.__potEstShare(2 * i, 0, mapping)]) : null;   // stats_potential.js
    const U = G.filter((q) => q.p.length), key = 'dots ' + g.key; const P = D.by[0]; U.forEach((q) => { q.place = []; }); g.of.forEach((k, i) => { if (G[k]) G[k].place.push(P.of[i]); });
    plot(el, U, { title: 'Transit share by level of service', key, curve, tools: pick(D.by, g) }, again); answer(el, U, key, () => (mapping ? mapping.slope / 100 : null), g, { placeName: (k) => P.names[k], total: P.names.length + (D.without || []).length, ofPlaces: g === P, none: g === P ? D.without : [] }); listen(el, again);
  };
})();
