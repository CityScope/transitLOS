/* A compared place under the Custom scoring: its level of service is worked out here from its rank pack (cells with their nearest stations, rank_pack.bin) with the curves of the Custom scoring, and its
 * census columns, population, density and spatial blocks come from its custom pack (custom_pack.bin: one row per res-9 cell, a few MB at most). Both files are fetched only when a place is chosen in a
 * compare that needs them. The result has the shape of a place's compare data, so the tabs show it like any other; its correlation is computed here by the same code as the open place's (corlive.js).
 * window.__scoreCustomView(place, area, d0) -> the view, or null while it loads / is worked out (the tab is drawn again when it is ready). */
(function () {
  'use strict';
  const urlOf = (place) => new URL('../' + place + '/web/' + place + '/custom_pack.bin', location.href).href;
  const cps = {}, views = {}, gains = new Map(), prep = new WeakMap();
  let version = 0;
  async function bytes(url) {   // the .gz of the big files (the server does not compress .bin), else the file itself
    for (const u of [url + '.gz', url]) {
      const r = await fetch(u).catch(() => null); if (!r || !r.ok) continue;
      if (u.endsWith('.gz')) return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
      return r.arrayBuffer();
    }
    return null;
  }
  function parse(buf) {
    const dv = new DataView(buf), hl = dv.getUint32(0, true), h = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, hl))), n = h.n;
    let o = 4 + hl; const take = (T, len) => { const a = new T(buf.slice(o, o + len * T.BYTES_PER_ELEMENT)); o += len * T.BYTES_PER_ELEMENT; return a; };
    const bits = take(Uint8Array, n), pop = take(Float32Array, n), dens = take(Float32Array, n), cor = take(Float32Array, n), blocks = take(Uint16Array, h.areas.length * n), cols = take(Uint8Array, h.columns.length * n);
    return { h, n, bits, pop, dens, cor, blocks, cols };
  }
  const BIT = { metro: 1, core: 2, official: 4, municipality: 8 };
  function build(cp, gl, area, k) {   // k: the factor that makes the default scoring give the published level of service of the area back
    const ai = cp.h.areas.indexOf(area); if (ai < 0) return null;
    const rows = []; for (let i = 0; i < cp.n; i++) if ((cp.bits[i] & BIT[area]) && cp.pop[i] > 0) rows.push(i);
    if (!rows.length) return null;
    const v = { population: rows.map((i) => cp.pop[i]), level_of_service: rows.map((i) => (isFinite(gl[i]) ? gl[i] * k : 0)),   // a cell no station reaches has no service: level 0, as in the published numbers
       __blocks: rows.map((i) => cp.blocks[ai * cp.n + i]), equity_curve: { field: cp.h.density }, __custom: true };
    v.population_per_km2_buffer_3km = rows.map((i) => cp.cor[i]); v[cp.h.density] = rows.map((i) => cp.dens[i]);
    cp.h.columns.forEach((nm, k) => { const lo = cp.h.lo[k], hi = cp.h.hi[k]; v[nm] = rows.map((i) => { const q = cp.cols[k * cp.n + i]; return q === 255 ? null : lo + q / 254 * (hi - lo); }); });
    return v;
  }
  window.addEventListener('scoringchange', () => { version++; Object.keys(views).forEach((k) => delete views[k]); });
  const shares = {};
  const loading = {};
  async function custom(place) {   // one load per place: a second caller waits for it (it used to see the empty slot and cache a failure)
    if (cps[place] === undefined) { cps[place] = null; loading[place] = (async () => { const b = await bytes(urlOf(place)); cps[place] = b ? parse(b) : false; return cps[place]; })(); }
    return loading[place] ? loading[place] : cps[place];
  }
  /* a place's cells in an area with an observed share, and what share.js needs of the areas; they do not change with the scoring: made once. null without such areas */
  function relationOf(pk, cp) {
    const sh = cp && cp.h.share; if (!pk || !sh || !sh.lon || !pk.unit) return null;
    let r = prep.get(pk); if (r) return r;
    const idx = []; for (let c = 0; c < pk.n; c++) if (pk.unit[c] >= 0 && pk.pop[c] > 0) idx.push(c);   // every cell of the pack: an area reaches beyond the metro area
    const unit = Int32Array.from(idx, (c) => pk.unit[c]), pop = Float64Array.from(idx, (c) => pk.pop[c]), has = new Uint8Array(sh.obs.length); unit.forEach((u) => { has[u] = 1; });
    const w = Float64Array.from(sh.weight, (x, u) => (has[u] ? x : 0));
    r = { idx, w, model: sh.moved && sh.moved.census ? 'census' : 'los', cd: { unit, pop, obs: Float64Array.from(sh.obs), weight: w, near: ScoreShare.neighbours(sh.lon, sh.lat, sh.around[0]), around: sh.around[1], base: sh.base, moved: sh.moved } };
    prep.set(pk, r); return r;
  }
  const scoresOf = (L, pk, r, p, prof) => { L.groupScores(pk, p, prof); return Float64Array.from(r.idx, (c) => pk.los[c] / 100); };
  const meanOf = (w, v) => { let a = 0, b = 0; for (let u = 0; u < w.length; u++) { a += w[u]; b += w[u] * v[u]; } return a ? b / a : null; };
  /* the change of the people-weighted transit share (points) of the headway x0.5 scenario under the scoring `params`: the place's line on today's scores, applied to the scenario's */
  window.__scoreCustomShareGain = async function (place, params, hs) {
    const L = window.__scoreLive, p = params || (window.__scoreApi && window.__scoreApi.params && window.__scoreApi.params());
    if (!L || !p || !window.ScoreShare) return null;
    const gk = place + '|' + JSON.stringify(p) + '|' + hs; if (gains.has(gk)) return gains.get(gk);   // the same scoring and factor as before
    const [pk, cp, sp] = await Promise.all([L.pack(place), custom(place), L.scenarios(place)]), r = relationOf(pk, cp); if (!r) return null;
    const mult = hs == null ? 0.5 : hs, prof = Math.abs(mult - 0.5) < 1e-9 && sp && sp.dial ? sp.dial : { md: pk.md, hh: Float32Array.from(pk.hh, (x) => x * mult), vv: pk.vv, np: pk.np };   // x0.5: the profiles of the scenario pack; another factor: the stops' headways times it
    const S0 = scoresOf(L, pk, r, p, null), line = ScoreShare.relate(S0, r.cd, r.model), off = ScoreShare.shifts(S0, r.cd, line), S1 = scoresOf(L, pk, r, p, prof);
    const a = meanOf(r.w, ScoreShare.shares(S0, r.cd, line, off)), b = meanOf(r.w, ScoreShare.shares(S1, r.cd, line, off)), res = a == null ? null : 100 * (b - a);
    gains.set(gk, res); if (gains.size > 60) gains.delete(gains.keys().next().value); return res;
  };
  /* the transit share the Custom scoring gives a place (share.js: the line and the modifiers): {r2 (of the areas' shares), share (people-weighted), levels (R2 of the three models)}, or null without areas */
  window.__scoreCustomShare = async function (place, params) {
    const L = window.__scoreLive, p = params || (window.__scoreApi && window.__scoreApi.params && window.__scoreApi.params());
    if (!L || !p || !window.ScoreShare) return null;
    const k = place + '|' + JSON.stringify(p); if (shares[k] !== undefined) return shares[k];
    const [pk, cp] = await Promise.all([L.pack(place), custom(place)]), r = relationOf(pk, cp); if (!r) return (shares[k] = null);
    const S = scoresOf(L, pk, r, p, null), f = ScoreShare.relate(S, r.cd, r.model);
    return (shares[k] = { r2: f.r2, share: meanOf(r.w, f.pred), levels: ScoreShare.levels(S, r.cd) });
  };
  window.__scoreCustomView = function (place, area, d0, scen) {
    const k = place + '|' + area + '|' + (scen || 'base') + '|' + version;
    if (views[k] !== undefined) return views[k];
    views[k] = null;   // being prepared
    (async () => {
      try {
        const L = window.__scoreLive, p = window.__scoreApi && window.__scoreApi.params && window.__scoreApi.params();
        if (!L || !p) return;
        await custom(place);
        const [pk] = await Promise.all([L.pack(place)]);
        const cp = cps[place]; if (!cp || !pk) { views[k] = false; return; }
        const d = await L.defaults(), g0 = d ? L.groupScores(pk, d) : null, pub = cp.h.pub && cp.h.pub[area];
        let fac = 1;
        if (g0 && pub > 0) { let s = 0, t = 0; const ai = cp.h.areas.indexOf(area); for (let i = 0; i < cp.n; i++) if ((cp.bits[i] & BIT[area]) && cp.pop[i] > 0) { s += cp.pop[i] * (isFinite(g0[i]) ? g0[i] : 0); t += cp.pop[i]; } if (s > 0) fac = pub / (s / t); }
        const sp = scen ? (await L.scenarios(place) || {})[scen] : null; if (scen && !sp) { views[k] = false; return; }
        const v = build(cp, L.groupScores(pk, p, sp), area, fac); if (!v) { views[k] = false; return; }
        if (d0 && window.__scoreCorLive) { try { v.correlation = await window.__scoreCorLive.compute(area, d0, () => false, v); } catch (e) { /* no correlation for this place */ } }
        if (k.endsWith('|' + version)) { views[k] = v; if (window.__renderActiveTab) window.__renderActiveTab(); }
      } catch (e) { views[k] = false; }
    })();
    return null;
  };
})();
