/* Live rescoring of every city: when the scoring changes (a preset, a curve of the Custom score) the level of service of each city's UN metro area is worked out again in the browser and the ranking follows.
   Each city's `rank_pack.bin(.gz)` (scoring/rank_pack.py: its populated metro cells with their nearest stations, and the stop profiles) is fetched once, in the background; scoring all of them with score.js takes a fraction
   of a second. The numbers are set equal to the published ones for the page's default scoring (a factor per city), so the default ranking is unchanged and only the change is live. */
(function () {
  const CFG = window.SCORE_CFG || {};
  const packs = {};   // city -> pack | 'loading' | null
  let presets = null, timer = 0, busy = false, want = false, started = false;
  const KEYS = ['mean_population', 'median_population', 'mean_unweighted', 'median_unweighted', 'g_dial_dlos', 'g_dial_dsh', 'g_dial_cost', 'g_goal_cost', 'g_goal_dlos', 'g_goal_dsh', 'g_share_cost', 'g_share_dlos', 'g_share_dsh'];

  async function bytes(url) {
    for (const u of [url + '.gz', url]) {
      const r = await fetch(u).catch(() => null); if (!r || !r.ok) continue;
      if (u.endsWith('.gz')) return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
      return r.arrayBuffer();
    }
    return null;
  }
  function parse(buf) {
    const dv = new DataView(buf), hl = dv.getUint32(0, true), h = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, hl))), n = h.n, K = h.K, S = h.S, P = h.P;
    let o = 4 + hl; const take = (T, len) => { const a = new T(buf.slice(o, o + len * T.BYTES_PER_ELEMENT)); o += len * T.BYTES_PER_ELEMENT; return a; };
    const cst = take(Int32Array, n * K), cdist = take(Uint16Array, n * K), pop = take(Float32Array, n), grp = take(Int32Array, n), areas = h.areas ? take(Uint8Array, n) : null, unit = h.unit ? take(Int32Array, n) : null, md = take(Int8Array, S * P), hh = take(Float32Array, S * P), vv = take(Float32Array, S * P), np = take(Int32Array, S);
    return { n, K, S, P, G: h.G, cst, cdist, pop, grp, areas, unit, md, hh, vv, np, ss: new Float32Array(S * P), los: new Float32Array(n) };
  }
  const rows = () => { const d = window.__rkDATA; return d && d.levels && d.levels.metro ? d.levels.metro : null; };
  const urlOf = (id) => new URL('../' + id + '/web/' + id + '/rank_pack.bin', location.href).href;
  async function loadAll() {
    const R = rows(); if (!R) return false;
    const todo = R.filter((r) => packs[r.id] === undefined), lanes = (navigator.hardwareConcurrency || 8) <= 4 || (navigator.deviceMemory || 8) <= 4 ? 1 : 3;   // a few at a time: a slow link or a small device is not flooded
    todo.forEach((r) => { packs[r.id] = 'loading'; });
    let next = 0;
    let loaded = 0; const B = window.__scoreBusy;
    await Promise.all(Array.from({ length: lanes }, async () => {
      while (next < todo.length) { const r = todo[next++]; try { const b = await bytes(urlOf(r.id)); packs[r.id] = b ? parse(b) : null; } catch (e) { packs[r.id] = null; } loaded++; if (B && todo.length) B.progress('rank', 0.5 * loaded / todo.length, 'Loading the cities\' data'); }
    }));
    return true;
  }
  /* level of service of the pack's cells with the scoring `p` (headways times `hs`): -> {mean, unw, med} of its res-9 groups */
  const AREAS = [['core', 2], ['official', 4], ['municipality', 8]];   // the bits of rank_pack.AREA_BITS
  function measure(pk, p, hs, all) {
    const S = Scoring.prepare(p);
    let hh = pk.hh; if (hs !== 1) { hh = new Float32Array(pk.hh.length); for (let i = 0; i < hh.length; i++) hh[i] = pk.hh[i] * hs; }
    Scoring.stopScores(S, pk.md, hh, pk.vv, pk.S * pk.P, pk.ss);
    Scoring.cellScores(S, pk.cst, pk.cdist, pk.n, pk.K, pk.P, pk.np, pk.md, pk.ss, pk.los, null);
    const agg = (bit) => {
      const gp = new Float64Array(pk.G), gl = new Float64Array(pk.G);
      for (let c = 0; c < pk.n; c++) { if (pk.areas && !(pk.areas[c] & bit)) continue; gp[pk.grp[c]] += pk.pop[c]; gl[pk.grp[c]] += pk.pop[c] * pk.los[c]; }   // one area of the pack (it also holds the cells of the other areas)
      const idx = []; let tp = 0, tl = 0, su = 0;
      for (let g = 0; g < pk.G; g++) if (gp[g] > 0) { gl[g] /= gp[g]; idx.push(g); tp += gp[g]; tl += gp[g] * gl[g]; su += gl[g]; }
      idx.sort((a, b) => gl[a] - gl[b]);
      let acc = 0, med = NaN; for (const g of idx) { acc += gp[g]; if (acc >= tp / 2) { med = gl[g]; break; } }
      let acc2 = 0, medU = NaN; const half = idx.length / 2; for (let i = 0; i < idx.length; i++) { acc2++; if (acc2 >= half) { medU = gl[idx[i]]; break; } }
      return { mean: tp ? tl / tp : NaN, unw: idx.length ? su / idx.length : NaN, med, medU };
    };
    const out = agg(1);
    if (all && pk.areas) { out.by = {}; for (const [lv, bit] of AREAS) out.by[lv] = agg(bit); }   // the other levels of the ranking (core, region, municipality)
    return out;
  }
  async function defaults() { if (!presets) { try { presets = await (await fetch(CFG.presets)).json(); } catch (e) { presets = []; } } return presets[0] && presets[0].params; }
  const baseline = new WeakMap();
  const goalsDefault = () => { const g = window.__goals, C = window.__urbanClasses; if (!g || !C) return true; const a = g.goals(), b = g.shares(); return C.every((c, i) => a[i] === c.goal && b[i] === c.share); };
  async function apply() {
    const R = rows(), P = window.__scoreApi && window.__scoreApi.params && window.__scoreApi.params(), d0 = await defaults();
    if (!R || !P || !d0) return;
    let done = 0; const B = window.__scoreBusy;
    for (const r of R) {
      if (B) B.progress('rank', 0.5 + 0.5 * done++ / R.length, 'Updating the ranking of the cities');
      await new Promise((res) => setTimeout(res, 0));   // the bar and the page get a turn between cities
      const pk = packs[r.id]; if (!pk || pk === 'loading') continue;
      if (!r.__canon) r.__canon = Object.fromEntries(KEYS.map((k) => [k, r[k]]));
      /* what the default scoring gives is the same at every update: measured once per city (the headway x0.5 gain and the share gain at the defaults too) */
      let bs = baseline.get(pk); if (!bs) { const m0b = measure(pk, d0, 1, true); bs = { m0: m0b, h0: measure(pk, d0, 0.5).mean - m0b.mean, g0: undefined }; baseline.set(pk, bs); }
      const m0 = bs.m0, m = measure(pk, P, 1, true), c = r.__canon;
      /* the published number counts the people the cells do not reach (no station within walking distance) as 0, so it is the cells' number times a share of the people: kept per city and measure */
      const k = (c0, m1) => (m1 > 1e-9 && isFinite(c0) ? c0 / m1 : 1);
      const fx = { mean_population: k(c.mean_population, m0.mean), mean_unweighted: k(c.mean_unweighted, m0.unw), median_population: k(c.median_population, m0.med), median_unweighted: k(c.median_unweighted, m0.medU) };
      r.mean_population = +(m.mean * fx.mean_population).toFixed(2); r.mean_unweighted = +(m.unw * fx.mean_unweighted).toFixed(2);
      if (isFinite(m.med)) r.median_population = +(m.med * fx.median_population).toFixed(2);
      if (isFinite(m.medU)) r.median_unweighted = +(m.medU * fx.median_unweighted).toFixed(2);
      /* the headway scenario of the ranking: its factor is the one set in the scenario settings (0.5 by default); at 0.5 the gain follows the live scores (published gain times the live gain over the gain at the default scoring),
         at another factor it is the live gain itself and the investment goes with the extra frequency (1 / factor - 1, 1 at the default) */
      const hx = window.__goals && isFinite(window.__goals.headway()) ? window.__goals.headway() : 0.5, atDef = Math.abs(hx - 0.5) < 1e-9;
      if (c.g_dial_dlos != null) {
        if (atDef) { const h0 = bs.h0, h1 = measure(pk, P, 0.5).mean - m.mean; if (Math.abs(h0) > 1e-9) r.g_dial_dlos = +(c.g_dial_dlos * h1 / h0).toFixed(3); }
        else r.g_dial_dlos = +((measure(pk, P, hx).mean - m.mean) * fx.mean_population).toFixed(3);
      }
      if (c.g_dial_cost != null) r.g_dial_cost = atDef ? c.g_dial_cost : +(c.g_dial_cost * (1 / hx - 1)).toFixed(3);
      if (c.g_dial_dsh != null && window.__scoreCustomShareGain && window.__scoreRankGoal === 'dial') {   // the share change is only shown for the headway goal: worked out when that is chosen   // its change of the transit share: the published change times the live change over the change at the default scoring
        try {
          if (bs.g0 === undefined) bs.g0 = await window.__scoreCustomShareGain(r.id, d0, 0.5);
          const g1 = await window.__scoreCustomShareGain(r.id, P, hx), g0 = bs.g0;
          if (g0 && g1 != null && Math.abs(g0) > 1e-9) r.g_dial_dsh = +(c.g_dial_dsh * g1 / g0).toFixed(3);
        } catch (e) { /* keeps the published change */ }
      }
      /* the goals of the two goal scenarios are searched per place: the published numbers are those of the default goals, with other goals the columns are left out (reset brings them back) */
      for (const k of ['g_goal_cost', 'g_goal_dlos', 'g_goal_dsh', 'g_share_cost', 'g_share_dlos', 'g_share_dsh']) if (c[k] != null) r[k] = goalsDefault() ? c[k] : null;
      for (const [lv] of AREAS) {   // the same for the other levels: their published numbers times the live change of the place's cells inside the level
        const rr = ((window.__rkDATA.levels[lv]) || []).find((x) => x.id === r.id), a1 = m.by && m.by[lv], a0 = bs.m0.by && bs.m0.by[lv]; if (!rr || !a1 || !a0) continue;
        if (!rr.__canon) rr.__canon = Object.fromEntries(KEYS.map((q) => [q, rr[q]]));
        const cc = rr.__canon, kk = (c0, x0) => (x0 > 1e-9 && isFinite(c0) ? c0 / x0 : 1);
        if (isFinite(a1.mean)) rr.mean_population = +(a1.mean * kk(cc.mean_population, a0.mean)).toFixed(2);
        if (isFinite(a1.unw)) rr.mean_unweighted = +(a1.unw * kk(cc.mean_unweighted, a0.unw)).toFixed(2);
        if (isFinite(a1.med)) rr.median_population = +(a1.med * kk(cc.median_population, a0.med)).toFixed(2);
        if (isFinite(a1.medU)) rr.median_unweighted = +(a1.medU * kk(cc.median_unweighted, a0.medU)).toFixed(2);
      }
      r.__live = true;
    }
    window.__rkLiveVersion = (window.__rkLiveVersion || 0) + 1;
    try { if (window.__statsTab === 'ranking' && window.__renderActiveTab) window.__renderActiveTab(); } catch (e) { /* the panel is closed */ }
    window.dispatchEvent(new CustomEvent('scorelive', { detail: { cities: R.filter((r) => r.__live).length } }));
  }
  /* the packs of all the cities (about 50 MB) are fetched only when a tab that shows the cities is open; until then the change waits */
  const SHOWS = { ranking: 1, scoring: 1 };
  let waiting = false;
  function visible() { return !!SHOWS[window.__statsTab]; }
  async function run() {
    if (!visible()) { if (!waiting) { waiting = true; const iv = setInterval(() => { if (visible()) { clearInterval(iv); waiting = false; run(); } }, 700); } return; }
    if (busy) { want = true; return; }
    busy = true;
    if (window.__scoreBusy) window.__scoreBusy.start('rank', 'Updating the ranking of the cities');
    try { if (await loadAll()) { await new Promise((r) => setTimeout(r, 0)); await apply(); } } catch (e) { /* the ranking keeps the published numbers */ }
    if (window.__scoreBusy) window.__scoreBusy.done('rank');
    busy = false; if (want) { want = false; schedule(); }
  }
  function schedule() { clearTimeout(timer); timer = setTimeout(run, 150); }
  window.addEventListener('scoringchange', () => { started = true; schedule(); });
  window.addEventListener('scorerankgoal', () => { if (window.__scoreRankGoal === 'dial') { started = true; schedule(); } });
  if (window.__goals) window.__goals.on(() => { started = true; schedule(); });   // the scenario settings (headway factor, goals) changed
  /* the pack of one city, fetched on demand (the ranking fetches all of them in the background and shares this cache) */
  async function pack(id) {
    if (packs[id] && packs[id] !== 'loading') return packs[id];
    try { const b = await bytes(urlOf(id)); packs[id] = b ? parse(b) : null; } catch (e) { packs[id] = null; }
    return packs[id];
  }
  /* the profiles of the scenarios of one city (scen_pack.bin; scen_goals.bin): {name: {md, hh, vv, np}} */
  const scens = {};
  async function scenarios(id, file = 'scen_pack.bin') {
    const key = id + '/' + file; if (scens[key]) return scens[key];
    return (scens[key] = readScenarios(id, file));
  }
  async function readScenarios(id, file) {
    try {
      const b = await bytes(new URL('../' + id + '/web/' + id + '/' + file, location.href).href); if (!b) return null;
      const dv = new DataView(b), hl = dv.getUint32(0, true), h = JSON.parse(new TextDecoder().decode(new Uint8Array(b, 4, hl))), n = h.S * h.P;
      let o = 4 + hl; const take = (T, len) => { const a = new T(b.slice(o, o + len * T.BYTES_PER_ELEMENT)); o += len * T.BYTES_PER_ELEMENT; return a; };
      const out = {}; for (const nm of h.names) out[nm] = { md: take(Int8Array, n), hh: take(Float32Array, n), vv: take(Float32Array, n), np: take(Int32Array, h.S) };
      return out;
    } catch (e) { return null; }
  }
  /* level of service of each res-9 group of the pack (people-weighted over its cells) with the scoring `p`; `sc`: the profiles of a scenario instead of the base ones */
  function groupScores(pk, p, sc) {
    const S = Scoring.prepare(p), md = sc ? sc.md : pk.md, hh = sc ? sc.hh : pk.hh, vv = sc ? sc.vv : pk.vv, np = sc ? sc.np : pk.np;
    Scoring.stopScores(S, md, hh, vv, pk.S * pk.P, pk.ss);
    Scoring.cellScores(S, pk.cst, pk.cdist, pk.n, pk.K, pk.P, np, md, pk.ss, pk.los, null);
    const gp = new Float64Array(pk.G), gl = new Float64Array(pk.G);
    for (let c = 0; c < pk.n; c++) { gp[pk.grp[c]] += pk.pop[c]; gl[pk.grp[c]] += pk.pop[c] * pk.los[c]; }
    for (let g = 0; g < pk.G; g++) gl[g] = gp[g] > 0 ? gl[g] / gp[g] : NaN;
    return gl;
  }
  window.__scoreLive = { run: schedule, measure, packs: () => packs, pack, groupScores, defaults, scenarios };
})();
