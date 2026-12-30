/* The hexagons of the potential borders (potflags.js): `markers.bin.gz` of the map (transitlos.web.marker_cells), every inhabited hexagon of the markers' level with its density, its baked scores and whether it can
 * take housing. The rule is that of the Potential tab: a national map has one model for the whole country, a city map that of the area. A national map has {area, markers, columns} in NATION_CFG, a city map {markers: {url, columns}} in SCORE_CFG. */
(function () {
  'use strict';
  const N = window.NATION_CFG, S = window.SCORE_CFG, F = N ? N.markers : S && S.markers && S.markers.columns, url = N ? N.area + 'markers.bin.gz' : F && S.markers.url; if (!F) return;
  let M = null, asked = null; const api = () => window.__scoreApi, tell = () => window.dispatchEvent(new Event('potcells'));
  function read() {
    return asked || (asked = (async () => {
      const r = await fetch(url); if (!r.ok) throw new Error(url + ' ' + r.status);
      const buf = await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer(), [n, L] = new Uint32Array(buf, 0, 2), big = new BigUint64Array(buf, 8, n), col = {}, ids = new Array(n), lon = new Float64Array(n), lat = new Float64Array(n);
      F.forEach((c, k) => { col[c] = new Float32Array(buf, 8 + 8 * n + 4 * n * k, n); }); let t = performance.now();
      for (let i = 0; i < n; i++) { ids[i] = big[i].toString(16); const q = window.h3.cellToLatLng(ids[i]); lat[i] = q[0]; lon[i] = q[1]; if ((i & 1023) === 0 && performance.now() - t > 25) { await new Promise((f) => setTimeout(f, 0)); t = performance.now(); } }
      /* the coarse census area of every hexagon (a city map): [[level, bytes per number, [ids]], ...] after the numbers */
      let at = 8 + 8 * n + 4 * n * F.length; const areas = {};
      if (L) {
        const end = buf.byteLength - 4, size = new DataView(buf).getUint32(end, true);
        JSON.parse(new TextDecoder().decode(new Uint8Array(buf, end - size, size))).forEach(([level, b, names]) => { at += -at & 3; areas[level] = { ids: names, of: new (b === 2 ? Uint16Array : Uint32Array)(buf, at, n) }; at += b * n; });
      }
      M = { n, col, ids, lon, lat, areas, res: n ? window.h3.getResolution(ids[0]) : 9 }; tell();
    })().catch((e) => { asked = null; console.warn('markers', e); }));
  }
  /* a city: its first preset (Fit), another preset, or a scoring worked out in the page */
  function city() {
    const A = api(), p = A && A.params && A.params(), P = (A && A.presets && A.presets()) || [], scn = window.__scoreScenarios && window.__scoreScenarios.shown ? window.__scoreScenarios.shown() : 'base'; if (!p) return null;
    const j = JSON.stringify(p), i = P.findIndex((q) => JSON.stringify(q.params) === j);
    return window.__scoreEditOn || scn !== 'base' || i < 0 ? { key: j + '|' + scn } : { key: P[i].name, column: i === 0 ? 'level_of_service' : 'level_of_service_literature' };
  }
  const clamp = (v) => Math.max(0, Math.min(100, v)), live = () => (N ? api().presetName() === 'Custom' : !(city() || {}).column);
  /* the sampled rows of the whole country under the scoring on show: the potential of every place follows their curves (stats_potential.js) */
  const country = () => (window.__scopeData && window.__scopeData('country')) || null;
  if (N) window.__potCountry = country;
  let now = null;   // the scoring of the pass under way
  window.__potSource = {
    load: read, cells: () => { if (!M) read(); return M; }, live,
    key: () => {
      if (!N) { now = city(); return now && now.key + '|' + (window.__statsVersion || 0); }
      now = { column: N.columns[api().presetName()] }; return api().presetName();
    },
    table: () => { if (N) return country(); const d = (window.__statsData || {}).metro; if (!d && window.__ensureStatsArea) window.__ensureStatsArea('metro'); return d; },
    value: (field, i) => { const c = M.col[field] || M.col.density; return c ? c[i] : null; },   // a city's file has the density of its own curve
    own: (i) => { const c = M.col.own_density || M.col.pop_density; return c ? c[i] : null; }, people: (i) => M.col.population[i],
    score: (i) => {
      if (now && now.column) return M.col[now.column][i]; const id = M.ids[i], v = window.__scoreCellValue && window.__scoreCellValue(id, window.h3.getResolution(id)); if (!v) return null;
      return N && api().colour() !== 'diff' ? clamp(M.col[N.columns.Fit][i] + v.score - v.base) : v.score;
    },
    blocked: (i) => M.col.unbuildable_share[i] >= 0.5,
  };
  if (N) { const wait = setInterval(() => { const b = document.getElementById('scopeBar'); if (!b) return; clearInterval(wait); let t = 0; new MutationObserver(() => { clearTimeout(t); t = setTimeout(tell, 200); }).observe(b, { childList: true, subtree: true, characterData: true }); }, 500); }
})();
