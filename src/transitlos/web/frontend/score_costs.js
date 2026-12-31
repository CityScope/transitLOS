/* Costs of the edits of the map editor: what a line added, a line deleted or a headway / speed / mode / stops change does to the operating cost, the construction
 * (set-up) cost and the annual value of the network. The rates come from the city's `web/<city>/costs_rates.json` (transitlos.costs.network.client_rates):
 * per mode operating cost per vehicle hour and km, construction per route km and per stop, vehicles, maintenance. Money: real (market USD), price adjusted
 * (purchasing power parity USD) or income adjusted (mean yearly incomes of the region).
 *
 *   window.__scoreCosts.html(E)       the panel section (a table of the three measures and the money select), '' when nothing is edited
 *   window.__scoreCosts.byPlace(E)    national map: Map(municipality -> {vkm, veh, build}) of what the edits change, a line shared by the people it serves; null until the rates are here
 *   window.__scoreCosts.bind(el, fn)  wires the money select (fn re-renders the panel)
 */
(function () {
  const CFG = window.SCORE_CFG || {};
  if (!CFG.base && !window.NATION_CFG) return;
  let R = null, placeOfStop = null, served = null, money = 'real';
  const RANK_MODE = ['bus', 'tram', 'metro'];     // the editor's modes: 0 bus, 1 tram, 2 rail (a rail route longer than 30 km is regional rail)
  const modeOf = (rank, km) => (rank === 2 && km > 30 ? 'rail' : RANK_MODE[rank] || 'bus');
  const hav = (a, b) => { const r = Math.PI / 180, dl = (b[0] - a[0]) * r, dp = (b[1] - a[1]) * r, x = Math.sin(dp / 2) ** 2 + Math.cos(a[1] * r) * Math.cos(b[1] * r) * Math.sin(dl / 2) ** 2; return 12742 * Math.asin(Math.sqrt(x)); };
  const lenKm = (coords) => { let s = 0; for (let i = 1; i < (coords || []).length; i++) s += hav(coords[i - 1], coords[i]); return s; };

  function load() {
    if (R !== null) return;
    const api = window.__scoreApi, area = api && api.area && api.area();
    if (!area || !area.meta) return;                       // the page has not loaded its area yet: try again
    R = false;
    const folder = CFG.base ? CFG.base + (area.meta.name || '') + '/' : area.path;
    fetch(folder + 'costs_rates.json').then((r) => (r.ok ? r.json() : null)).then(async (j) => {
      if (j && j.places) placeOfStop = new Uint16Array(await new Response((await fetch(folder + 'stop_place.bin.gz')).body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());   // a country: the municipality of every stop
      if (placeOfStop) served = await new Response((await fetch(folder + 'line_places.json.gz')).body.pipeThrough(new DecompressionStream('gzip'))).json();   // and who every line and stop serves (country/scenarios.py)
      R = j || false; if (again) again();
    }).catch((e) => { console.warn('costs', e); R = false; });
  }
  setInterval(load, 1500);

  /* a country has the works of every unit (the mix of tunnels, bridges and tracks at grade differs): those of the unit where the line has most of its stops */
  const placeOf = (E, s) => placeOfStop[known(E, s)];
  function known(E, s) {
    if (s < placeOfStop.length) return s;
    const p = E.lonlatOf(s), ll = E.lonlatOf; let best = 0, bd = Infinity; for (let i = 0; i < placeOfStop.length; i++) { const q = ll(i), d = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2; if (d < bd) { bd = d; best = i; } }   // a stop added by the reader: as the nearest one
    return best;
  }
  function unitOf(E, st) {
    if (!R.units || !placeOfStop) return null; const n = {}; let best = null;
    for (const s of st) { const u = R.unit_of[placeOf(E, s)]; n[u] = (n[u] || 0) + 1; if (best === null || n[u] > n[best]) best = u; } return best === null ? null : R.units[best];
  }
  /* the yearly service, the infrastructure and the money of one route state: {ops, maint, build, annual} in purchasing power parity USD */
  function state(s) {
    if (!s || s.trips <= 0 && s.km <= 0) return { ops: 0, maint: 0, build: 0, annual: 0, vkm: 0, veh: 0 };
    const own = s.unit && s.unit[s.mode], r = own ? Object.assign({}, R.modes[s.mode], own) : R.modes[s.mode], dayTrips = s.trips * (R.day_hours / R.window_hours), kmDay = dayTrips * s.km, hDay = s.v > 0 ? kmDay / s.v : 0;
    const ops = hDay * R.year_factor * r.op_hour + kmDay * R.year_factor * r.op_km, maint = s.mode === 'bus' ? 0 : s.km * r.maint_km;
    const veh = hDay / r.hours_per_vehicle_day, infra = s.km * r.build_km, stops = s.stops * r.build_stop;
    const build = infra + stops + veh * r.vehicle;
    return { vkm: kmDay, veh, vehicles: veh * r.vehicle, ops, maint, build, annual: infra * r.build_annuity + stops * r.stop_annuity + veh * r.vehicle * r.vehicle_annuity + kmDay * R.year_factor * r.op_km + maint };   // the works and vehicles over their lives, and their maintenance
  }
  function trimRatio(E, r) {   // a skipped terminal stop shortens the route: the part of its shape that remains
    const f = E.lines && E.lines.features.find((x) => x.properties.r === r);
    if (!f || !window.__scoreTrim) return 1;
    const full = lenKm(f.geometry.coordinates);
    return full > 0 ? Math.min(1, lenKm(window.__scoreTrim(r, f.geometry.coordinates)) / full) : 1;
  }
  function addedKm(E, r, e) {   // length of the links that prolong the route to the stops added to it
    const have = E.routes[r].st.slice(); let km = 0;
    for (const s of e.add) {
      const p = E.lonlatOf(s); let bd = Infinity;
      for (const t of have) bd = Math.min(bd, hav(E.lonlatOf(t), p));
      if (isFinite(bd)) km += bd;
      have.push(s);
    }
    return km;
  }
  function before(E, r) {
    const info = E.routes[r], v = (E.typical && E.typical(r) && E.typical(r).v) || 20, km = info.km || 0;
    return { mode: (R.route_modes && R.route_modes[info.id]) || modeOf(info.mode, km), km, stops: info.st.length, trips: info.trips || 0, v, unit: unitOf(E, info.st) };
  }
  function after(E, r, b) {
    const e = E.route[r];
    if (!e || !E.isEdited(r)) return b;
    if (e.del) return null;
    const mode = e.mode !== null ? modeOf(e.mode, b.km) : b.mode;
    return { mode, km: b.km * trimRatio(E, r) + addedKm(E, r, e), stops: Math.max(0, b.stops + e.add.length - e.skip.length), trips: b.trips / (e.h || 1), v: b.v * (e.v || 1), unit: b.unit };
  }
  const add = (a, b, k) => ({ vkm: (a.vkm || 0) + k * (b.vkm || 0), veh: (a.veh || 0) + k * (b.veh || 0), ops: a.ops + k * b.ops, maint: a.maint + k * b.maint, build: a.build + k * b.build, annual: a.annual + k * b.annual });

  /* every line before (k = -1) and after (k = 1) the edits, with its stops, and its number while they are the ones of today */
  function moves(E) {
    const out = [];
    for (const r in E.route) {
      if (!E.isEdited(+r) || +r >= E.routes.length) continue;
      const b = before(E, +r), st = E.routes[r].st, now = E.stationsOf(+r), line = E.route[r].del || (now.length === st.length && now.every((s, i) => s === st[i])) ? +r : -1;
      out.push([state(after(E, +r, b)), 1, now, line], [state(b), -1, st, line]);
    }
    E.newRoutes.forEach((nr) => {
      if (nr.gone) return;
      const km = lenKm(window.__scoreTrim ? window.__scoreTrim(E.routes.length + E.newRoutes.indexOf(nr), nr.coords) : nr.coords), mode = modeOf(nr.mode, km);
      out.push([state({ mode, km, stops: nr.st.length, trips: 2 * (R.window_hours * 60) / (nr.h || 10), v: nr.v || 20, unit: unitOf(E, nr.st) }), 1, nr.st, -1]);
    });
    return out;
  }
  const delta = (E) => moves(E).reduce((d, m) => add(d, m[0], m[1]), { ops: 0, maint: 0, build: 0, annual: 0, vkm: 0, veh: 0 });
  /* the municipalities of a line and their part of it, by the people it serves: worked out for the lines of today, by the people around its stops for another set of stops */
  function shared(E, st, line) {
    const own = line >= 0 && served.lines[line]; if (own && own.length) return Array.from({ length: own.length / 2 }, (_, i) => [own[2 * i], own[2 * i + 1]]);
    const at = st.map((s) => known(E, s)), n = at.map((s) => served.stops[s] || 0), sum = n.reduce((a, b) => a + b, 0);
    return at.map((s, i) => [placeOfStop[s], sum > 0 ? n[i] / sum : 1 / st.length]);
  }
  function byPlace(E) {
    const out = new Map();
    for (const [v, k, st, line] of moves(E)) for (const [p, part] of shared(E, st, line)) {
      const id = R.places[p], a = out.get(id) || { vkm: 0, veh: 0, build: 0, vehicles: 0 }; if (!out.has(id)) out.set(id, a);
      for (const c of ['vkm', 'veh', 'build', 'vehicles']) a[c] += k * (v[c] || 0) * part;
    }
    return out;
  }
  /* what the edits do to the people: mean level of service and mean predicted transit share, now and before the edits (the cells' scores are kept by the page) */
  let again = null;
  function meanOf(los, pop) { let a = 0, w = 0; for (let c = 0; c < pop.length; c++) { const p = pop[c]; if (p > 0 && isFinite(los[c])) { a += p * los[c]; w += p; } } return w > 0 ? a / w : NaN; }
  function people(E) {
    const api = window.__scoreApi, D = api && api.area && api.area(), sc = window.__scoreScenarios;
    if (!D || !D.pop) return false;   // a country: the page itself shows the new level of service
    if (!D.los) return null;
    if (!D.los0) {   // the scores without the edits: asked from the scenarios once, then kept
      if (sc && !D.los0Busy) { D.los0Busy = true; sc.scoresOf('base').then((l) => { D.los0 = l; D.los0Busy = false; if (again) again(); }); }
      return null;
    }
    if (sc && sc.prepare && !sc.ready) { sc.ready = true; sc.prepare().then(() => { if (again) again(); }); }   // the share link loads with the scenarios
    const sm = sc && sc.shareMean;
    return { los: [meanOf(D.los0, D.pop), meanOf(D.los, D.pop)], share: sm ? [sm(D.los0), sm(D.los)] : null };
  }
  const conv = (ppp) => (money === 'real' ? ppp * R.price_level : money === 'price' ? ppp : ppp / R.mean_income);
  function fmtMoney(v) {
    if (money !== 'income' && window.__money) v = __money.convert(v, 'USD');
    const a = Math.abs(v), sign = v > 0 ? '+' : v < 0 ? '−' : '', n = money === 'income' ? (a >= 100 ? a.toFixed(0) : a >= 1 ? a.toFixed(1) : a.toFixed(3))
      : (a >= 1e9 ? +(a / 1e9).toPrecision(3) + 'G' : a >= 1e6 ? +(a / 1e6).toPrecision(3) + 'M' : a >= 1e3 ? (a / 1e3).toFixed(0) + 'k' : a.toFixed(0));
    return sign + (money === 'income' ? '' : window.__money ? __money.sign : '$') + n;
  }

  window.addEventListener('currencychange', () => { if (again) again(); });
  window.__scoreCosts = {
    ready: () => !!R,
    delta: (E) => (R ? delta(E) : null),
    byPlace: (E) => (R && placeOfStop ? byPlace(E) : null),
    html(E) {
      if (!R) return '';
      const edited = Object.keys(E.route).some((r) => E.isEdited(+r) && +r < E.routes.length) || E.newRoutes.some((n) => !n.gone);
      if (!edited) return '';
      const d = delta(E), row = (name, v) => '<tr><td>' + name + '</td><td style="text-align:right;font-weight:600;color:' + (v > 0 ? '#a33' : v < 0 ? '#2a7a3a' : '#444') + '">' + fmtMoney(conv(v)) + '</td></tr>';
      const pe = people(E), pct = (x) => (x == null || !isFinite(x) ? '–' : (100 * x).toFixed(1) + '%'), num = (x) => x.toFixed(2);
      const delta2 = (a, b, f) => '<td style="text-align:right;font-weight:600;color:' + (b > a ? '#2a7a3a' : b < a ? '#a33' : '#444') + '">' + f(a) + ' → ' + f(b) + '</td>';
      const people_rows = pe ? '<tr><td>Mean level of service</td>' + delta2(pe.los[0], pe.los[1], num) + '</tr>' + (pe.share && pe.share[0] != null && isFinite(pe.share[0]) ? '<tr><td>Predicted transit share</td>' + delta2(pe.share[0], pe.share[1], pct) + '</tr>' : '') : pe === false ? '' : '<tr><td colspan="2" style="color:#888">…</td></tr>';
      const sgn = (v, u) => '<tr><td>' + u[0] + '</td><td style="text-align:right;font-weight:600;color:' + (v > 0 ? '#a33' : v < 0 ? '#2a7a3a' : '#444') + '">' + (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toLocaleString(undefined, { maximumFractionDigits: 0 }) + u[1] + '</td></tr>';
      const sel = '<select data-a="money" title="money: real, price adjusted or in mean incomes" style="width:auto !important;float:right;margin:0 0 2px;font-size:12px"><option value="real"' + (money === 'real' ? ' selected' : '') + '>real</option><option value="price"' + (money === 'price' ? ' selected' : '') + '>price adjusted</option><option value="income"' + (money === 'income' ? ' selected' : '') + '>mean incomes</option></select>';
      return '<div class="fe-card"><table style="width:100%;border-collapse:collapse">' + people_rows.replace('Mean level of service', 'Level of service').replace('Predicted transit share', 'Transit share') + sgn(d.vkm, ['Vehicle-km / day', '']) + sgn(d.veh, ['Vehicles', '']) + '</table></div>' +
        '<div class="fe-card">' + sel + '<table style="width:100%;border-collapse:collapse;clear:both">' + row('Operating / year', d.ops + d.maint) + row('Construction', d.build) + row('Annual value', d.annual) + '</table></div>';
    },
    bind(el, rerender) {
      again = rerender;
      const s = el.querySelector('[data-a="money"]');
      if (s) s.addEventListener('change', () => { money = s.value; rerender(); });
    },
  };
})();
