/* The map editor on a national map: what score_edit.js asks of the page's scoring, over the stations of the whole country (stop_*.bin) and the lines of routes/ (code/editor_routes.py), read when the editor
 * opens. The edited stations' services replace the baked ones in the national sample (sdb_scoring.js), which every colour, table and card of a Custom score is made of (national_scoring.js). */
(function () {
  'use strict';
  const CFG = window.NATION_CFG, api = window.__scoreApi; if (!CFG || !CFG.editor || !api || !window.ScoreEdit) return;
  let D = null, loading = null, version = 0;
  const get = async (f, A) => new A(await new Response((await fetch(CFG.area + f + '.gz')).body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
  async function read() {
    const [meta, md, hh, vv, np] = await Promise.all([fetch(CFG.area + 'meta.json').then((r) => r.json()), get('stop_mode.bin', Int8Array), get('stop_h.bin', Float32Array), get('stop_v.bin', Float32Array), get('stop_np.bin', Int32Array)]);
    meta.build_params = api.baked().find((p) => p.name === CFG.editor.built).params;   // the scoring that chose the services kept at each station
    return { path: CFG.area, meta, md, hh, vv, np, S: meta.S, P: meta.P, nc: 0, ss: null, editOptions: { gz: true, parts: true, clip: CFG.editor.clip } };
  }
  /* the value of the network of every area with the edits: the rows of the ranking, of which the top bar, the scenarios and the investment are made (score_costs.js: what a line changes, by municipality) */
  let wanted = 0;
  function network() {
    const E = D && D.edit, tables = [window.__rkDATA, window.__rkTOP].filter((q) => q && q.levels), me = ++wanted; if (!E || !tables.length) return;
    const by = E.hasEdits() && api.presetName() === 'Custom' ? window.__scoreCosts && window.__scoreCosts.byPlace(E) : new Map(); if (!by) { setTimeout(() => { if (me === wanted) network(); }, 700); return; }
    for (const { levels: L } of tables) {
      const stateOf = new Map((L.county || []).map((r) => [String(r.id), r.state])), sum = {}; let done = 0;
      const put = (k, v) => { const a = sum[k] || (sum[k] = { vkm: 0, veh: 0, cap: 0 }); a.vkm += v.vkm; a.veh += v.vehicles / 1e6; a.cap += v.build / 1e6; };
      by.forEach((v, id) => { const c = [...stateOf.keys()].find((q) => id.startsWith(q)); put('place|' + id, v); put('county|' + c, v); put('state|' + stateOf.get(c), v); });
      for (const level of Object.keys(L)) for (const r of L[level]) {
        let d = null; if (r.munis) { for (const m of r.munis) { const v = sum['place|' + m]; if (v) { d = d || { vkm: 0, veh: 0, cap: 0 }; for (const c in d) d[c] += v[c]; } } } else d = sum[level + '|' + (level === 'state' ? r.state : r.id)];
        if (!d && !r.__net) continue; if (!r.__net) r.__net = { vkm: r.vkm, veh: r.veh, cap: r.cap };
        for (const c in r.__net) r[c] = d ? Math.max(0, (r.__net[c] || 0) + d[c]) : r.__net[c]; done++;
      }
      if (done && window.__statsTab === 'ranking' && window.__renderActiveTab) window.__renderActiveTab();
    }
  }
  { const f = window.__onRankRendered; let last = null; window.__onRankRendered = function () { if (f) f(); if (window.__rkDATA !== last) { last = window.__rkDATA; network(); } }; }   // the full tables come after the short ones
  window.addEventListener('scoringchange', network);   // the edits belong to the Custom score
  Object.assign(api, {
    load: () => loading || (loading = read().then((d) => (D = d)).catch((e) => { console.warn('editor', e); loading = null; return null; })), area: () => D,
    recomputeEdit: () => { const E = D && D.edit; if (!E) return; version++; network(); api.setEdited(E.hasEdits() ? { profiles: { md: D.md, hh: D.hh, vv: D.vv, np: D.np, S: D.S, P: D.P, version, after: E.afterRows } } : null); },
  });
})();
