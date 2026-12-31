/* Scenarios of the  maps: the "Scenarios" block of the Scoring tab, and scenario columns in the Ranking tab.
 *
 * A scenario is a RECIPE that ends as a set of edits of the network (the editor's own edits: a headway factor per route, deleted stops, new lines). The kinds only differ
 * in how the edits are made:
 *
 *   Frequency dial    one slider per mode (half the frequency ... three times it): every route of the mode gets the same headway factor
 *   Service goal      the cells are cut into 4 groups by a column; each group gets a minimum score; the cheapest frequency increases that reach them (scenarios.js)
 *   Equality          raise service until the median score of the people of a column equals that of everyone (scenarios.js)
 *   My edits          what is drawn in the editor now (new lines, removed stops, headways)
 *
 * Every scenario keeps its edits, so it can be shown on the map (the editor then edits it), compared, copied and exported. The comparison scores every scenario with the
 * map's own scoring and gives, per scope (the whole area, the map view, or any census unit of the Ranking tab): the mean score, the change, the investment in vehicles
 * (USD, the purchase price of the extra vehicles by mode and country; scenarios.js) in total and per person, and the vehicles by mode.
 * The Ranking tab gets three columns per scenario (score, change, investment per person) for the census levels of the map, so places can be ranked by what a scenario
 * does to them or costs them.
 */
(function () {
  const FS = window.ScoreScenarios, $ = (id) => document.getElementById(id);
  if (!FS) return;
  const MODES = ['bus', 'tram', 'rail'];
  const COUNTRY = { andorra: 'AD', beerseba: 'IL', boston: 'US', concepcion: 'CL', gipuzkoa: 'ES', guadalajara: 'MX', hamburg: 'DE', san_francisco: 'US', shanghai: 'CN', taipei: 'TW', toronto: 'CA' };
  const KINDS = { dial: 'Frequency dial', goal: 'Goal: level of service', share: 'Goal: transit share', edits: 'My edits' };   // goal and share are precomputed (scoring.json), the other two are made here
  const MAKE = ['dial', 'goal', 'share', 'edits'];   // the kinds a user makes: the searches (goal, share, equality) are not run in the browser for now
  const MAX_MS = 10000;
  const esc = (t) => String(t == null ? '' : t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const fmtUSD = (x) => (window.__money ? __money.real(x) : '$' + Math.round(x));   // in the money chosen in Scoring / Ranking (score_money.js)
  const fmt1 = (x) => (x == null || !isFinite(x) ? '–' : x.toFixed(1));
  const freqLabel = (lv) => '×' + (1 / lv).toFixed(2).replace(/\.?0+$/, '');
  let api = null, D = null, E = null, R = null, cc = 'US', list = [], mine = [], SC = null, shown = 'base', dial = [2, 2, 2], busy = false, status = '', kind = 'dial', cache = new Map(), sumCache = new Map(), version = 0;
  let shareBase = null;   // the offset that anchors the mapped share to the precomputed base share
  let opening = false; let probeTok = 0;   // the run of the other cities' probes that counts
  const probeKey = (/[?&]scnprobe=([\w-]+)/.exec(location.search) || [])[1];   // set when another city's page opened this one hidden
  let settingsTimer = 0, draftAll = null, cityGoals = null, cityShares = null, cityHx = null, setScope = 'all', goalCol = 0, goalMin = [10, 25, 40, 55], shareCol = 0, shareT = [2, 5, 8, 12], eqCol = 1, scope = 'area', loseTouch = null, st2c = null;

  const storeKey = () => 'scoreScn:' + (((D && D.meta && D.meta.name) || '') + '|' + ((window.SCORE_CFG && SCORE_CFG.base) || ''));
  function load() { try { mine = JSON.parse(localStorage.getItem(storeKey()) || '[]').filter((s) => MAKE.includes(s.kind)); } catch (e) { mine = []; } rebuild(); }
  function save() { try { localStorage.setItem(storeKey(), JSON.stringify(mine.map((s) => ({ id: s.id, name: s.name, kind: s.kind, spec: s.spec, edits: s.edits })))); } catch (e) { /* storage full or off */ } }

  /* ---------------------------------------------------------------- the scenarios every area comes with (the first two kinds are the precomputed ones of scoring.json) */
  const presetName = () => (api && api.presetName ? api.presetName() : 'Fit');
  const editsById = (fac) => { const routes = {}; for (const id in fac) if (fac[id] !== 1) routes[id] = { v: 1, h: fac[id], mode: null, del: false, skip: [], add: [] }; return { version: 1, routes, stations_deleted: [], lines: [] }; };
  const costIn = (kind) => { const sc = SC && SC.scorings; for (const n of ['Fit', 'Literature']) { const c = sc && sc[n] && sc[n][kind]; if (c && c.cost_usd != null) return { usd: c.cost_usd, vehicles: c.vehicles || [0, 0, 0] }; } return null; };
  /* the scenario settings (headway factor, goals, transit share goals) are shared by all cities of the browser (window.__goals); the precomputed numbers are those of the defaults */
  const hxNow = () => (window.__goals && isFinite(window.__goals.headway()) ? window.__goals.headway() : 0.5);
  const hxLabel = () => '×' + +hxNow().toFixed(3);
  const goalsDefault = () => { const g = window.__goals, C = window.__urbanClasses; if (!g || !C) return true; const a = g.goals(), b = g.shares(); return C.every((c, i) => a[i] === c.goal && b[i] === c.share); };
  const precomputed = (id) => (id === 'b_dial' ? Math.abs(hxNow() - 0.5) < 1e-9 : id === 'b_goal' || id === 'b_share' ? goalsDefault() : false);
  let liveB = {}, liveKey = '';   // the goal scenarios searched here for goals other than the defaults
  function builtins() {   // the headway change (every route x the factor, made here for any scoring); goal and share by class: the searches of the scoring (Fit and Literature only) or, for other goals, the search made here
    const out = [], e = editsById(Object.fromEntries(E.routes.map((r) => [r.id, hxNow()]))), c = precomputed('b_dial') ? costIn('dial') : null;
    if (c) e.cost = c;
    out.push({ id: 'b_dial', name: 'Headway ' + hxLabel(), kind: 'dial', builtin: true, spec: {}, edits: e });
    const sc = SC && SC.scorings && SC.scorings[presetName()];
    for (const k of ['goal', 'share']) {
      const nm = k === 'goal' ? 'Goal: level of service' : 'Goal: transit share';
      if (!goalsDefault()) { if (liveB[k]) out.push({ id: 'b_' + k, name: nm, kind: k, builtin: true, spec: {}, edits: liveB[k] }); continue; }
      const x = sc && sc[k]; if (!x || !x.factors) continue;
      const ed = editsById(x.factors); ed.cost = { usd: x.cost_usd, vehicles: x.vehicles || [0, 0, 0] };
      out.push({ id: 'b_' + k, name: nm, kind: k, builtin: true, spec: {}, edits: ed });
    }
    return out;
  }
  function rebuild() { list = (E ? builtins() : []).concat(mine); if (shown !== 'base' && !list.some((x) => x.id === shown)) shown = 'base'; }
  async function loadScoring() {
    SC = null;
    const u = window.SCORE_CFG && SCORE_CFG.scoring; if (!u) return;
    try { SC = await (await fetch(u)).json(); } catch (e) { SC = null; }
  }

  /* ---------------------------------------------------------------- the area, its routes and costs */
  const V_OK = [[5, 150, 15], [5, 150, 18], [10, 150, 40]];   // speed range and usual speed (km/h) by mode
  /* the routes with a station in the map view join the scenarios' scope (the first time: when the panel opens; later: the button), with their headway, speed and length.
   * Feeds have errors (a speed of 0.1 km/h, a route shape of 2800 km): a speed outside what the mode can do takes the mode's usual one, and a shape much longer than the chain of the
   * route's stations is replaced by that chain (x1.3 for the road between stops). */
  async function addRoutes(first) {
    const all = first === true && E.routes.length <= 400;   // the first time: every route of a small area (the scenarios of the scoring change all of them); else the routes in view
    const m = window.__mainMap || window.__map, b = m && m.getBounds();
    const inView = (s) => { if (all || !b) return true; const p = E.lonlatOf(s); return p[0] >= b.getWest() && p[0] <= b.getEast() && p[1] >= b.getSouth() && p[1] <= b.getNorth(); };
    const have = new Set(R.map((r) => r.idx)), idx = [];
    E.routes.forEach((r, i) => { if (!have.has(i) && r.st.some(inView)) idx.push(i); });
    const pre = (i) => E.routes[i].h !== undefined || E.routes[i].v !== undefined;   // the export carries each route's typical headway and speed: its departure tiles are then not loaded here (only an edit needs them)
    await E.loadStations([...new Set(idx.filter((i) => !pre(i)).flatMap((i) => E.routes[i].st))]);
    const len = FS.routeLengths(E.lines || { features: [] }, E.routes.length);
    const med = (a, d) => { a = a.filter(isFinite).sort((x, y) => x - y); return a.length ? a[Math.floor(a.length / 2)] : d; };
    const typicalOf = (r) => {   // the route's median headway (min) and speed (km/h) over up to 5 of its stations (E.typical scores every station: too slow for hundreds of routes)
      const st = E.routes[r].st, pick = st.length <= 5 ? st : [0, 1, 2, 3, 4].map((k) => st[Math.floor(k * (st.length - 1) / 4)]), hs = [], vs = [];
      for (const s of pick) {
        const d = E.departures(s, false), s0 = [], s1 = []; let sd = 0, tt = 0;
        for (let i = 0; i < d.t.length; i++) { if (d.route[i] !== r) continue; (d.sec[i] ? s1 : s0).push(d.t[i]); if (isFinite(d.dist[i]) && isFinite(d.tm[i]) && d.tm[i] > 0) { sd += d.dist[i]; tt += d.tm[i]; } }
        if (!s0.length && !s1.length) continue;
        s0.sort((a, b) => a - b); s1.sort((a, b) => a - b);
        hs.push(Math.min(ScoreEdit.headway(s0, E.T), ScoreEdit.headway(s1, E.T))); if (tt > 0) vs.push(sd / 1000 / (tt / 3600));
      }
      return { h: med(hs, NaN), v: med(vs, NaN) };
    };
    const chain = (r) => { let L = 0; const st = E.routes[r].st; for (let k = 1; k < st.length; k++) L += hav(E.lonlatOf(st[k - 1]), E.lonlatOf(st[k])); return 1.3 * L; };
    idx.forEach((i) => {
      const t = pre(i) ? { h: E.routes[i].h === undefined ? NaN : E.routes[i].h, v: E.routes[i].v === undefined ? NaN : E.routes[i].v } : typicalOf(i), md = E.routes[i].mode, ok = V_OK[md] || V_OK[0], ch = chain(i);
      const length = len[i] > 0 && len[i] <= 3 * ch + 2000 ? len[i] : ch;
      if (length > 0 && isFinite(t.h)) R.push({ idx: i, id: E.routes[i].id, mode: md, length, v: t.v >= ok[0] ? Math.min(t.v, ok[1]) : ok[2], h: t.h });
    });
    st2c = null; version++;
    return idx.length;
  }
  async function prepare() {
    if (R) return true;
    api = window.__scoreApi; if (!api || !window.ScoreEdit) return false;
    for (let i = 0; i < 1000 && !D; i++) { D = await api.load(); if (!D) await new Promise((r) => setTimeout(r, 120)); }   // the area loads while the tab opens
    if (!D) return false;
    E = D.edit || (D.edit = ScoreEdit.create(D, D.path, (D.meta && D.meta.build_params) || api.defaults()));
    await E.load();
    cc = (window.SCORE_CFG && SCORE_CFG.country) || COUNTRY[(D.meta && D.meta.name) || ''] || 'US';
    R = [];
    await addRoutes(true);
    await Promise.all([loadScoring(), loadParts()]);
    load();
    return true;
  }
  /* the line from level of service to transit share of the scoring on show (scoring.json) and the shift of a cell by its density and census (cell_off.bin) */
  const linkNow = () => { const m = ((SC && SC.scorings && SC.scorings[presetName()]) || {}).share_mapping; return m && m.slope != null ? m : null; };
  const offOf = (c) => (D.cellOff ? D.cellOff[c] : 0);
  const factorsOf = (edits) => R.map((r) => { const e = edits && edits.routes && edits.routes[r.id]; return e ? (e.del ? Infinity : e.h || 1) : 1; });
  function editsFrom(f) {   // factors per route of R -> the editor's edit record
    const routes = {};
    R.forEach((r, i) => { if (f[i] !== 1) routes[r.id] = { v: 1, h: f[i], mode: null, del: false, skip: [], add: [] }; });
    return { version: 1, routes, stations_deleted: [], lines: [] };
  }
  function costOf(edits) {
    if (edits && edits.cost) return { vehicles: edits.cost.vehicles, usd: edits.cost.usd };   // precomputed   // vehicles by mode and USD of the change: headway factors of routes, deleted routes freed, new lines bought
    const f = factorsOf(edits), c = FS.cost(R, f, cc), veh = c.vehicles.slice();
    let usd = c.cost;
    for (const l of (edits && edits.lines) || []) {
      const n = vehiclesOf(l); veh[l.mode] += n; usd += n * FS.price(cc, l.mode);
    }
    return { vehicles: veh, usd };
  }
  function vehiclesOf(l) { let len = 0; for (let i = 1; i < l.coords.length; i++) len += hav(l.coords[i - 1], l.coords[i]); return FS.vehicles(len, l.v, l.h); }   // of a line drawn by the reader
  function hav(a, b) { const p = Math.PI / 180, dy = (b[1] - a[1]) * p, dx = (b[0] - a[0]) * p * Math.cos((a[1] + b[1]) * p / 2); return 6371008.8 * Math.hypot(dx, dy); }

  /* ---------------------------------------------------------------- scoring a scenario */
  const here = () => window.__scoreMe || (D && D.meta && D.meta.name) || '';   // the city of the page
  /* the stop profiles of a precomputed scenario (scen_pack.bin: every headway x0.5; scen_goals.bin: the goals of each scoring): a large city has too many departures to rebuild them here. null: rebuild */
  async function packed(name) {
    const L = window.__scoreLive; if (!name || !L || !L.scenarios || !here()) return null;
    const all = await L.scenarios(here(), name === 'dial' ? 'scen_pack.bin' : 'scen_goals.bin'), p = all && all[name];
    return p && p.np.length === D.meta.S && p.md.length === D.meta.S * D.P ? p : null;
  }
  const packName = (id) => (!precomputed(id) ? null : id === 'b_dial' ? 'dial' : presetName() + '_' + id.slice(2));
  async function show(edits, name, draw) {   // the editor holds these edits and the cells are scored (quietly: nothing is drawn); name: the scenario they are, when it is a precomputed one
    E.restore(edits || { routes: {}, stations_deleted: [], lines: [] });
    const p = await packed(name);
    api.recomputeEdit(p ? await E.adopt(name, p) : await E.apply(), !draw);
  }
  function hash(str) { let h = 2166136261; for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); } return (h >>> 0).toString(36); }   // FNV-1a of the whole scoring: any change of it, however small, is a new key
  const key = () => hash(JSON.stringify(api.params())) + ':' + version + ':' + hxNow();   // the headway factor of the built-in scenario is part of the key: a new factor is a new scenario
  async function scoresOf(s) {
    const k = s.id + '|' + key();
    if (cache.has(k)) return cache.get(k);
    const keep = E.serialize(), was = E.adopted;
    await show(s.edits, packName(s.id));
    const los = D.los.slice();
    await show(keep, was);
    cache.set(k, los);
    return los;
  }
  /* the level of the page (UN metro area, urban core, region, municipality): whose people and network the figures are; scen_levels.json (scoring/build_ranking.py) has the precomputed scenarios of every level */
  const levelNow = () => window.__currentArea || 'metro';
  let levelsP = null;
  const levels = () => levelsP || (levelsP = fetch(((window.SCORE_CFG || {}).scoring || '').replace(/scoring\.json/, 'scen_levels.json')).then((r) => (r.ok ? r.json() : {})).catch(() => ({})));
  function scopeCells(sc) {
    if (sc === 'view') {
      const m = window.__mainMap || window.__map, b = m.getBounds(), out = [];
      for (let c = 0; c < D.nc; c++) if (D.cx[c] >= b.getWest() && D.cx[c] <= b.getEast() && D.cy[c] >= b.getSouth() && D.cy[c] <= b.getNorth()) out.push(c);
      return out;
    }
    return Array.from({ length: D.nc }, (_, c) => c);
  }
  function touchOf(r) {   // cells that list a station of route r (CSR station -> cells, once)
    if (!st2c) {
      const n = D.meta.S, cnt = new Int32Array(n + 1);
      for (let i = 0; i < D.cst.length; i++) { const s = D.cst[i]; if (s >= 0 && s < n) cnt[s + 1]++; }
      for (let s = 0; s < n; s++) cnt[s + 1] += cnt[s];
      const pos = cnt.slice(0, n), cells = new Int32Array(cnt[n]);
      for (let i = 0; i < D.cst.length; i++) { const s = D.cst[i]; if (s >= 0 && s < n) cells[pos[s]++] = (i / D.K) | 0; }
      st2c = { off: cnt, cells };
    }
    const set = new Set();
    for (const s of E.routes[R[r].idx].st) if (s < D.meta.S) for (let i = st2c.off[s]; i < st2c.off[s + 1]; i++) set.add(st2c.cells[i]);
    return Array.from(set);
  }
  /* the part of the people of every line who live in each level's area: {level: [part per route]} (scoring/run_scenarios.py), exact where the cells of the page are a sample */
  let parts = {};
  const loadParts = () => fetch(((window.SCORE_CFG || {}).scoring || '').replace(/scoring\.json/, 'line_parts.json')).then((r) => (r.ok ? r.json() : {})).catch(() => ({})).then((j) => { parts = j; });
  const REACH = 800;   // m around the stops of a line drawn by the reader: the people it serves
  function cellsNear(stops) {
    const p = Math.PI / 180, out = [];
    for (let c = 0; c < D.nc; c++) for (const s of stops) { const dy = (D.cy[c] - s[1]) * p, dx = (D.cx[c] - s[0]) * p * Math.cos(s[1] * p); if (6371008.8 * Math.hypot(dx, dy) <= REACH) { out.push(c); break; } }
    return out;
  }
  /* rows of the comparison for one set of cells: mean score, change vs base, and the investment and vehicles [bus, tram, rail]: those of each changed line shared by the people it serves (scenarios/line_people.py) */
  function rowFor(s, los, base, cells, pop, level) {   // level: whose people count (default: the UN metro area)
    let w = 0, a = 0, b = 0; const A = cells.length === D.nc && window.__areaPeople ? window.__areaPeople(D, level) : null, q = A ? A.w : pop;   // the whole area: the people of the statistics, so the bar, the tabs and the ranking give one figure
    for (const c of cells) { const p = q[c]; w += p; a += p * los[c]; b += p * base[c]; }
    if (A) { w = A.people; const m = A.mean(); if (m !== null) { a += m * w - b; b = m * w; } }
    let inv = 0;
    const veh = [0, 0, 0], f = factorsOf(s.edits), inSet = new Set(cells);
    const known = A && parts[level || 'metro'], add = (n, part, mode) => { veh[mode] += n * part; inv += n * part * FS.price(cc, mode); };
    const buy = (served, n, mode) => {   // n vehicles of a line and the cells it serves: the part of this area
      let tp = 0, ip = 0, k = 0; for (const c of served) { const here = inSet.has(c) && (!A || A.w[c] > 0); tp += pop[c]; if (here) { ip += pop[c]; k++; } }
      add(n, tp > 0 ? ip / tp : served.length ? k / served.length : 0, mode);
    };
    for (let i = 0; i < R.length; i++) {
      if (f[i] === 1) continue;
      const n = FS.cost([R[i]], [f[i]], cc).vehicles[R[i].mode]; if (known) add(n, known[R[i].idx], R[i].mode); else buy(touchOf(i), n, R[i].mode);
    }
    for (const l of (s.edits && s.edits.lines) || []) buy(cellsNear(l.coords), vehiclesOf(l), l.mode);
    return { vehicles: veh, people: w, score: w > 0 ? a / w : NaN, change: w > 0 ? (a - b) / w : NaN, invest: inv, perPerson: w > 0 ? inv / w : NaN };
  }

  /* ---------------------------------------------------------------- the searches (service goal, equality) */
  function solverCtx(goalCells) {
    const S = Scoring.prepare(api.params()), P = D.P, cur = new Float64Array(R.length).fill(1), touched = new Set(), cellsOf = R.map((_, i) => touchOf(i));
    const rescore = (stations) => {
      for (const s of stations) { const b = s * P; Scoring.stopScores(S, D.md.subarray(b, b + P), D.hh.subarray(b, b + P), D.vv.subarray(b, b + P), P, D.ss.subarray(b, b + P)); }
    };
    const cells = new Set();
    const ctx = {
      routes: R, touch: (r) => cellsOf[r],
      score: (f) => {
        const sts = new Set(), cs = new Set();
        for (let i = 0; i < R.length; i++) if (f[i] !== cur[i]) { E.edit(R[i].idx).h = f[i]; cur[i] = f[i]; for (const s of E.stationsOf(R[i].idx)) sts.add(s); for (const c of cellsOf[i]) cs.add(c); }
        if (sts.size) {
          E.rebuildStations([...sts]); rescore(sts); sts.forEach((s) => touched.add(s));
          const arr = Int32Array.from(cs); Scoring.cellScoresAt(S, D.cst, D.cdist, arr, D.K, D.P, D.np, D.md, D.ss, D.los); if (D.edit) D.edit.afterCells(S, D.los);
        }
        return D.los.slice();
      },
    };
    return { ctx, touched };
  }
  async function runSearch(name, build) {
    const B = window.__scoreBusy; if (B) B.start('goal', 'Searching for edits (up to ' + MAX_MS / 1000 + ' s)');
    try { return await runSearch0(name, build); } finally { if (B) B.done('goal'); }
  }
  async function runSearch0(name, build) {
    const keep = E.serialize();
    status = 'Searching… (at most ' + MAX_MS / 1000 + ' s)'; render();
    await new Promise((r) => setTimeout(r, 30));
    await show({ routes: {}, stations_deleted: [], lines: [] });   // the search starts from the timetable as it is
    const { ctx, touched } = solverCtx();
    let res;
    try { res = await build(ctx); } finally { /* the editor state is rebuilt below */ }
    E.modified = new Set([...E.modified, ...touched]);   // stations the search changed go back to their exported profiles when the edits change
    const edits = editsFrom(Array.from(res.factor));
    await show(keep);
    api.recompute();
    return { edits, res };
  }

  /* ---------------------------------------------------------------- scenario list */
  function uid() { return 's' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5); }
  async function add(name, k, spec, edits) {
    const s = { id: uid(), name, kind: k, spec, edits };
    mine.push(s); save(); rebuild(); version++; shown = s.id;
    await showScenario(s.id);
  }
  async function showScenario(id) {
    const B = window.__scoreBusy; if (B) { B.start('scen', 'Scoring the scenario'); await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0))); }
    try { return await showScenario0(id); } finally { if (B) B.done('scen'); }
  }
  async function showScenario0(id) {
    busy = true; status = 'Showing…'; render();
    shown = id;
    const s = list.find((x) => x.id === id);
    await show(s && s.edits, s && packName(id), true);
    window.__scoreEditOn = id !== 'base' || E.hasEdits();   // the recomputed colours stay while a scenario is shown
    if (window.__scoreEditRefresh) window.__scoreEditRefresh();
    busy = false; status = ''; render(); refreshRanking();
    window.dispatchEvent(new Event('scorelivescn'));   // Color by lists the change options while a scenario is shown
  }
  function groupsOf(col) {   // 4 groups of cells with people by the column (quartiles of the cells that have any); cells without any value are group 0
    const v = new Float32Array(D.nc), pos = [];
    for (let c = 0; c < D.nc; c++) { v[c] = col === 0 ? D.pop[c] : D.counts[c * D.ncol + col]; if (v[c] > 0) pos.push(v[c]); }
    const g = FS.groups(Float32Array.from(pos), true), group = new Uint8Array(D.nc);
    for (let c = 0; c < D.nc; c++) { const x = v[c]; group[c] = !(x > 0) ? 0 : x < g.edges[0] ? 0 : x < g.edges[1] ? 1 : x < g.edges[2] ? 2 : 3; }
    return { edges: g.edges, group };
  }

  /* the goal classes of the page (transitlos.scenarios.goals; degree of urbanization): the same in every area, the goals and shares common to all of them (window.__goals, kept in the browser) */
  const byClass = () => !!(D && D.cellClass && window.__goals && window.__urbanClasses);
  const classLabel = (c) => c.name;
  const classInputs = (attr, vals, min, max, step) => '<div class="cl">' + window.__urbanClasses.map((c, i) => '<label title="' + esc(c.name) + ' (degree of urbanization)">' + classLabel(c) +
    '<input type="number" min="' + min + '" max="' + max + '" step="' + step + '" data-' + attr + '="' + i + '" value="' + vals[i] + '"></label>').join('') + '</div>';
  const dialStart = () => { const h = window.__goals && window.__goals.headway && window.__goals.headway(), i = h ? FS.LEVELS.indexOf(FS.snap(h)) : -1; return i >= 0 ? i : 2; };

  async function createDial() {
    const f = R.map((r) => FS.LEVELS[dial[r.mode]] || 1);
    const names = MODES.map((m, i) => (dial[i] !== 2 ? m + ' ' + freqLabel(FS.LEVELS[dial[i]]) : null)).filter(Boolean);
    if (!names.length) { return; }
    await add('Dial: ' + names.join(', '), 'dial', { levels: dial.slice() }, editsFrom(f));
  }
  async function createGoal(asBuiltin) {
    busy = true;
    const cls = byClass(), g = cls ? { group: D.cellClass, edges: window.__urbanClasses.map((c) => c.smod) } : groupsOf(goalCol), goal = new Float32Array(D.nc), gm = cls ? (asBuiltin || !cityGoals ? window.__goals.goals() : cityGoals) : goalMin;
    for (let c = 0; c < D.nc; c++) if (D.pop[c] > 0 && g.group[c] < gm.length) goal[c] = gm[g.group[c]];   // cells without a class (low density rural) have no goal
    const { edits, res } = await runSearch('goal', (ctx) => FS.solveGoal(Object.assign(ctx, { cells: { goal } }), cc, { maxMs: MAX_MS, onProgress: (p) => { if (window.__scoreBusy) window.__scoreBusy.progress('goal', p); } }));
    const cols = (D.meta.count_columns || [])[goalCol] || 'Population';
    busy = false;
    status = (res.unreachable.length ? res.unreachable.length + ' cells stay below their goal (frequency is never raised beyond ×3). ' : '') + (res.timedOut ? 'Stopped at the time limit: the best found so far.' : '');
    if (asBuiltin) { liveB.goal = edits; return; }
    await add((cls ? 'Goal by degree of urbanization: ' : 'Goal by ' + cols + ': ') + gm.join(' / '), 'goal', { col: goalCol, min: gm.slice(), classes: cls, edges: g.edges, timedOut: res.timedOut }, edits);
  }
  async function createShare(asBuiltin) {
    busy = true;
    const cls = byClass(), g = cls ? { group: D.cellClass, edges: window.__urbanClasses.map((c) => c.smod) } : groupsOf(shareCol), st = cls ? (asBuiltin || !cityShares ? window.__goals.shares() : cityShares) : shareT;
    const noGoal = (c) => !(D.pop[c] > 0) || !(g.group[c] < st.length);   // no residents, or a cell without a class (low density rural)
    const grp = Uint8Array.from(g.group, (x) => (x < st.length ? x : 0));
    const goal = Float32Array.from(FS.shareGoals(grp, st.map((x) => x / 100), linkNow(), D.cellOff), (v) => v * 100);
    for (let c = 0; c < D.nc; c++) if (noGoal(c)) goal[c] = 0;
    const { edits, res } = await runSearch('share', (ctx) => FS.solveGoal(Object.assign(ctx, { cells: { goal } }), cc, { maxMs: MAX_MS, onProgress: (p) => { if (window.__scoreBusy) window.__scoreBusy.progress('goal', p); } }));
    const cols = (D.meta.count_labels || D.meta.count_columns || [])[shareCol] || 'Population';
    busy = false;
    status = (res.unreachable.length ? res.unreachable.length + ' cells stay below the score their share needs (frequency is never raised beyond ×3). ' : '') + (res.timedOut ? 'Stopped at the time limit: the best found so far.' : '');
    if (asBuiltin) { liveB.share = edits; return; }
    await add((cls ? 'Share by degree of urbanization: ' : 'Share by ' + cols + ': ') + st.join(' / ') + ' %', 'share', { col: shareCol, share: st.slice(), classes: cls, edges: g.edges, timedOut: res.timedOut }, edits);
  }
  async function createEquality() {
    busy = true;
    const count = new Float64Array(D.nc);
    for (let c = 0; c < D.nc; c++) count[c] = D.counts[c * D.ncol + eqCol];
    const { edits, res } = await runSearch('equality', (ctx) => FS.solveEquality(Object.assign(ctx, { count, pop: D.pop }), cc, { maxMs: MAX_MS }));
    busy = false;
    status = (res.reached ? '' : 'The median of the group did not reach the median of everyone within the limits. ') + (res.timedOut ? 'Stopped at the time limit: the best found so far.' : '');
    await add('Equality for ' + (D.meta.count_labels || D.meta.count_columns)[eqCol], 'equality', { col: eqCol, reached: res.reached, timedOut: res.timedOut }, edits);
  }
  async function createEdits() {
    if (!E.hasEdits()) { return; }
    await add('My edits ' + (list.filter((s) => s.kind === 'edits').length + 1), 'edits', {}, E.serialize());
  }

  /* ---------------------------------------------------------------- the panel */
  function style() {
    if ($('scoreScnStyle')) return;
    const st = document.createElement('style'); st.id = 'scoreScnStyle';
    st.textContent = '#scoreScn .cl{display:flex;gap:3px}#scoreScn .cl label{flex:1;display:block;font-size:12px;color:#555}#scoreScn .cl input{width:100%;box-sizing:border-box}' +
      '#scoreScn{margin-top:10px;border-top:2px solid #ddd;padding-top:6px}#scoreScn h4{margin:4px 0;font-size:13px}' +
      '#scoreScn .sc{display:flex;align-items:center;gap:5px;padding:3px 0;border-bottom:1px solid #eee;font-size:12px}#scoreScn .sc .nm{flex:1;cursor:pointer;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
      '#scoreScn .sc.on .nm{font-weight:700;color:#2a6fdb}#scoreScn .sc .mt{color:#666;font-size:12px;white-space:nowrap}#scoreScn button{font-size:12px;padding:2px 6px;cursor:pointer;margin:2px 3px 2px 0}' +
      '#scoreScn button.x{border:0;background:none;color:#a00;padding:0 3px}#scoreScn table{border-collapse:collapse;width:100%;margin-top:4px}#scoreScn td,#scoreScn th{padding:2px 4px;border-bottom:1px solid #eee;text-align:center;font-size:12px}' +
      '#scoreScn th{color:#555;font-weight:600}#scoreScn td:first-child,#scoreScn th:first-child{text-align:left;max-width:130px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
      '#scoreScn .sl{display:flex;align-items:center;gap:6px;margin:3px 0}#scoreScn .sl span.lb{width:34px}#scoreScn .sl input{flex:1}#scoreScn .sl span.v{width:46px;text-align:right}' +
      '#scoreScn .msg{color:#666;min-height:14px;margin:3px 0}#scoreScn select,#scoreScn input[type=number]{font-size:12px}';
    document.head.appendChild(st);
  }
  const slider = (m) => '<div class="sl"><span class="lb">' + MODES[m] + '</span><input type="range" data-dial="' + m + '" min="0" max="' + (FS.LEVELS.length - 1) + '" step="1" value="' + dial[m] + '"><span class="v">' + freqLabel(FS.LEVELS[dial[m]]) + '</span></div>';
  function builder() { return ''; }   // scenarios are made with the Edit button only (its 'Save scenario'); none are edited in the statistics panel
  async function table() {
    const ss = [{ id: 'base', name: 'Base', edits: null }].concat(list), base = await scoresOf(ss[0]), cells = scopeCells(scope), out = [];
    for (const s of ss) { const los = s.id === 'base' ? base : await scoresOf(s); const r = rowFor(s.edits ? s : { edits: null }, los, base, cells, D.pop); out.push({ s, r, c: r, sh: shareRow(los, base, cells) }); }
    return out;
  }
  let dialSet = false;
  async function render() {
    const el = $('scoreScn'); if (!el) return;
    if (!dialSet && R && window.__goals) { dialSet = true; const d0 = dialStart(); dial = [d0, d0, d0]; }   // the headway-change scenario starts at the common default (frequency x2)
    if (!R) { el.innerHTML = '<h4>Scenarios</h4>'; return; }
    let h = '<h4>Scenarios</h4><div class="sc' + (shown === 'base' ? ' on' : '') + '"><span class="nm" data-show="base">Base</span></div>';
    for (const s of list) {
      const c = costOf(s.edits);
      h += '<div class="sc' + (shown === s.id ? ' on' : '') + '"><span class="nm" data-show="' + s.id + '" title="' + esc(s.name) + '">' + esc(s.name) + '</span><span class="mt">' + fmtUSD(c.usd) + '</span>' + (s.builtin ? '' :
        '<button data-ren="' + s.id + '" title="rename">✎</button><button data-dup="' + s.id + '" title="copy">⧉</button><button class="x" data-del="' + s.id + '" title="delete">✕</button>') + '</div>';
    }
    h += builder() + '<div class="msg" id="scnMsg">' + esc(busy ? status || 'Working…' : status) + '</div>';
    if (list.length) {
      h += '<div class="edt" style="margin-top:6px">Compare <select id="scnScope"><option value="area"' + (scope === 'area' ? ' selected' : '') + '>whole area</option><option value="view"' + (scope === 'view' ? ' selected' : '') + '>map view</option></select> <button data-a="cmp">Compare</button></div><div id="scnCmp"></div>';
    }
    el.innerHTML = h;
    bind(el);
  }
  function bind(el) {
    el.querySelectorAll('[data-show]').forEach((x) => x.addEventListener('click', () => { if (!busy) showScenario(x.dataset.show); }));
    el.querySelectorAll('[data-del]').forEach((x) => x.addEventListener('click', async () => { mine = mine.filter((s) => s.id !== x.dataset.del); save(); rebuild(); version++; if (shown === x.dataset.del) await showScenario('base'); else { render(); refreshRanking(); } }));
    el.querySelectorAll('[data-ren]').forEach((x) => x.addEventListener('click', () => { const s = list.find((q) => q.id === x.dataset.ren), n = prompt('Name of the scenario', s.name); if (n) { s.name = n; save(); render(); refreshRanking(); } }));
    el.querySelectorAll('[data-dup]').forEach((x) => x.addEventListener('click', async () => { const s = list.find((q) => q.id === x.dataset.dup); await add(s.name + ' (copy)', s.kind, s.spec, JSON.parse(JSON.stringify(s.edits))); }));
    const k = $('scnKind'); if (k) k.addEventListener('change', () => { kind = k.value; render(); });
    el.querySelectorAll('[data-dial]').forEach((x) => x.addEventListener('input', () => { dial[+x.dataset.dial] = +x.value; if (window.__goals) window.__goals.setHeadway(FS.LEVELS[dial[+x.dataset.dial]]); render(); }));   // the headway change the Place rank tab costs follows the dial
    el.querySelectorAll('[data-cgoal]').forEach((x) => x.addEventListener('change', () => window.__goals.setGoal(+x.dataset.cgoal, +x.value)));
    el.querySelectorAll('[data-cshare]').forEach((x) => x.addEventListener('change', () => window.__goals.setShare(+x.dataset.cshare, +x.value)));
    el.querySelectorAll('[data-goal]').forEach((x) => x.addEventListener('change', () => { goalMin[+x.dataset.goal] = +x.value; }));
    el.querySelectorAll('[data-share]').forEach((x) => x.addEventListener('change', () => { shareT[+x.dataset.share] = +x.value; }));
    const shc = $('scnShareCol'); if (shc) shc.addEventListener('change', () => { shareCol = +shc.value; render(); });
    const gc = $('scnGoalCol'); if (gc) gc.addEventListener('change', () => { goalCol = +gc.value; render(); });
    const ec = $('scnEqCol'); if (ec) ec.addEventListener('change', () => { eqCol = +ec.value; });
    const sc = $('scnScope'); if (sc) sc.addEventListener('change', () => { scope = sc.value; });
    el.querySelectorAll('[data-a]').forEach((b) => b.addEventListener('click', async () => {
      if (busy) return;
      try {
        if (b.dataset.a === 'make') { if (kind === 'dial') await createDial(); else if (kind === 'goal') await createGoal(); else if (kind === 'share') await createShare(); else if (kind === 'equality') await createEquality(); else await createEdits(); }
        else if (b.dataset.a === 'scope') { busy = true; status = 'Adding routes…'; $('scnMsg').textContent = status; await new Promise((r) => setTimeout(r, 20)); const n = await addRoutes(); busy = false; status = n + ' routes added.'; render(); }
        else if (b.dataset.a === 'cmp') { busy = true; status = 'Scoring the scenarios…'; $('scnMsg').textContent = status; await new Promise((r) => setTimeout(r, 20)); const rows = await table(); busy = false; status = ''; compareHTML(rows); $('scnMsg').textContent = ''; }
      } catch (err) { busy = false; status = 'Failed: ' + err.message; render(); }
    }));
  }
  function compareHTML(rows) {
    const el = $('scnCmp'); if (!el) return;
    const base = rows[0].r;
    const sh = rows[0].sh != null;
    el.innerHTML = '<table><tr><th>Scenario</th><th>Score</th><th>Change</th>' + (sh ? '<th>Share %</th><th>Change</th>' : '') + '<th>Investment</th><th>per person</th><th>Vehicles</th></tr>' + rows.map(({ s, r, c, sh: q }) => {
      const b = s.id === 'base';
      return '<tr><td title="' + esc(s.name) + '">' + esc(s.name) + '</td><td>' + fmt1(r.score) + '</td><td>' + (b ? '' : (r.change >= 0 ? '+' : '') + fmt1(r.change)) + '</td>' +
        (sh ? '<td>' + (q ? (100 * q.now).toFixed(1) : '') + '</td><td>' + (b || !q ? '' : (q.d >= 0 ? '+' : '') + (100 * q.d).toFixed(1)) + '</td>' : '') +
        '<td>' + (b ? '' : fmtUSD(r.invest)) + '</td><td>' + (b ? '' : fmtUSD(r.perPerson)) + '</td><td>' + (b ? '' : c.vehicles.map((v) => (v >= 0 ? '+' : '') + Math.round(v)).join(' / ')) + '</td></tr>';
    }).join('') + '</table>';
  }

  /* ---------------------------------------------------------------- the Ranking tab: three columns per scenario for the census levels of the map */
  function unitIndex(level) {
    if (/^h3_\d+$/.test(level)) {   // hexagons of a resolution: the cells of that resolution or finer are grouped by it
      const r = +level.slice(3), ids = [], at = new Map(), u = new Int32Array(D.nc).fill(-1);
      for (let c = 0; c < D.nc; c++) {
        if (D.res[c] < r) continue;
        const id = D.res[c] === r ? D.ids[c] : h3.cellToParent(D.ids[c], r);
        let i = at.get(id); if (i === undefined) { i = ids.length; ids.push(id); at.set(id, i); }
        u[c] = i;
      }
      return { ids, at, u };
    }
    if (!D.cbg) return null;
    const ids = [], at = new Map(), u = new Int32Array(D.nc).fill(-1);
    for (let c = 0; c < D.nc; c++) {
      const g = D.cbg[c] >= 0 ? D.bgIds[D.cbg[c]] : null, t = D.ctr[c] >= 0 ? D.trIds[D.ctr[c]] : null;
      const id = level === 'blockgroup' ? g : level === 'tract' ? t : level === 'county' ? (g && g.slice(0, 5)) : level === 'state' ? (g && g.slice(0, 2)) : null;
      if (!id) continue;
      let i = at.get(id); if (i === undefined) { i = ids.length; ids.push(id); at.set(id, i); }
      u[c] = i;
    }
    return { ids, at, u };
  }
  const ranks = { sig: '', data: null, pending: null };
  const rk = { a: null, b: '', show: 'score' };   // the Ranking tab's boxes: scenario A, scenario B (none = ''), what to show
  const SHOWS = { score: 'Score', change: 'Change in score', invest: 'Investment per person (USD)', all: 'Score, change and investment' };
  const RK_LABEL = { score: 'score', change: 'change in score', invest: 'investment per person (USD)' };
  const RK_KEY = { score: 'sc', change: 'chg', invest: 'inv' };
  const RK_LEVELS = ['blockgroup', 'tract', 'county', 'state', 'h3_8', 'h3_9', 'h3_10'];
  async function rankData(level) {   // per scenario (and the base): people-weighted score, change against the base, investment per person, for every unit of the level
    const ix = unitIndex(level), ss = [{ id: 'base', name: 'Base', edits: null }].concat(list), base = await scoresOf(ss[0]);
    const n = ix.ids.length, pop = new Float64Array(n), per = {};
    for (let c = 0; c < D.nc; c++) if (ix.u[c] >= 0) pop[ix.u[c]] += D.pop[c] > 0 ? D.pop[c] : 0;
    for (const s of ss) {
      const los = await scoresOf(s), sc = new Float64Array(n), chg = new Float64Array(n), inv = new Float64Array(n);
      for (let c = 0; c < D.nc; c++) { const i = ix.u[c]; if (i < 0 || !(D.pop[c] > 0)) continue; sc[i] += D.pop[c] * los[c]; chg[i] += D.pop[c] * (los[c] - base[c]); }
      for (let i = 0; i < n; i++) if (pop[i] > 0) { sc[i] /= pop[i]; chg[i] /= pop[i]; } else { sc[i] = NaN; chg[i] = NaN; inv[i] = NaN; }
      if (s.edits) {
        const f = factorsOf(s.edits);
        for (let r = 0; r < R.length; r++) {
          if (f[r] === 1) continue;
          const t = touchOf(r), share = new Map(); let tp = 0;
          for (const c of t) if (D.pop[c] > 0 && ix.u[c] >= 0) { tp += D.pop[c]; share.set(ix.u[c], (share.get(ix.u[c]) || 0) + D.pop[c]); }
          if (tp > 0) { const usd = FS.cost([R[r]], [f[r]], cc).cost; share.forEach((p, i) => { inv[i] += usd * p / tp; }); }
        }
        for (let i = 0; i < n; i++) if (pop[i] > 0) inv[i] /= pop[i];
      }
      per[s.id] = { sc, chg, inv };
    }
    const cnt = [];   // the count columns of the cells (people, workplaces, age groups ...) summed over each unit
    for (let k = 1; k < D.ncol; k++) { const v = new Float64Array(n); for (let c = 0; c < D.nc; c++) if (ix.u[c] >= 0) v[ix.u[c]] += D.counts[c * D.ncol + k]; cnt.push({ name: ((D.meta.count_labels || [])[k]) || 'Column ' + k, v }); }
    return { ix, per, pop, cnt };
  }
  window.__rkOldExtraCols = function (level, rows) {   // the Ranking tab asks per level; values aligned with its rows (by id); [] when the level has no census units here
    if (!R || !list.length || !RK_LEVELS.includes(level) || (!D.cbg && !/^h3_/.test(level))) return [];
    const sig = list.map((s) => s.id + s.name).join(',') + '|' + key() + '|' + level;
    if (ranks.sig !== sig) { ranks.sig = sig; ranks.data = null; ranks.pending = null; }
    if (!ranks.data && !ranks.pending) ranks.pending = rankData(level).then((d) => { ranks.data = d; refreshRanking(true); }).catch(() => { ranks.pending = null; });
    if (!ranks.data) return [];
    const ids = ['base'].concat(list.map((s) => s.id));
    if (!rk.a || !ids.includes(rk.a)) rk.a = list[0].id;
    if (rk.b && !ids.includes(rk.b)) rk.b = '';
    const nm = (id) => (id === 'base' ? 'Base' : '“' + list.find((s) => s.id === id).name + '”');
    const at = ranks.data.ix.at, per = ranks.data.per;
    const pick = (arr) => rows.map((r) => { const i = at.get(String(r.id)); return i === undefined || !isFinite(arr[i]) ? null : arr[i]; });
    const arrOf = (id, m) => per[id][RK_KEY[m]], measures = rk.show === 'all' ? ['score', 'change', 'invest'] : [rk.show], out = [];
    out.push({ name: 'People', values: pick(ranks.data.pop), pct: 0, relative: false });
    for (const c of ranks.data.cnt || []) out.push({ name: c.name, values: pick(c.v), pct: 0, relative: false });
    for (const id of [rk.a, rk.b].filter(Boolean)) for (const m of measures) {
      if (id === 'base' && m !== 'score') continue;   // the base has no change and costs nothing
      out.push({ name: 'Scenario ' + nm(id) + ': ' + RK_LABEL[m], values: pick(arrOf(id, m)), pct: 0, relative: m !== 'invest' });
    }
    if (rk.b) for (const m of measures) {
      const a = arrOf(rk.a, m), b = arrOf(rk.b, m), d = Float64Array.from(a, (x, i) => b[i] - x);
      out.push({ name: 'Difference ' + nm(rk.b) + ' − ' + nm(rk.a) + ': ' + RK_LABEL[m], values: pick(d), pct: 0, relative: true });
    }
    return out;
  };
  /* the boxes under the Ranking tab's selectors: which two scenarios of this place to compare, and what to show (their columns join the "Rank by" list) */
  window.__rkOldControlsHTML = function (level) {
    if (!R || !list.length || !RK_LEVELS.includes(level)) return '';
    if (!rk.a || (rk.a !== 'base' && !list.some((s) => s.id === rk.a))) rk.a = list[0].id;
    const opt = (id, name, sel) => '<option value="' + id + '"' + (sel ? ' selected' : '') + '>' + esc(name) + '</option>';
    const sc = [opt('base', 'Base', rk.a === 'base')].concat(list.map((s) => opt(s.id, s.name, rk.a === s.id)));
    const sb = [opt('', 'none', !rk.b), opt('base', 'Base', rk.b === 'base')].concat(list.map((s) => opt(s.id, s.name, rk.b === s.id)));
    const lb = 'style="flex:1;font:12px sans-serif;min-width:90px"';
    return '<div style="display:flex;gap:6px;margin-bottom:6px;flex-wrap:wrap;align-items:flex-end">' +
      '<label ' + lb + '>Scenario A<select id="rkScnA" style="width:100%">' + sc.join('') + '</select></label>' +
      '<label ' + lb + '>Compare with<select id="rkScnB" style="width:100%">' + sb.join('') + '</select></label>' +
      '<label ' + lb + '>Show<select id="rkScnShow" style="width:100%">' + Object.keys(SHOWS).map((k) => opt(k, SHOWS[k], rk.show === k)).join('') + '</select></label></div>';
  };
  window.__rkOldControlsBind = function (el) {
    const again = () => { if (window.__statsTab === 'scorerank') renderRank(); else if (window.__renderActiveTab) window.__renderActiveTab(); };
    const a = el.querySelector('#rkScnA'), b = el.querySelector('#rkScnB'), w = el.querySelector('#rkScnShow');
    if (a) a.addEventListener('change', () => { rk.a = a.value; again(); });
    if (b) b.addEventListener('change', () => { rk.b = b.value; again(); });
    if (w) w.addEventListener('change', () => { rk.show = w.value; again(); });
  };
  function refreshRanking(force) {
    if (!force) { ranks.sig = ''; ranks.pending = null; }
    if (window.__statsTab === 'ranking' && window.__renderActiveTab) window.__renderActiveTab();
    if (window.__statsTab === 'scorerank') renderRank();
  }
  /* ---------------------------------------------------------------- the Ranking tab of the city maps (the nation-wide maps have their own, which takes the same hooks) */
  const rkv = { level: 'blockgroup', by: '', desc: true, rows: 60 };
  function rankLevels() {
    const out = [];
    if (D.cbg && D.bgIds && D.bgIds.length) out.push(['blockgroup', (D.meta && D.meta.unit_label) || 'Census block group']);
    if (D.cbg && D.trIds && D.trIds.length) out.push(['tract', 'Census tract']);
    if (D.cbg && cc === 'US' && D.bgIds && D.bgIds.length) { out.push(['county', 'County']); out.push(['state', 'State']); }
    for (const r of [10, 9, 8]) out.push(['h3_' + r, 'Hexagons (H3 res. ' + r + ')']);
    return out;
  }
  function rankTab() {
    const bar = document.querySelector('#statsPanel .statsTabBtn'); if (!bar || document.getElementById('statsTab_scorerank')) return !!document.getElementById('statsTab_scorerank');
    const tabs = bar.parentNode, btn = document.createElement('button'); btn.className = 'statsTabBtn'; btn.setAttribute('data-tab', 'scorerank'); btn.textContent = 'Ranking';
    tabs.insertBefore(btn, tabs.firstChild);   // the ranking is the first tab
    const panel = document.createElement('div'); panel.id = 'statsTab_scorerank'; panel.className = 'statsTabPanel'; panel.style.display = 'none';
    tabs.parentNode.appendChild(panel);
    tabs.addEventListener('click', (e) => { const t = e.target.closest('.statsTabBtn'); if (!t) return;
      ['scopeBar', 'extCensusRow', 'statsAreaBtnRow'].forEach((id) => { const el = $(id); if (el) el.classList.toggle('scoreHide', /^(scn)?$/.test(t.dataset.tab) || t.dataset.tab === 'scorerank'); }); });
    btn.addEventListener('click', async () => {
      window.__statsTab = 'scorerank';
      document.querySelectorAll('.statsTabBtn').forEach((b) => b.classList.remove('active')); btn.classList.add('active');
      document.querySelectorAll('.statsTabPanel').forEach((p) => { p.style.display = 'none'; }); panel.style.display = 'block';
      panel.innerHTML = '<div class="msg" style="font:12px sans-serif;padding:6px">Loading…</div>';
      style();
      const m = window.__mainMap || window.__map;
      if (!m || m.getZoom() < ((window.SCORE_CFG && SCORE_CFG.minZoom) || 6)) { panel.innerHTML = ''; return; }
      try { if (await prepare()) renderRank(); } catch (err) { panel.innerHTML = '<div class="msg" style="font:12px sans-serif;padding:6px">' + esc(err.message) + '</div>'; }
    });
    return true;
  }
  function renderRank() {
    const el = $('statsTab_scorerank'); if (!el || !R) return;
    const lv = rankLevels(), put = (h) => { el.innerHTML = '<div style="font:12px/1.4 sans-serif;color:#333;padding:4px" id="rkOwn">' + h + '</div>'; };
    if (!lv.length) return put('');
    if (!lv.some((l) => l[0] === rkv.level)) rkv.level = lv[0][0];
    if (!list.length) return put('');
    window.__rkOldExtraCols(rkv.level, []);   // starts the computation of the level (and its result re-renders this tab)
    const d = ranks.data;
    if (!d) return put('<div class="msg">Scoring the scenarios…</div>');
    const rows = d.ix.ids.map((id) => ({ id })), cols = window.__rkOldExtraCols(rkv.level, rows);
    if (!cols.length) return put('<div class="msg">Nothing to show.</div>');
    if (!cols.some((c) => c.name === rkv.by)) rkv.by = cols[cols.length - 1].name;
    const by = cols.find((c) => c.name === rkv.by), order = rows.map((_, i) => i).filter((i) => by.values[i] != null);
    order.sort((a, b) => (rkv.desc ? by.values[b] - by.values[a] : by.values[a] - by.values[b]));
    const fmtv = (c, v) => (v == null ? '' : /investment/.test(c.name) ? fmtUSD(v) : /change|Difference/.test(c.name) ? (v >= 0 ? '+' : '') + fmt1(v) : fmt1(v));
    let h = '<div style="display:flex;gap:6px;margin-bottom:6px;flex-wrap:wrap;align-items:flex-end"><label style="flex:2;font:12px sans-serif">Level<select id="rkOwnLevel" style="width:100%">' + lv.map((l) => '<option value="' + l[0] + '"' + (l[0] === rkv.level ? ' selected' : '') + '>' + l[1] + '</option>').join('') + '</select></label>' +
      '<label style="flex:3;font:12px sans-serif">Rank by<select id="rkOwnBy" style="width:100%">' + cols.map((c) => '<option value="' + esc(c.name) + '"' + (c.name === rkv.by ? ' selected' : '') + '>' + esc(c.name) + '</option>').join('') + '</select></label>' +
      '<button id="rkOwnDir" title="order">' + (rkv.desc ? 'highest first' : 'lowest first') + '</button></div>' + window.__rkOldControlsHTML(rkv.level);
    h += '<table style="border-collapse:collapse;width:100%;font-size:12px"><tr><th style="text-align:left">#</th><th style="text-align:left">Unit</th><th style="text-align:right">People</th>' + cols.map((c) => '<th style="text-align:right;max-width:110px">' + esc(c.name.replace(/^Scenario /, '')) + '</th>').join('') + '</tr>' +
      order.slice(0, rkv.rows).map((i, k) => '<tr style="border-top:1px solid #ddd"><td>' + (k + 1) + '</td><td>' + esc(rows[i].id) + '</td><td style="text-align:right">' + Math.round(d.pop[i]).toLocaleString() + '</td>' +
        cols.map((c) => '<td style="text-align:right">' + fmtv(c, c.values[i]) + '</td>').join('') + '</tr>').join('') + '</table>' +
      '';
    put(h);
    const o = $('rkOwn');
    o.querySelector('#rkOwnLevel').addEventListener('change', (e) => { rkv.level = e.target.value; renderRank(); });
    o.querySelector('#rkOwnBy').addEventListener('change', (e) => { rkv.by = e.target.value; renderRank(); });
    o.querySelector('#rkOwnDir').addEventListener('click', () => { rkv.desc = !rkv.desc; renderRank(); });
    window.__rkOldControlsBind(o);
  }

  /* ---------------------------------------------------------------- install */
  async function open() {   // the scenarios have no panel of their own: the top bar's selector shows them
    style();
    const m = window.__mainMap || window.__map;
    if (!m || m.getZoom() < ((window.SCORE_CFG && SCORE_CFG.minZoom) || 6)) return;
    if (opening) return; opening = true;
    try { await prepare(); } catch (err) { /* the data of the area is not there yet */ }
    opening = false;
  }
  function install() {
    if (window.__goals && !window.__scoreScnHooked) { window.__scoreScnHooked = true; window.__goals.on(() => { onSettings(); }); }
    const btn = document.querySelector('.statsTabBtn[data-tab="scoring"]');
    if (!btn) { setTimeout(install, 500); return; }
    btn.addEventListener('click', () => setTimeout(open, 50));
    const boot = setInterval(() => { if (R || (window.SCORE_CFG && SCORE_CFG.baked)) clearInterval(boot); else open(); }, 300);   // a baked page loads the area's sample only when a custom scenario or score needs it   // the top bar lists the scenarios as soon as the area is in view, without opening a tab
    if (window.SCORE_CFG && SCORE_CFG.baked) {   // a baked page lists the precomputed scenarios from scoring.json and loads the area's sample only when one of them (or any custom scenario or score) is chosen
      loadScoring().then(() => { const t = setInterval(() => {
        if (D) { clearInterval(t); return; }
        const sel = document.getElementById('topBarScenarioSelect'); if (!sel || !sel.options.length) return;
        const sc = SC && SC.scorings && SC.scorings[presetName()], want = [['b_dial', 'Headway ' + hxLabel()]];
        if (goalsDefault()) for (const k of ['goal', 'share']) if (sc && sc[k] && sc[k].factors) want.push(['b_' + k, k === 'goal' ? 'Goal: level of service' : 'Goal: transit share']);
        const html = '<option value="base">' + (sel.options[0] ? sel.options[0].text : 'Base') + '</option>' + want.map((w) => '<option value="' + w[0] + '">' + w[1] + '</option>').join('');
        if (sel.getAttribute('data-stub') !== html) { sel.innerHTML = html; sel.setAttribute('data-stub', html); sel.value = 'base'; }
      }, 400); });
      document.addEventListener('change', async (e) => {
        if (!e.target || e.target.id !== 'topBarScenarioSelect' || D) return;
        const id = e.target.value; if (id === 'base') return;
        await open(); for (let i = 0; i < 300 && !(D && R && list.length); i++) await new Promise((r) => setTimeout(r, 100));
        if (list.some((x) => x.id === id)) window.__scoreScenarios.topBar.show(id).then(() => window.__refreshTopBar && window.__refreshTopBar());
      }, true);
    }
    document.addEventListener('change', (e) => { if (e.target && e.target.id === 'rkScen' && e.target.value) setTimeout(open, 50); }, true);   // the scenario view of the Ranking tab
    /* the Ranking tab is the shared one (ranking/) */   // cities without census units have nothing to rank
    if (window.__goals) window.__goals.on(() => { if (!busy) render(); });   // a goal changed elsewhere (the Place rank tab, another area): the boxes follow
    window.addEventListener('scoringchange', async () => { cache.clear(); sumCache.clear(); version++; if (!D) return; const was = shown; rebuild();
      if (!busy && was !== 'base' && shown === was && list.find((x) => x.id === was && x.builtin)) { await showScenario(was); return; }   // a scenario of the scoring: its route changes follow the scoring
      if (!busy && was !== 'base' && shown === 'base') { await showScenario('base'); return; }   // the scenario does not exist under this scoring
      if (!busy) { render(); refreshRanking(true); } });   // the scoring changed: every scenario is scored again with it

  /* ---------------------------------------------------------------- the scenario settings of the Edit panel: for all cities (shared by every page of the browser) or a custom edit of this city */
  const numIn = (attr, i, v, mn, mx, st) => '<input type="number" data-sg="' + attr + '" data-i="' + i + '" min="' + mn + '" max="' + mx + '" step="' + st + '" value="' + v + '" style="width:54px">';
  function settingsHTML() {
    const g = window.__goals, C = window.__urbanClasses; if (!g || !C) return '';
    const all = setScope === 'all', dr = all ? draftAll : null, gl = all ? (dr ? dr.goals : g.goals()) : (cityGoals || g.goals()), sh = all ? (dr ? dr.shares : g.shares()) : (cityShares || g.shares()), hx = all ? (dr ? dr.hx : hxNow()) : (cityHx != null ? cityHx : hxNow());
    const row = (a, vals, mx) => '<div class="cl" style="display:flex;flex-wrap:wrap;gap:4px">' + C.map((c, i) => '<label title="' + esc(c.name) + ' (degree of urbanization)" style="display:flex;flex-direction:column;font-size:12px">' + esc(c.name) + numIn(a, i, vals[i], 0, mx, 1) + '</label>').join('') + '</div>';
    return '<div class="fe-t">Edit scenarios</div><label>Changes <select data-sg="scope"><option value="all"' + (all ? ' selected' : '') + '>all cities</option><option value="city"' + (all ? '' : ' selected') + '>this city only</option></select></label>' +
      '<label>Headway × ' + numIn('hx', 0, hx, 0.1, 2, 0.05) + '</label><div style="font-size:12px">Level of service goal</div>' + row('goal', gl, 100) + '<div style="font-size:12px">Transit share goal (%)</div>' + row('share', sh, 100) +
      '<div class="fe-row"><button data-sg="reset" title="the defaults, the precomputed scenarios">Reset</button>' + (all ? '' : '<button data-sg="mkdial">Headway scenario</button><button data-sg="mkgoal">Goal scenario</button><button data-sg="mkshare">Share scenario</button>') + '</div>';
  }
  async function makeHeadway(hx) {
    const f = R.map(() => hx);
    await add('Headway ×' + +hx.toFixed(3) + ' (this city)', 'dial', { hx }, editsFrom(f));
  }
  function bindSettings(el, redraw) {
    const g = window.__goals, C = window.__urbanClasses; if (!g || !C) return;
    el.querySelectorAll('[data-sg]').forEach((x) => {
      const k = x.dataset.sg, i = +x.dataset.i;
      if (x.tagName === 'SELECT') x.addEventListener('change', () => { setScope = x.value; redraw(); });
      else if (x.tagName === 'INPUT') x.addEventListener('change', () => {
        const v = +x.value; if (!isFinite(v)) return;
        if (setScope === 'all') {   // staged: the numbers are applied (every city follows) when the user asks to compute
          draftAll = draftAll || { hx: hxNow(), goals: g.goals(), shares: g.shares() };
          if (k === 'hx') draftAll.hx = v; else if (k === 'goal') draftAll.goals[i] = v; else draftAll.shares[i] = v;
          const P = window.__scorePending; if (P) { P.settings = true; P.commit.settings = () => { const d = draftAll; draftAll = null; if (!d) return; g.setHeadway(d.hx); d.goals.forEach((x, j) => g.setGoal(j, x)); d.shares.forEach((x, j) => g.setShare(j, x)); }; if (window.__scorePendingUI) window.__scorePendingUI(); }
        }
        else if (k === 'hx') cityHx = v; else if (k === 'goal') { cityGoals = cityGoals || g.goals(); cityGoals[i] = v; } else { cityShares = cityShares || g.shares(); cityShares[i] = v; }
      });
      else x.addEventListener('click', async () => {
        if (busy) return;
        try {
          if (k === 'reset') {
            if (setScope === 'all') { draftAll = null; const P = window.__scorePending; if (P) { P.settings = false; if (window.__scorePendingUI) window.__scorePendingUI(); } g.setHeadway(0.5); C.forEach((c, i) => { g.setGoal(i, c.goal); g.setShare(i, c.share); }); } else { cityHx = null; cityGoals = null; cityShares = null; }
            redraw();
          } else if (k === 'mkdial') await makeHeadway(cityHx != null ? cityHx : hxNow());
          else if (k === 'mkgoal') await createGoal(false);
          else if (k === 'mkshare') await createShare(false);
        } catch (err) { busy = false; status = 'Failed: ' + err.message; render(); }
      });
    });
  }
  /* the settings changed (here or in another city's page): the headway scenario and the goal scenarios follow them; the defaults are the precomputed ones, so a reset is immediate */
  function onSettings() { clearTimeout(settingsTimer); settingsTimer = setTimeout(onSettings0, 60); }   // a commit sets several values: one update
  async function onSettings0() {
    if (!E || !R) return;
    sumCache.clear(); cache.clear();
    const key = JSON.stringify([window.__goals.goals(), window.__goals.shares()]);
    if (goalsDefault()) { liveB = {}; liveKey = ''; }
    else if (key !== liveKey && !busy) {
      liveKey = key; liveB = {}; rebuild(); version++; render();
      try { await createGoal(true); if (linkNow()) await createShare(true); } catch (err) { busy = false; status = 'Failed: ' + err.message; }
    }
    rebuild(); version++; render(); refreshRanking();
    liveScenarios();
    if (shown !== 'base') await showScenario(shown);
  }
  /* the cities table: the precomputed scenario columns hold for the default settings only; with other settings this area's columns are computed here (the other cities' have no data in this page) */
  /* the population-weighted transit share of an area from its cell scores, by the line of the place; moved to the share the precomputed table gives for the base (the change between scenarios is the line's) */
  function mapShare(l) {
    const m = linkNow(); if (!m || !D || !l) return null;
    let a = 0, w = 0;
    for (let c = 0; c < D.nc; c++) { const p = D.pop[c]; if (!(p > 0)) continue; a += p * FS.shareAt(Math.min(1, Math.max(0, l[c] / 100)), m, offOf(c)); w += p; }
    return w > 0 ? a / w : null;
  }
  function setShareBase(b) {   // base scores of the area: find its row of the table (the one whose base level of service is the closest) and keep the offset to its share
    const f = mapShare(b), sc = presetName() === 'Literature' ? 'Literature' : 'Fit', rows = (SC && SC.table) || [];
    let lo = 0, w = 0; for (let c = 0; c < D.nc; c++) { const p = D.pop[c]; if (p > 0) { lo += p * b[c]; w += p; } }
    lo = w > 0 ? lo / w : NaN;
    let best = null; for (const r of rows) { const e = r.scen && r.scen[sc] && r.scen[sc].base; if (e && e.los != null && (!best || Math.abs(e.los - lo) < Math.abs(best.los - lo))) best = e; }
    shareBase = f != null && best && best.share != null ? { fb: f, pb: best.share } : null;
  }
  function shareMeanOf(los) {
    const v = mapShare(los); if (v == null) return null;
    return shareBase ? Math.min(0.999, Math.max(0, v + shareBase.pb - shareBase.fb)) : v;
  }
  /* the row of this area for the cities table with the current settings: base, headway, level goal and share goal scenarios (computed here, in the area's own page) */
  async function probeRow() {
    if (!goalsDefault()) { liveB = {}; liveKey = JSON.stringify([window.__goals.goals(), window.__goals.shares()]); rebuild(); await createGoal(true); if (linkNow()) await createShare(true); }
    rebuild();
    const b = await scoresOf({ id: 'base', edits: null }), cells = scopeCells('area'); setShareBase(b);
    const out = { base: { los: rowFor({ edits: null }, b, b, cells, D.pop).score, share: window.__scoreScenarios.shareMean(b) } };
    for (const k of ['dial', 'goal', 'share']) {
      const sc = list.find((x) => x.id === 'b_' + k); if (!sc) continue;
      const los = await scoresOf(sc), r = rowFor(sc, los, b, cells, D.pop);
      out[k] = { los: r.score, share: window.__scoreScenarios.shareMean(los), veh: r.vehicles };
    }
    return out;
  }
  if (probeKey) (async () => {   // opened hidden by another city's page: answer with this area's row
    for (let i = 0; i < 600; i++) { try { if (await prepare()) break; } catch (e) { /* not ready */ } await new Promise((r) => setTimeout(r, 1000)); }
    try { window.parent.postMessage({ scoreScnProbe: true, city: probeKey, row: R ? await probeRow() : null }, '*'); } catch (e) { window.parent.postMessage({ scoreScnProbe: true, city: probeKey, row: null }, '*'); }
  })();
  /* the other cities of the table, one after the other (each in a hidden copy of its page, sharing the settings through the browser): their scenario columns follow the settings too */
  async function probeOthers() {
    const tok = ++probeTok, rows = window.__scoreRows || [], me = window.__scoreMe, last = location.pathname.split('/').pop(), page = last.includes('.') ? last : 'map.html';
    window.__scoreLiveOther = {};
    for (const r of rows) {
      if (tok !== probeTok) return;
      if (r.city === me) continue;
      window.__scoreLiveOther[r.city] = 'pending'; window.dispatchEvent(new Event('scorelivescn'));
      const row = await new Promise((res) => {
        const f = document.createElement('iframe');
        f.style.cssText = 'position:fixed;left:-10000px;top:0;width:1200px;height:800px;border:0;opacity:0;pointer-events:none';
        let to = 0; const done = (v) => { clearTimeout(to); window.removeEventListener('message', on); f.remove(); res(v); };
        const on = (e) => { if (e.data && e.data.scoreScnProbe && e.data.city === r.city) done(e.data.row); };
        to = setTimeout(() => done(null), 600000); window.addEventListener('message', on);
        f.src = '../' + r.city + '/' + page + '?scnprobe=' + r.city; document.body.appendChild(f);
      });
      if (tok !== probeTok) return;
      window.__scoreLiveOther[r.city] = row; window.dispatchEvent(new Event('scorelivescn'));
    }
  }
  async function liveScenarios() {
    try {
      const out = {};
      const nonDef = { dial: !precomputed('b_dial'), goal: !precomputed('b_goal'), share: !precomputed('b_share') };
      if (nonDef.dial || nonDef.goal || nonDef.share) {
        const b = await scoresOf({ id: 'base', edits: null }); setShareBase(b);
        for (const k of ['dial', 'goal', 'share']) {
          if (!nonDef[k]) continue;
          const sc = list.find((x) => x.id === 'b_' + k); if (!sc) continue;
          const los = await scoresOf(sc), r = rowFor(sc, los, b, scopeCells('area'), D.pop);
          out[k] = { los: r.score, share: window.__scoreScenarios.shareMean(los), veh: r.vehicles };
        }
      }
      window.__scoreLiveScn = Object.keys(out).length ? out : null;
      if (!window.__scoreLiveScn || probeKey) { probeTok++; window.__scoreLiveOther = null; }
      window.dispatchEvent(new Event('scorelivescn'));
      if (window.__scoreLiveScn && !probeKey) probeOthers();   // this area first, then the others
    } catch (err) { console.warn('scoring live scenarios', err); window.__scoreLiveScn = null; }
  }
  window.__scoreScenPrecomputed = (id) => precomputed(id);
  window.__scoreScenarioSettings = { html: settingsHTML, bind: bindSettings };
  window.__scoreScenarios = { list: () => list, open, shown: () => shown, scoresOf: (id) => scoresOf(list.find((s) => s.id === id) || { id: 'base', edits: null }), create: { share: createShare, dial: createDial, goal: createGoal, equality: createEquality, edits: createEdits }, state: () => ({ R, kind, dial, goalMin }),
    prepare: () => prepare(),
    /* for the top-centre bar of the page: the scenarios to choose from, showing one (the map recolours), and its numbers for the whole area */
    topBar: {
      ready: () => !!(D && api),
      /* the base at the level on show under a baked scoring, before (or without) the scenarios' data: {score, people, money}, or null */
      still: async () => { const lv = levelNow(), at = (await levels()), b = at[presetName()] && at[presetName()][lv] && at[presetName()][lv].base; return b && lv === levelNow() ? { score: b.los, people: b.people, money: (at.money || {})[lv] } : null; },
      options: () => [{ id: 'base', name: 'Base' }].concat(list.map((s) => ({ id: s.id, name: s.name }))),
      shown: () => shown,
      sig: () => hxNow() + '|' + version + '|' + levelNow(),
      show: (id) => showScenario(id),
      summary: async (id) => {
        if (!D || !api) return null;
        const base = { id: 'base', name: 'Base', edits: null }, s = id === 'base' ? base : list.find((x) => x.id === id);
        if (!s) return null;
        const lv = levelNow(), k = id + '|' + lv + '|' + key();
        if (sumCache.has(k)) return sumCache.get(k);
        const LV = await levels(), at = lv !== 'metro' && LV[presetName()] && LV[presetName()][lv], own = id === 'base' ? 'base' : id.slice(2);
        if (at && at.base && at[own] && (id === 'base' || precomputed(id))) return { score: at[own].los, change: at[own].los - at.base.los, people: at.base.people, invest: 0, vehicles: at[own].veh, money: LV.money[lv], perPerson: 0 };
        const row = precomputed(id) && ((SC && SC.table) || []).find((x) => x.city === here()), sets = row && row.scen && row.scen[presetName()], pre = sets && sets[id.slice(2)];
        if (pre && sets.base && lv === 'metro') return { score: pre.los, change: pre.los - sets.base.los, people: pre.people, invest: 0, vehicles: pre.veh, perPerson: 0 };   // the figures of the Ranking tab, at once
        for (let i = 0; i < 40 && !(window.__statsData || {})[lv]; i++) { if (window.__ensureStatsArea) window.__ensureStatsArea(lv); await new Promise((r) => setTimeout(r, 150)); }   // the people of the level come with its statistics
        const b = await scoresOf(base), los = id === 'base' ? b : await scoresOf(s), r = rowFor(s.edits ? s : { edits: null }, los, b, scopeCells('area'), D.pop, lv);
        const out = { score: r.score, change: r.change, people: r.people, invest: r.invest, vehicles: r.vehicles, perPerson: r.perPerson };
        if (id === 'base' || /^b_/.test(id)) out.money = LV.money && LV.money[lv]; else out.local = true;   // lines edited by hand: their vehicles at their price, not a share of the fleet
        sumCache.set(k, out);
        return out;
      },
    },
    shareMean: (los) => shareMeanOf(los) };
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install); else install();
})();
