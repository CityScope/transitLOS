/* The cards of the map: what a stop, a line and a place (hexagon or census polygon) show when they are clicked. One look for the three: a header with the one figure that sums the thing up, what makes
 * that figure, then what it is connected to (a stop's lines, a line's stops, the stops a place reaches), each of them a click away. On a computer a popup at the place, on a phone a sheet at the bottom.
 *
 *   __stopCard(event)            the click on a stop (transitlos.map stops overlay calls it)
 *   __routeCard({label, mode, color, lngLat})
 *   __areaCard(ctx, opts, help)  the html of a place (transitlos.map.cell_popup calls it); __cellPopupExtra fills in what has to be loaded
 */
(function () {
  'use strict';
  const CFG = window.SCORE_CFG || {}, map = () => window.__mainMap || window.__map, MODES = ['bus', 'tram', 'rail'], NAME = { bus: 'Bus', tram: 'Tram', rail: 'Rail' }, COL = { bus: '#8b0000', tram: '#b38f00', rail: '#006400' };
  const esc = (t) => String(t == null ? '' : t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])), pretty = (t) => String(t == null ? '' : t).replace(/_/g, ' ').trim();
  const ok = (v) => v != null && isFinite(v), num = (v) => (!ok(v) ? '–' : Math.abs(v) >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : Math.abs(v) >= 1e4 ? Math.round(v / 1e3) + 'k' : Math.abs(v) >= 100 ? (+(+v).toPrecision(3)).toLocaleString('en-US') : Math.abs(v) >= 10 ? Math.round(v) : (+v).toFixed(1).replace(/\.0$/, ''));
  const pct = (v) => (ok(v) ? (v >= 0.0995 || v === 0 ? Math.round(100 * v) : (100 * v).toFixed(1)) + '%' : '–'), every = (h) => (!ok(h) ? '–' : h >= 90 ? 'Every ' + (h / 60).toFixed(h >= 600 ? 0 : 1).replace(/\.0$/, '') + ' h' : 'Every ' + (h < 9.95 ? (+h).toFixed(1).replace(/\.0$/, '') : Math.round(h)) + ' min');
  const ramp = (v) => { try { return window.__scoreRamp ? window.__scoreRamp(v) : 'hsl(' + 1.2 * v + ',60%,45%)'; } catch (e) { return '#888'; } };
  const K = () => window.FancyMaps.popup.kit;   // the shared popup parts (fancymaps), in the page with the cell popup
  const ink = (c) => K().ink(c);
  const lum = (c) => { const m = /^#(..)(..)(..)$/.exec(c); return m ? 0.299 * parseInt(m[1], 16) + 0.587 * parseInt(m[2], 16) + 0.114 * parseInt(m[3], 16) : 0; };   // a white line needs a dark edge
  const CSS = `
.maplibregl-popup.mc{z-index:10010;max-width:none !important}
.mc .maplibregl-popup-content{padding:0;border-radius:14px;box-shadow:0 4px 22px rgba(20,30,45,.28);overflow:hidden;background:#fff;width:340px;max-width:calc(100vw - 24px)}
.mc.mc .maplibregl-popup-close-button{width:34px;height:34px;font-size:20px;color:inherit;opacity:.65;right:4px;top:6px;border-radius:8px;z-index:2}.mc .maplibregl-popup-close-button:hover{opacity:1;background:rgba(110,125,145,.16)}
.mcx{font:13px/1.38 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:#1f2933;max-height:min(62vh,560px);overflow:auto;overscroll-behavior:contain}.mcx *{box-sizing:border-box}
.mcx .h{display:flex;gap:11px;align-items:center;padding:12px 42px 10px 14px}.mcx .h .t{min-width:0;flex:1}.mcx .h b{display:block;font-size:15px;line-height:1.25;overflow-wrap:anywhere}.mcx .h small{display:block;color:#5c6875;font-size:12px;margin-top:1px}
.mcx .sc{flex:none;min-width:48px;height:48px;border-radius:50%;outline:1.5px solid rgba(110,125,145,.7);outline-offset:2px;margin:2px;display:grid;place-items:center;font-weight:700;font-size:19px;padding:0 7px}
.mcx .s{padding:10px 14px;border-top:1px solid rgba(110,125,145,.2)}.mcx .s>h4{margin:0 0 6px;font-size:12px;font-weight:600;opacity:.75;display:flex}.mcx .s>h4 span{margin-left:auto;font-weight:400}
.mcx .f{display:grid;grid-template-columns:104px 1fr 28px;gap:8px;align-items:center;min-height:23px}.mcx .f i{height:6px;border-radius:3px;background:rgba(110,125,145,.22);position:relative;overflow:hidden}.mcx .f i::after{content:"";position:absolute;inset:0 auto 0 0;width:var(--w);background:#2b6cb0;border-radius:3px}.mcx .f i.hi::before{content:"";position:absolute;top:0;bottom:0;left:var(--one);width:2px;background:#fff;z-index:1}.mcx .f em{font-style:normal;text-align:right;opacity:.75;font-size:12px}
.mcx .r{display:flex;gap:9px;align-items:center;min-height:34px;padding:3px 6px;margin:0 -6px;border-radius:8px;width:calc(100% + 12px);border:0;background:none;font:inherit;color:inherit;text-align:left;cursor:pointer}.mcx .r:hover{background:rgba(110,125,145,.13)}.mcx .r .n{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.mcx .r .v{flex:none;opacity:.8;font-size:12px}.mcx .r .n small{display:block;font-size:11.5px;line-height:1.2;opacity:.7}
.mcx .b{box-shadow:inset 0 0 0 1px rgba(110,125,145,.35);flex:none;min-width:34px;max-width:112px;text-align:center;padding:2px 7px;border-radius:6px;font-weight:700;font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mcx .k{display:grid;grid-template-columns:repeat(auto-fit,minmax(88px,1fr));gap:8px 12px}.mcx .k div b{display:block;font-size:16px;font-weight:650}.mcx .k div span{font-size:11.5px;opacity:.75}.mcx .k div small{display:block;font-size:12px;opacity:.6}.mcx .k div small i{font-style:normal}.mcx .k div small span{font-size:12px;opacity:1}
.mcx .d{display:grid;grid-template-columns:minmax(0,1fr) auto 70px 20px;gap:9px;align-items:center;min-height:25px}.mcx .d .n{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.mcx .d .v{font-weight:600}.mcx .d em{font-style:normal;font-size:11.5px;opacity:.8;text-align:right;font-variant-numeric:tabular-nums}.mcx .kp{grid-template-columns:minmax(40px,90px) 20px;gap:7px;min-height:18px}.mcx .ax{text-align:right;font-size:12px;opacity:.8;margin-bottom:2px}.mcx .d i{height:4px;border-radius:2px;background:rgba(110,125,145,.28);position:relative}.mcx .d i u{position:absolute;top:-3px;width:10px;height:10px;border-radius:50%;background:#2b6cb0;border:2px solid #fff;margin-left:-5px;left:var(--p)}
.mcx .st{padding:8px 14px 10px 10px}.mcx .sh,.mcx .sb{display:grid;grid-template-columns:minmax(0,1fr) 56px 56px 62px;gap:6px;align-items:center}.mcx .sh{position:sticky;top:0;z-index:3;background:#fff;font-size:12px;opacity:1;color:#5c6875;padding:3px 0 3px 24px;text-align:right}
.mcx .sp{position:relative;padding:0 0 7px 24px}.mcx .sp::before{content:"";position:absolute;left:7px;top:0;bottom:0;width:4px;background:var(--c)}.mcx .sp:nth-child(2)::before,.mcx .sp:first-child::before{top:15px}.mcx .sp.en::before,.mcx .sp:last-child::before{bottom:calc(100% - 15px)}.mcx .sp.br{margin-top:9px}.mcx .sp.br::before{top:15px}.mcx .sp::after{content:"";position:absolute;left:3px;top:9px;width:12px;height:12px;border-radius:50%;background:#fff;border:3px solid var(--c)}
.mcx .sb{width:calc(100% + 6px);margin:0 -6px 0 0;padding:0 6px 0 0;min-height:30px;row-gap:3px;border:0;background:none;font:inherit;color:inherit;text-align:right;cursor:pointer;border-radius:8px}.mcx .sb:hover{background:rgba(110,125,145,.13)}.mcx .off{opacity:.45}.mcx .sb .n{grid-column:1/-1;text-align:left;font-weight:600;line-height:1.2;overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow-wrap:anywhere}.mcx .sb .w{display:flex;gap:6px;align-items:center;min-width:0;font-size:12px;overflow:hidden;white-space:nowrap}.mcx .md{display:inline-flex;gap:4px;flex-wrap:wrap}.mcx .md>span{font-size:12px;line-height:16px;padding:0 8px;border-radius:99px;border:1px solid rgba(110,125,145,.45);color:#5c6875}.mcx .md>.on{border:1.5px solid currentColor;color:inherit;font-weight:700}.mcx .sb .v{font-size:12px;opacity:.85;font-variant-numeric:tabular-nums;white-space:nowrap}.mcx .sb .q{justify-self:end;width:28px;height:28px;margin-right:3px;border-radius:50%;outline:1.5px solid rgba(110,125,145,.7);outline-offset:1px;font-weight:700;font-size:12px;line-height:28px;text-align:center}
.mcx .reach .sh,.mcx .reach .sb{grid-template-columns:minmax(0,1fr) 52px 52px 54px 38px}.mcx .reach .sh{position:static;padding:0 0 2px}.mcx .reach .sb{padding:4px 6px 4px 0}.ptlos-mobile .mcx .reach .sh,.ptlos-mobile .mcx .reach .sb{grid-template-columns:minmax(0,1fr) 58px 62px 60px 42px}
.mcx .tg{display:flex;gap:5px;overflow-x:auto;overscroll-behavior-x:contain;scrollbar-width:thin;padding:1px 0 3px}.mcx .tg button{border:0;background:none;padding:0;cursor:pointer;flex:none;font:inherit}.mcx .tg .b{display:block;font-size:12px;min-width:28px;padding:1px 6px}
.mcx .btn{border:1px solid rgba(110,125,145,.45);background:none;border-radius:8px;min-height:32px;padding:4px 12px;font:inherit;color:inherit;cursor:pointer;width:100%}.mcx .btn:hover{background:rgba(110,125,145,.13)}
.mcx .more{padding:0 14px 12px}.mcx .all input{width:100%;height:32px;border:1px solid rgba(110,125,145,.5);border-radius:8px;padding:0 10px;font:inherit;background:none;color:inherit;margin-bottom:4px}.mcx .g{font-size:11.5px;font-weight:600;opacity:.7;margin:9px 0 2px}
.mcx button:focus-visible,.mcx input:focus-visible{outline:2px solid #2b6cb0;outline-offset:1px}
html.mapdark .mc .maplibregl-popup-content{filter:invert(.92) hue-rotate(180deg)}html.mapdark .mc .sc,html.mapdark .mc .b,html.mapdark .mc .q,html.mapdark .mc .sp::before{filter:invert(1) hue-rotate(180deg)}
.ptlos-mobile .maplibregl-popup.mc{position:fixed !important;left:0 !important;right:0 !important;top:auto !important;bottom:0 !important;transform:none !important;width:100vw !important;display:block !important}
.ptlos-mobile .mc .maplibregl-popup-tip{display:none !important}.ptlos-mobile .mc .maplibregl-popup-content{width:100vw;max-width:100vw;border-radius:18px 18px 0 0;padding-bottom:env(safe-area-inset-bottom)}
.ptlos-mobile .mcx{max-height:52vh;font-size:15px}.ptlos-mobile .mcx .f{grid-template-columns:128px 1fr 30px}.ptlos-mobile .mcx .r{min-height:46px}.ptlos-mobile .mcx .sb{min-height:44px;grid-template-columns:minmax(0,1fr) 62px 66px 68px}.ptlos-mobile .mcx .sh{grid-template-columns:minmax(0,1fr) 62px 66px 68px}.ptlos-mobile .mcx .sp::after{top:16px}.ptlos-mobile .mcx .sp:nth-child(2)::before,.ptlos-mobile .mcx .sp:first-child::before,.ptlos-mobile .mcx .sp.br::before{top:22px}.ptlos-mobile .mcx .sp.en::before,.ptlos-mobile .mcx .sp:last-child::before{bottom:calc(100% - 22px)}.ptlos-mobile .mcx .tg .b{font-size:13px;padding:7px 10px;min-width:40px}.ptlos-mobile .mcx .btn{min-height:44px}.ptlos-mobile .mcx .all input{height:42px;font-size:16px}.ptlos-mobile .mc.mc .maplibregl-popup-close-button{width:44px;height:44px}`;
  const BLUES = [[106, 168, 216], [70, 140, 200], [42, 111, 181], [19, 84, 158], [8, 59, 128]];
  const blue = (v) => { const t = 4 * Math.max(0, Math.min(1, v / 100)), i = Math.min(3, Math.floor(t)); return 'rgb(' + BLUES[i].map((x, k) => Math.round(x + (t - i) * (BLUES[i + 1][k] - x))).join(',') + ')'; };   // the colours of the stops on the map
  const score = (v, col) => { const c = !ok(v) ? 'rgb(150,160,170)' : (col || ramp)(v); return '<div class="sc" style="background:' + c + ';color:' + ink(c) + '">' + (ok(v) ? Math.round(v) : '–') + '</div>'; };
  const head = (left, title, sub) => K().cardHead(left, title, sub);
  const badge = (label, mode, color, text) => { const c = color || COL[mode] || '#555'; return '<span class="b" style="background:' + c + ';color:' + (text || ink(c)) + '">' + esc(pretty(label)) + '</span>'; };
  const factor = (label, v) => K().factor(label, v), sect = (title, body, right) => K().section(title, body, right);

  /* ---- the one card open ---- */
  let card = null;
  const shell = () => card || (card = K().cardShell({ map, className: 'mc', body: 'mcx', css: CSS, styleId: 'mapCardStyle', avoid: 'layer-switcher', mobile: 'ptlos-mobile' }));
  const show = (lngLat, html, wire, onClose) => shell().show(lngLat, html, wire, onClose), fit = (p) => shell().fit(p);

  /* ---- the lines of the city, with the timetable of each stop (routes/, read at the first need; the same store the editor uses) ---- */
  let netP = null, squares = null; const square = new Map();
  /* a national map: the lines that pass the square of a place, complete, each with its headway and speed at every stop */
  async function netAt(at) {
    squares = squares || fetch('line_times/index.json').then((r) => (r.ok ? r.json() : null)).catch(() => null); const ix = await squares; if (!ix) return null;
    const k = Math.floor(at[0] / ix.deg) + '_' + Math.floor(at[1] / ix.deg); if (!ix.tiles.includes(k)) return null; if (square.has(k)) return square.get(k);
    const p = (async () => {
      const j = await fetch('line_times/' + k + '.json').then((r) => (r.ok ? r.json() : null)).catch(() => null); if (!j) { square.delete(k); return null; }
      const by = new Map(), on = new Map(); j.lines.forEach((r, i) => { for (const l of new Set([r.name, r.long])) { const q = pretty(l).toLowerCase(); if (q) { if (!by.has(q)) by.set(q, []); by.get(q).push(i); } } r.st.forEach((s) => { if (!on.has(s)) on.set(s, []); on.get(s).push(i); }); });
      const N = { R: j.lines, stations: j.stations, names: j.stations.map((s) => s[2]), by, at: (s) => j.stations[s].slice(0, 2), shapes: async () => [], times: async (i) => j.lines[i].st.map((s, a) => ({ h: j.lines[i].hs[a], v: j.lines[i].vs[a] })), others: (s, i) => (on.get(s) || []).filter((r) => r !== i), headway: (s, r) => j.lines[r].hs[j.lines[r].st.indexOf(s)] };
      const NEAR = 0.0016; N.here = async (pts) => { const h = new Map(); j.stations.forEach((q, s) => { if (!pts.some((p) => Math.hypot((q[0] - p[0]) * 0.75, q[1] - p[1]) < NEAR)) return; for (const r of on.get(s) || []) { const a = j.lines[r].st.indexOf(s), t = j.lines[r].hs[a]; if (ok(t) && !(h.has(r) && h.get(r).h <= t)) h.set(r, { h: t, v: j.lines[r].vs[a] }); } }); return h; };
      return N;
    })(); square.set(k, p); return p;
  }
  /* the stops that serve a hexagon, by their number in the scoring data: where they are and their name; on a national map the name of the station of the square next to them */
  async function stopsOf(cell) {
    if (!national()) return net(); const q = h3.cellToLatLng(cell), [N, ll] = await Promise.all([netAt([q[1], q[0]]), __uSample.stopLonLat()]), at = (s) => [ll[2 * s], ll[2 * s + 1]];
    return { at, names: new Proxy({}, { get: (_, s) => { const p = at(+s); let b = null, bd = 0.0016; if (N) N.stations.forEach((t) => { const d = Math.hypot((t[0] - p[0]) * 0.75, t[1] - p[1]); if (d < bd) { bd = d; b = t[2]; } }); return b; } }) };
  }
  const national = () => !!(window.__transitOnMap && !window.__transit);
  function net(at) {
    if (national()) return at ? netAt(at) : Promise.resolve(null);
    return netP || (netP = (async () => {
      const base = (window.__uSample && __uSample.areaPath) || CFG.base, n = await fetch(base + 'stop_lonlat.bin').then((r) => (r.ok ? r.arrayBuffer() : null)).catch(() => null); if (!n || !window.ScoreEdit) return null;
      const no = new Float32Array(0), E = ScoreEdit.create({ P: 0, S: n.byteLength / 8, md: new Int8Array(0), hh: no, vv: no, np: new Int32Array(0) }, base, window.__scoreApi && __scoreApi.defaults()); await E.load(false);
      const by = new Map(); E.routes.forEach((r, i) => { for (const l of new Set([r.name, r.long, /\w/.test((r.name || '') + (r.long || '')) ? '' : String(r.id).replace(/^g\d+:/, '')])) { const k = pretty(l).toLowerCase(); if (k) { if (!by.has(k)) by.set(k, []); by.get(k).push(i); } } });
      const N = { R: E.routes, names: E.names, by, at: E.lonlatOf, shapes: async (r) => { await E.load(true); await E.shapes; return ((E.lines && E.lines.features) || []).filter((f) => f.properties.r === r).map((f) => (f.properties.straight ? Object.assign({ straight: 1 }, f.geometry) : f.geometry)); } };
      N.times = async (i) => { const st = E.routes[i].st; await E.loadStations(st); return st.map((s) => { const c = E.stats(s, [i], false); return { h: c && c.h, v: c && c.v }; }); };
      N.others = (s, i) => E.routesAt(s).filter((r) => r !== i); N.headway = (s, r) => (E.stats(s, [r], false) || {}).h;
      N.near = (q) => { let b = -1, bd = 0.003; for (let s = 0; s < E.S0; s++) { const d = Math.hypot((E.lonlat[2 * s] - q[0]) * 0.75, E.lonlat[2 * s + 1] - q[1]); if (d < bd) { bd = d; b = s; } } return b; };
      N.here = async (pts) => {   // route -> its headway and speed at these stops, from their departures
        const st = [...new Set(pts.map(N.near))].filter((s) => s >= 0), h = new Map(); await E.loadStations(st);
        for (const s of st) for (const r of E.routesAt(s)) { const c = E.stats(s, [r], false); if (c && isFinite(c.h) && !(h.has(r) && h.get(r).h <= c.h)) h.set(r, { h: c.h, v: c.v }); } return h;
      };
      return N;
    })().catch(() => null));
  }
  function find(N, label, mode, color, near, here) {   // the line of a label: same mode, same colour, and of several the one that passes nearest
    const c = (N.by.get(pretty(label).toLowerCase()) || []).map((i) => { const r = N.R[i]; let d = 9; if (near) for (const s of r.st) { const q = N.at(s); d = Math.min(d, Math.hypot((q[0] - near[0]) * 0.75, q[1] - near[1])); } return [i, (here && here.size && !here.has(i) ? 3 : 0) + (MODES[r.mode] === mode ? 0 : 5) + (color && r.color && r.color.toLowerCase() === color.toLowerCase() ? 0 : 0.5) + Math.min(d, 2) * 20]; });
    return c.length ? c.sort((a, b) => a[1] - b[1])[0][0] : -1;
  }

  /* ---- stop ---- */
  const transit = () => window.__transit || window.__transitOnMap || {}, records = () => (transit().stops && transit().stops.records) || [];   // a national map keeps what is in view in __transitOnMap
  const routesOf = (r) => String(r.route_info || '').split(';').filter(Boolean).map((x) => { const [label, color, text, mode, kept] = x.split('~'); return { label, color, text, mode, off: kept === '0' }; });   // off: not among the lines whose joint service gives the stop its score
  const byService = (mode, h, off = () => false) => (a, b) => !!off(a) - !!off(b) || MODES.indexOf(mode(b)) - MODES.indexOf(mode(a)) || (ok(h(a)) ? +h(a) : 1e9) - (ok(h(b)) ? +h(b) : 1e9);   // the order of every list of lines: the ones that give the stop its score, then rail, tram, bus, and the most frequent first
  const group = (p) => { const s = p.parent_station ? records().filter((r) => r.parent_station === p.parent_station) : []; return s.length ? s : [p]; };
  const modesOf = (p) => { const L = group(p).flatMap(routesOf), all = MODES.filter((k) => L.some((l) => l.mode === k) || (!L.length && k === (p.station_mode || p.mode))).reverse(); return '<span class="md">' + all.map((k) => '<span' + (!L.length || L.some((l) => l.mode === k && !l.off) ? ' class="on"' : '') + '>' + NAME[k] + '</span>').join('') + '</span>'; };
  const scored = (r) => (window.__stopScored ? window.__stopScored(r) : r);   // under the scoring on show
  const short = (h) => (h >= 90 ? (h / 60).toFixed(h >= 600 ? 0 : 1).replace(/\.0$/, '') + ' h' : (h < 9.95 ? (+h).toFixed(1).replace(/\.0$/, '') : Math.round(h)) + ' min');
  const BACK = '<button class="r" type="button" data-back aria-label="Back" style="width:auto;margin:0"><span class="n">←</span></button>';
  function stopCard(p0, lngLat, from) {
    const p = scored(p0);
    const all = group(p), lines = [], m = map();
    all.forEach((r) => routesOf(r).forEach((x) => { const k = x.mode + '|' + pretty(x.label).toLowerCase(); const old = lines.find((l) => l.k === k); if (!old) lines.push(Object.assign({ k }, x)); else if (!x.off) old.off = false; }));
    const bare = (l) => l.k.replace(/^(\w+\|)[a-z]+ - (?=\w*\d)/, '$1'); for (let i = lines.length - 1; i >= 0; i--) { const b = bare(lines[i]), o = b !== lines[i].k && lines.find((l) => l.k === b); if (o) { if (!lines[i].off) o.off = false; lines.splice(i, 1); } }   // the same line in an operator's own feed ('ALSA - 712' and '712')
    lines.sort(byService((l) => l.mode, () => null, (l) => l.off));
    if (window.__routeLines && window.__transitOnMap && !window.__transit) window.__routeLines();   // the shapes of the lines here, ready when one is opened
    const tier = p.station_mode || p.mode;
    if (m.getLayer('__stops_hl')) m.setFilter('__stops_hl', p.parent_station ? ['==', ['get', 'parent_station'], p.parent_station] : ['==', ['get', 'stop_id'], p.stop_id == null ? '__none__' : p.stop_id]);
    let html = head((from ? BACK : '') + score(p.stop_score, blue), esc(pretty(p.stop_name) || 'Stop'), modesOf(p));
    if (ok(p.stop_score)) html += sect('', '<div class="ax">Score</div>' + factor(every(p.headway_minutes), ok(p.headway_minutes) ? p.frequency_score : null) + factor(ok(p.avg_speed_kmh) ? Math.round(p.avg_speed_kmh) + ' km/h' : '–', ok(p.avg_speed_kmh) ? p.speed_score : null) + factor(NAME[tier] || tier, p.mrc_score));
    if (lines.length) html += sect('Lines', '<div class="ln"></div>', String(lines.length));
    show(lngLat, html, async (el, alive) => {
      const bk = el.querySelector('[data-back]'); if (bk) bk.addEventListener('click', from);
      const box = el.querySelector('.ln'); if (!box) return; let open = false, info = lines.map((l) => ({ l, r: null }));
      const draw = () => {
        const list = open ? info : info.slice(0, 6);
        box.innerHTML = list.map((x) => '<button class="r' + (x.l.off ? ' off' : '') + '" type="button">' + badge(x.l.label, x.l.mode, x.l.color, x.l.text) + '<span class="n">' + (x.r && pretty(x.r.long) && pretty(x.r.long) !== pretty(x.l.label) ? esc(pretty(x.r.long)) : '') + '<small><span>' + (NAME[x.l.mode] || '') + '</span></small></span><span class="v">' + (ok(x.h) ? short(x.h) + (ok(x.v) ? ' · ' + Math.round(x.v) + ' km/h' : '') : '') + '</span></button>').join('') + (info.length > list.length ? '<button class="r more1" type="button"><span class="n">+' + (info.length - list.length) + '</span></button>' : '');
        box.querySelectorAll('.r:not(.more1)').forEach((b, i) => b.addEventListener('click', () => routeCard({ label: list[i].l.label, mode: list[i].l.mode, color: list[i].l.color, lngLat, back: () => stopCard(p0, lngLat, from) })));
        const q = box.querySelector('.more1'); if (q) q.addEventListener('click', () => { open = true; draw(); });
      };
      draw(); const at = Array.isArray(lngLat) ? lngLat : [lngLat.lng, lngLat.lat], N = await net(at); if (!N || !alive()) return;
      info = lines.map((l) => { const i = find(N, l.label, l.mode, l.color, at); return { l, r: i < 0 ? null : N.R[i] }; }); draw();
      const here = await N.here(all.map((r) => (ok(r.lon) ? [r.lon, r.lat] : at))).catch(() => new Map()); if (!alive()) return;
      info = lines.map((l) => { const i = find(N, l.label, l.mode, l.color, at, here); return { l, r: i < 0 ? null : N.R[i], h: (here.get(i) || {}).h, v: (here.get(i) || {}).v }; }).sort(byService((x) => x.l.mode, (x) => x.h, (x) => x.l.off)); draw();
    }, () => { if (m.getLayer('__stops_hl')) m.setFilter('__stops_hl', ['==', ['get', 'parent_station'], '__none__']); });
  }
  window.__stopCard = (e) => { if (e.originalEvent && e.originalEvent.stopPropagation) e.originalEvent.stopPropagation(); stopCard(e.features[0].properties, e.features[0].geometry && e.features[0].geometry.type === 'Point' ? e.features[0].geometry.coordinates.slice() : e.lngLat); };

  /* ---- line ---- */
  const NONE = { type: 'FeatureCollection', features: [] };
  let lit = false;   // a line is on show: a veil dims the rest of the map
  const TOP = ['mc-veil', 'mc-line-h', 'mc-line-c', 'mc-line-l', 'mc-stops-i'];
  function raise() {   // over every layer, also the ones built again after a zoom
    const m = map(), all = m.getLayersOrder(); if (lit && all.slice(-TOP.length).join() !== TOP.join()) TOP.forEach((i) => m.moveLayer(i));
  }
  function shine(geoms, stops, c) {   // the line of the open card and the symbols of its stops ({q, mode, score}), over the map, whatever the map controls show or hide; without arguments the map is as it was
    const m = map(), pts = (stops || []).map((x) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: x.q }, properties: { mode: x.mode, c: ok(x.score) ? blue(x.score) : '#ffffff', o: { bus: 1, tram: 2, rail: 3 }[x.mode] || 1 } })), fc = geoms && geoms.length ? { type: 'FeatureCollection', features: geoms.map((g) => ({ type: 'Feature', geometry: g, properties: { c } })) } : NONE;
    if (!m.getSource('mc-line')) {
      if (!geoms && !stops) return; m.addSource('mc-line', { type: 'geojson', data: NONE }); m.addSource('mc-stops', { type: 'geojson', data: NONE }); const round = { 'line-cap': 'round', 'line-join': 'round' }, z = (a, b) => ['interpolate', ['linear'], ['zoom'], 11, a, 16, b];
      m.addLayer({ id: 'mc-veil', type: 'background', paint: { 'background-opacity': 0.55 } });
      [['mc-line-h', '#ffffff', 12, 19], ['mc-line-c', '#111827', 8.5, 14], ['mc-line-l', ['get', 'c'], 5, 9.5]].forEach(([id, col, a, b]) => m.addLayer({ id, type: 'line', source: 'mc-line', layout: round, paint: { 'line-color': col, 'line-width': z(a, b) } }));
      m.addLayer({ id: 'mc-stops-i', type: 'symbol', source: 'mc-stops', layout: { 'icon-image': ['concat', '__mode_icon_', ['get', 'mode']], 'icon-size': z(0.36, 0.6), 'icon-allow-overlap': true, 'icon-ignore-placement': true, 'icon-pitch-alignment': 'viewport', 'icon-rotation-alignment': 'viewport', 'symbol-sort-key': ['get', 'o'] }, paint: { 'icon-color': ['get', 'c'], 'icon-halo-color': '#000', 'icon-halo-width': 1.8 } });
      m.on('idle', raise);
    }
    m.getSource('mc-line').setData(fc); m.getSource('mc-stops').setData({ type: 'FeatureCollection', features: pts }); lit = fc !== NONE || pts.length > 0;
    m.setPaintProperty('mc-veil', 'background-color', document.documentElement.classList.contains('mapdark') ? '#000000' : '#ffffff'); m.setLayoutProperty('mc-veil', 'visibility', lit ? 'visible' : 'none'); raise();
  }
  const partsOf = (g) => (!g ? [] : g.type === 'LineString' ? [g.coordinates] : g.type === 'MultiLineString' ? g.coordinates : []);
  function along(path, p) { let best = 0, bd = 1e9, run = 0, at = 0; for (let i = 0; i + 1 < path.length; i++) { const a = path[i], b = path[i + 1], x = b[0] - a[0], y = b[1] - a[1], L = Math.hypot(x, y); const t = L ? Math.max(0, Math.min(1, ((p[0] - a[0]) * x + (p[1] - a[1]) * y) / (L * L))) : 0, d = Math.hypot((a[0] + t * x - p[0]) * 0.75, a[1] + t * y - p[1]); if (d < bd) { bd = d; at = run + t * L; } run += L; } return [at, bd]; }
  const kmOf = (path) => { let d = 0; for (let i = 0; i + 1 < path.length; i++) d += Math.hypot((path[i + 1][0] - path[i][0]) * Math.cos(path[i][1] * Math.PI / 180), path[i + 1][1] - path[i][1]); return d * 111.2; };
  function onMap(o, at) {   // the drawn shapes of a line: same name, mode and colour, passing here (another town can have the same line name), and the pieces that go on from them
    const T = transit().routes, name = pretty(o.label).toLowerCase(), all = ((T && T.features) || []).filter((f) => f.properties.mode === o.mode && pretty(f.properties.route_label).toLowerCase() === name && (!o.color || !f.properties.color || f.properties.color.toLowerCase() === o.color.toLowerCase())).map((f) => ({ g: f.properties.straight ? Object.assign({ straight: 1 }, f.geometry) : f.geometry, p: partsOf(f.geometry).filter((x) => x.length > 1) })).filter((x) => x.p.length);
    all.forEach((x) => { x.d = Math.min(...x.p.map((q) => along(q, at)[1])); }); const near = Math.min(...all.map((x) => x.d)); let inn = all.filter((x) => x.d <= Math.max(0.004, near + 0.0005)), rest = all.filter((x) => !inn.includes(x));
    if (near > 0.02) return []; const ends = (x) => x.p.flatMap((q) => [q[0], q[q.length - 1]]);
    for (let more = inn; more.length && rest.length;) { const e = more.flatMap(ends); more = rest.filter((x) => ends(x).some((a) => e.some((b) => Math.hypot(a[0] - b[0], a[1] - b[1]) < 0.0015))); inn = inn.concat(more); rest = rest.filter((x) => !more.includes(x)); }
    return inn.map((x) => x.g);
  }
  const vsAny = (list, sc) => list.some((x) => ok(sc(x)));
  function order(list, paths) {   // b: the branch of each stop (0 the longest shape, then the shapes that serve the stops still left), a: how far along it
    let left = list.slice(); const OFF = 0.003;   // about 300 m: the other side of a one-way pair is still the same branch
    paths.slice(0, 12).forEach((p, b) => { if (!left.length || p.length < 2) return; const on = left.map((x) => [x, along(p, x.q)]).filter(([, q]) => q[1] < OFF); if (b && on.length < 2) return; on.forEach(([x, q]) => { x.b = b; x.a = q[0]; }); left = left.filter((x) => x.b === undefined); });
    left.forEach((x) => { x.b = 0; x.a = along(paths[0], x.q)[0]; });
  }
  async function routeCard(o) {
    const own = o.color || COL[o.mode], at = Array.isArray(o.lngLat) ? o.lngLat : [o.lngLat.lng, o.lngLat.lat]; let c = own, geoms = onMap(o, at);
    const back = o.back ? BACK : '';
    const title = (long) => head(back + badge(o.label, o.mode, own), esc(long || pretty(o.label)), NAME[o.mode]);
    show(o.lngLat, title('') + '<div class="body"></div>', async (el, alive) => {
      const wire = () => { const b = el.querySelector('[data-back]'); if (b) b.addEventListener('click', o.back); }; wire(); if (geoms.length) shine(geoms, [], c);
      const N = await net(at); if (!alive()) return; const i = N ? find(N, o.label, o.mode, o.color, at) : -1, kpi = (v, t) => '<div><b>' + v + '</b><span>' + t + '</span></div>', recs = records(), near = new Map(); let r = i < 0 ? null : N.R[i];
      if (window.__routeLines) { await Promise.resolve(window.__routeLines()).catch(() => null); if (!alive()) return; geoms = onMap(o, at); }
      const real = geoms.some((g) => !g.straight);
      if (r) { const g = await N.shapes(i).catch(() => []); if (!alive()) return; if (g.length && !(real && g.every((q) => q.straight))) geoms = g; }
      c = o.color || (r && r.color) || COL[o.mode];   // the line's own colour, with or without a shape; the mode's when it has none
      if (r) { if (pretty(r.long) && pretty(r.long).toLowerCase() !== pretty(o.label).toLowerCase()) { el.querySelector('.h').outerHTML = title(pretty(r.long)); wire(); } r.st.forEach((s) => near.set(s, { s, d: 1e9, r: null, q: N.at(s) })); }
      else {   // no timetable on this map: the stops that name the line and lie on its shape
        const ps = geoms.flatMap(partsOf), name = pretty(o.label).toLowerCase();
        recs.forEach((k) => { const id = k.parent_station || k.stop_id; if (near.has(id) || !routesOf(k).some((x) => x.mode === o.mode && pretty(x.label).toLowerCase() === name) || !(ps.length ? ps.some((q) => along(q, [k.lon, k.lat])[1] < 0.0025) : Math.hypot((k.lon - at[0]) * 0.75, k.lat - at[1]) < 0.4)) return; near.set(id, { s: id, d: 0, r: k, q: [k.lon, k.lat] }); });
        if (!near.size) { shine(geoms, [], c); return; }
      }
      const list = [...near.values()], box = [180, 90, -180, -90]; list.forEach((x) => { box[0] = Math.min(box[0], x.q[0]); box[1] = Math.min(box[1], x.q[1]); box[2] = Math.max(box[2], x.q[0]); box[3] = Math.max(box[3], x.q[1]); });
      if (r) for (const k of recs) { if (k.lon < box[0] - 0.003 || k.lon > box[2] + 0.003 || k.lat < box[1] - 0.003 || k.lat > box[3] + 0.003) continue; for (const x of list) { const d = Math.hypot((k.lon - x.q[0]) * 0.75, k.lat - x.q[1]) + (ok(k.stop_score) ? 0 : 0.0015); if (d < x.d) { x.d = d; x.r = k; } } }
      if (!geoms.flatMap(partsOf).length && list.length > 1 && window.ScoreEdit) geoms = [{ type: 'LineString', coordinates: ScoreEdit.chain(list.map((x) => x.q)), straight: 1 }];   // no shape known: straight lines from stop to stop
      const paths = geoms.flatMap(partsOf).sort((a, b) => kmOf(b) - kmOf(a)); if (paths.length) order(list, paths); else { const w = box[2] - box[0] > box[3] - box[1] ? 0 : 1; list.forEach((x) => { x.a = x.q[w]; }); }
      list.sort((a, b) => (a.b || 0) - (b.b || 0) || a.a - b.a); const svcs = new Map(), svc = (x) => { if (!svcs.has(x)) svcs.set(x, x.r && x.d < 0.003 ? scored(x.r) : {}); return svcs.get(x); }, nm = (x) => pretty((r && N.names[x.s]) || (x.r && x.r.stop_name) || ''), sc = (x) => (x.r && x.d < 0.003 && ok(svc(x).stop_score) ? +svc(x).stop_score : null);
      const light = () => shine(geoms, list.map((x) => { const on = x.r && x.d < 0.003; return { q: on ? [x.r.lon, x.r.lat] : x.q, mode: (on && (x.r.station_mode || x.r.mode)) || o.mode, score: sc(x) }; }), c); light();
      let h = sect('', '<div class="k">' + (!r ? (paths.length ? kpi(num(Math.max(...geoms.map((g) => partsOf(g).reduce((t, q) => t + kmOf(q), 0)))) + ' km', 'Length') : '') + kpi(list.length, 'Stops') : kpi(ok(r.h) ? (r.h >= 90 ? num(r.h / 60) + ' h' : num(r.h) + ' min') : '–', 'Headway') + kpi(Math.round(r.v) + ' km/h', 'Speed') + kpi(num(r.trips), 'Trips a day') + (+r.km > 0 ? kpi(num(r.km) + ' km', 'Length') : '') + kpi(r.st.length, 'Stops')) + '</div>');
      const mode = (k) => (typeof k === 'number' ? MODES[k] : k), key = (l, m) => m + '|' + pretty(l).toLowerCase().replace(/^[a-z]+ - (?=\w*\d)/, ''), self = key(o.label, o.mode), T = r ? await N.times(i).catch(() => []) : []; if (!alive()) return; const at0 = new Map(r ? r.st.map((s, a) => [s, T[a]]) : []);
      const others = (x) => {   // the other lines of a stop, the ones of its symbol on the map first (their colours are those of the map)
        const seen = new Map(), out = [], put = (l) => { const k = key(l.label, l.mode); if (!pretty(l.label) || k === self) return; const old = seen.get(k); if (!old) { seen.set(k, l); out.push(l); } else if (!l.off) old.off = false; };
        if (x.r && x.d < 0.003) (x.r.parent_station ? recs.filter((q) => q.parent_station === x.r.parent_station) : [x.r]).forEach((q) => routesOf(q).forEach(put));
        else if (r) N.others(x.s, i).forEach((q) => { const l = N.R[q]; put({ label: l.name || l.long, mode: mode(l.mode), color: l.color, text: l.text }); });
        if (r) N.others(x.s, i).forEach((q) => { const l = N.R[q], t = N.headway(x.s, q); for (const n of [l.name, l.long]) { const o1 = pretty(n) && seen.get(key(n, mode(l.mode))); if (o1 && ok(t) && !(o1.h <= t)) o1.h = t; } });
        return out.sort(byService((l) => l.mode, (l) => l.h, (l) => l.off));
      };
      const tags = list.map(others);
      if (list.length) h += '<div class="s st" style="--c:' + (lum(c) > 215 ? '#1f2933' : c) + '">' + (r || vsAny(list, sc) ? '<div class="sh"><span></span><span>' + 'Headway' + '</span><span>' + 'Speed' + '</span><span>Score</span></div>' : '') + list.map((x, j) => {
        const v = sc(x), t = at0.get(x.s) || {}, p = svc(x), cell = (q, f) => '<span class="v">' + (ok(q) && +q > 0 ? f(+q) : '') + '</span>', row = (left, h, q, last) => '<span class="w">' + left + '</span>' + cell(h, short) + cell(q, (a) => Math.round(a) + ' km/h') + (last || '<span></span>');
        return '<div class="sp' + (j && x.b !== list[j - 1].b ? ' br' : '') + (j + 1 < list.length && x.b !== list[j + 1].b ? ' en' : '') + '"><button type="button" class="sb" data-j="' + j + '"><span class="n">' + (esc(nm(x)) || 'Stop') + '</span>'
          + (ok(t.h) ? row('<span>Route</span>' + badge(o.label, o.mode, own), t.h, t.v) : '') + (ok(v) ? row(modesOf(p), p.headway_minutes, p.avg_speed_kmh, '<span class="q" style="background:' + blue(v) + ';color:' + ink(blue(v)) + '">' + Math.round(v) + '</span>') : '') + '</button>'
          + (tags[j].length ? '<div class="tg">' + tags[j].map((l, a) => '<button type="button"' + (l.off ? ' class="off"' : '') + ' data-l="' + j + ',' + a + '">' + badge(l.label, l.mode, l.color, l.text) + '</button>').join('') + '</div>' : '') + '</div>';
      }).join('') + '</div>';
      if (!r && list.length > 1) { el.querySelector('.h').outerHTML = title(nm(list[0]) + ' – ' + nm(list[list.length - 1])); wire(); }   // no name of the line itself: its two ends
      el.querySelector('.body').innerHTML = h; fit();
      const root = el.querySelector('.mcx'), again = (y) => () => routeCard(Object.assign({}, o, { top: y })), here = (x) => (x.r && x.d < 0.003 ? [x.r.lon, x.r.lat] : x.q);
      if (o.top) root.scrollTop = o.top;   // back from a stop: the list where it was
      const go = (q) => map().easeTo({ center: q, zoom: Math.max(map().getZoom(), 14.5), duration: 500 });
      el.querySelectorAll('[data-j]').forEach((b) => b.addEventListener('click', () => { const x = list[+b.dataset.j], q = here(x); go(q); stopCard(x.r && x.d < 0.003 ? x.r : { stop_name: nm(x), lon: q[0], lat: q[1], mode: o.mode, route_info: [{ label: o.label, color: own, text: '', mode: o.mode }].concat(tags[+b.dataset.j]).map((l) => [l.label, l.color || '', l.text || '', l.mode].join('~')).join(';') }, q, again(root.scrollTop)); }));
      el.querySelectorAll('[data-l]').forEach((b) => b.addEventListener('click', () => { const [j, a] = b.dataset.l.split(',').map(Number), l = tags[j][a]; routeCard({ label: l.label, mode: l.mode, color: l.color, lngLat: here(list[j]), back: again(root.scrollTop) }); }));
    }, () => shine());
  }
  window.__routeCard = routeCard;
  function lines() {   // a click on a line, where no stop is
    const m = map(); if (!m || !m.getLayer || !m.getLayer('__routes_line_bus')) return setTimeout(lines, 700);
    const L = MODES.map((k) => '__routes_line_' + k).filter((i) => m.getLayer(i)), hit = (p, w) => m.queryRenderedFeatures([[p.x - w, p.y - w], [p.x + w, p.y + w]], { layers: L.filter((i) => m.getLayer(i)) });
    const stopAt = (p) => ['__stops_mode_icon', '__stops_cluster', 'mc-stops-i'].some((i) => m.getLayer(i) && m.queryRenderedFeatures(p, { layers: [i] }).length);
    window.__lineAt = (p) => { if (window.__scoreEditOn && document.getElementById('scoreEditPanel') || stopAt(p)) return null; const f = hit(p, document.documentElement.classList.contains('ptlos-mobile') ? 9 : 5); return f.length ? f : null; };
    m.on('click', (e) => { const f = window.__lineAt(e.point); if (!f) return; const seen = new Set(), all = f.filter((x) => { const k = x.properties.mode + x.properties.route_label; if (seen.has(k)) return false; seen.add(k); return true; }).map((x) => x.properties);
      window.__cellPopupSeq = (window.__cellPopupSeq || 0) + 1; const go = (p, back) => routeCard({ label: p.route_label, mode: p.mode, color: p.color, lngLat: e.lngLat, back });
      if (all.length === 1) return go(all[0]);
      const at = [e.lngLat.lng, e.lngLat.lat], h = new Map(), pick = () => show(e.lngLat, head('', 'Lines', '') + '<div class="s ln"></div>', async (el, alive) => {
        const draw = () => { all.sort(byService((p) => p.mode, (p) => h.get(p))); el.querySelector('.ln').innerHTML = all.map((p) => '<button class="r" type="button">' + badge(p.route_label, p.mode, p.color) + '<span class="n">' + NAME[p.mode] + '</span><span class="v">' + (ok(h.get(p)) ? short(h.get(p)) : '') + '</span></button>').join(''); const ps = all.slice(); el.querySelectorAll('.ln .r').forEach((b, i) => b.addEventListener('click', () => go(ps[i], pick))); };
        draw(); const N = await net(at); if (!N || !alive()) return; all.forEach((p) => { const i = find(N, p.route_label, p.mode, p.color, at); if (i >= 0) h.set(p, N.R[i].h); }); draw();
      }); pick();
    });
    let last = 0; m.on('mousemove', (e) => { const t = Date.now(); if (t - last < 60) return; last = t; if (window.__lineAt(e.point)) m.getCanvas().style.cursor = 'pointer'; });
  }
  lines();

  /* ---- place: hexagon or census polygon ---- */
  // one column for each question about a place, the first a city has; shares as a share of 1
  const FACTS = [['Mean age', [/^ageMean$/, /_ageMean$/], num], ['Under 18', [/^under18_share$/], pct], ['Over 65', [/^over65_share$/], pct],
    ['University degree', [/^university_share$/, /^education_university_share$/], pct], ['Renters', [/^renter_households_share$/, /^renter_(rate|share)$/], pct], ['No car', [/^zero_vehicle_households_share$/, /no_vehicle_(rate|share)/], pct], ['Born abroad', [/^foreign_born_share$/], pct], ['Unemployment', [/^unemployment_rate$/], pct], ['Poverty', [/^poverty_(share|rate)$/, /poverty_rate/], pct]];
  /* the income of a place: the first column the row has, named by what it is */
  const INCOME = [[/^incomePerCapitaMean$/, 'Income per person (mean)', /incomeGrossPersonMean$/, 'Gross income per person (mean)'], [/(^|_)medianHouseholdIncome$/, 'Household income (median)'],
    [/(^|_)meanHouseholdIncome$/, 'Household income (mean)', /incomeGrossHouseholdMean$/, 'Net household income (mean)'], [/incomeMeanCapita$/, 'Income per person (mean)'], [/incomeNetPersonMean$/, 'Net income per person (mean)'], [/incomeGrossPersonMean$/, 'Gross income per person (mean)'],
    [/incomePerConsumptionUnitMedian$/, 'Income per consumption unit (median)'], [/incomePerConsumptionUnitMean$/, 'Income per consumption unit (mean)'], [/incomeTotalMedianRecipients$/, 'Income per recipient (median)'], [/MedianAnnualWage$/, 'Annual wage (median)']];
  const incomeOf = (row) => { for (const [re, t, also, t2] of INCOME) { const k = Object.keys(row).find((c) => re.test(c) && ok(row[c])); if (k) return [also && Object.keys(row).some((c) => also.test(c)) ? t2 : t, [new RegExp('^' + k + '$')], num]; } return null; };
  const WORKPLACES = [/^workplaces$/, /_workplaces$/], REAL = ['transit_share'], WALKED = [['walk_share', 'Walking'], ['active_share', 'Walking and cycling']];
  const first = (row, res) => { for (const q of res) for (const k of Object.keys(row)) if (q.test(k) && ok(row[k])) return k; return null; }, frac = (v) => (v > 1.5 ? v / 100 : v);
  const ofPeople = (v) => Math.round(100 * v) + '% of people';
  const place = (ctx) => (ctx.scopes || []).find((s) => s.name !== 'All places') || (ctx.scopes || [])[0];
  function dot(p) { return ok(p) ? '<i style="--p:' + Math.max(3, Math.min(97, p)) + '%"><u></u></i><em>' + Math.round(p) + '</em>' : '<span></span><em></em>'; }
  const axis = (S) => '<div class="ax"><span>Percentile</span>' + (S ? ' · <span>' + esc(S.name) + '</span>' : '') + '</div>';   // the header of the numbers at the right
  window.__areaCard = function (ctx, opts, help) {
    K().addStyle('mapCardStyle', CSS); const row = ctx.row, S = place(ctx), rank = (k, v) => { try { return S ? S.pct(k, v) : null; } catch (e) { return null; } }, los = +row.level_of_service, lp = ok(los) ? rank('level_of_service', los) : null;
    const live = ctx.cell && window.__scoreCellValue ? window.__scoreCellValue(ctx.cell, h3.getResolution(ctx.cell)) : null, diff = live && ok(live.base) && ok(live.score) ? live.score - live.base : 0;
    const title = opts.title || (ctx.title && ctx.title.replace(/^Hexagon.*/, '')) || 'Hexagon', named = String(title).replace(/^(\p{L})([^:]{0,30}): (?=\S)/u, (_, a, b) => a.toUpperCase() + b + ' ');
    let h = head(score(ok(row.level_of_service) ? los : null), esc(named), 'Level of service' + (Math.abs(diff) >= 0.5 ? ' <b style="display:inline;font-size:12px;color:' + (diff > 0 ? '#0072b2' : '#d55e00') + '">' + (diff > 0 ? '+' : '−') + Math.abs(diff).toFixed(0) + '</b>' : ''));
    if (ok(lp)) h += '<div style="padding:0 14px 10px"><div class="d" style="grid-template-columns:1fr auto;min-height:0">' + dot(lp).replace(/<em>.*<\/em>/, '') + '<span class="v" style="font-weight:400;font-size:12px">' + 'Better than ' + Math.round(lp) + '% in ' + esc(S.name) + '</span></div></div>';
    h += '<div class="reach"></div><div class="share"></div>';
    const jk = first(row, WORKPLACES), used = {}, km2 = ok(row.area_m2) && row.area_m2 > 0 ? row.area_m2 / 1e6 : ctx.cell ? h3.cellArea(ctx.cell, 'km2') : null;
    const kpi = (v, t, d, k, c) => { let p = ok(d) ? rank(k, d) : null; if (!ok(p) && ctx.cell) p = rank(c, v);   // the percentile is that of the density; hexagons are of one size: the same as that of the count
      return '<div><b>' + num(v) + '</b><span>' + t + '</span>' + (ok(d) ? '<small><i>' + num(d) + '</i> <span>per km²</span></small>' : '') + (ok(p) ? '<div class="d kp">' + dot(p) + '</div>' : '') + '</div>'; };
    const pd = ok(row.population_density) ? +row.population_density : km2 ? row.population / km2 : null, jd = jk && (ok(row.workplaces_density) ? +row.workplaces_density : km2 ? row[jk] / km2 : null);
    const kpis = (ok(row.population) ? kpi(row.population, 'People', pd, 'population_density', 'population') : '') + (jk ? kpi(row[jk], 'Workplaces', jd, 'workplaces_density', jk) : '');
    h += sect('', (/ kp"/.test(kpis) ? axis(S) : '') + '<div class="k">' + kpis + '</div>');
    const inc = incomeOf(row), facts = (inc ? [inc] : []).concat(FACTS).map(([t, re, f]) => { const k = first(row, re); if (!k || used[k]) return ''; used[k] = 1; const v = f === pct ? frac(row[k]) : row[k]; return '<div class="d"><span class="n">' + t + '</span><span class="v">' + ((window.__columnText && window.__columnText(k, v)) || f(v)) + '</span>' + dot(rank(k, row[k])) + '</div>'; }).filter(Boolean);
    if (facts.length) h += sect('People here', axis(S) + facts.join(''));
    h += '<div class="more"><button class="btn" type="button" data-all>All statistics</button><div class="all"></div></div>';
    return '<div class="mcx">' + h + '</div>';
  };
  /* the scenario on show, {id, name}: one of the list of a city (score_scenarios.js) or the edits of the network; null for the base */
  const scenario = window.__scenarioShown = () => {
    const S = window.__scoreScenarios, id = S && S.shown ? S.shown() : 'base', A = window.__scoreApi; if (id && id !== 'base') return { id, name: ((S.list() || []).find((s) => s.id === id) || {}).name || '' };
    return A && A.edited && A.edited() ? { id: 'edits', name: '' } : null;
  };
  /* the survey areas of the observed shares (survey_areas/, transitlos.web.survey_areas): per res-5 cell {areas: {i: [level, name, observed, walk, walk kind, res-10 cells, {scoring: level of service}, survey year]}, cells: {i: [hexagons]}} */
  const dir = () => (window.NATION_CFG ? NATION_CFG.area : String(CFG.scoring || '').replace(/[^/]*$/, '')), blocks = new Map(); let listed = null;
  const getJson = (f) => fetch(dir() + 'survey_areas/' + f + '.json').then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const blockList = () => listed || (listed = getJson('index').then((d) => new Set(d || [])));
  const block = (id) => { if (!blocks.has(id)) blocks.set(id, getJson(id).then((d) => { if (!d) return null; const at = new Map(); Object.entries(d.cells).forEach(([i, c]) => c.forEach((x) => at.set(x, i))); return { areas: d.areas, at }; })); return blocks.get(id); };
  const ringsOf = (g) => (!g ? [] : g.type === 'Polygon' ? [g.coordinates] : g.type === 'MultiPolygon' ? g.coordinates : []);
  /* the cells of the clicked shape, at most about 2000: [their resolution, cells] */
  function shapeCells(ctx) {
    if (ctx.cell) { const r = h3.getResolution(ctx.cell); if (r >= 10) return [10, [h3.cellToParent(ctx.cell, 10)]]; const t = Math.min(10, r + 3); return [t, h3.cellToChildren(ctx.cell, t)]; }
    const P = ringsOf(ctx.geometry); if (!P.length) return [10, []]; let km2 = 0;
    P.forEach((p) => { const o = p[0]; let a = 0; for (let i = 0, j = o.length - 1; i < o.length; j = i++) a += o[j][0] * o[i][1] - o[i][0] * o[j][1]; km2 += Math.abs(a) / 2 * 12321 * Math.cos(o[0][1] * Math.PI / 180); });
    let t = 10; while (t > 5 && km2 / (0.01505 * 7 ** (10 - t)) > 2000) t--;
    const out = new Set(); P.forEach((p) => h3.polygonToCells(p, t, true).forEach((c) => out.add(c)));
    if (!out.size) { const o = P[0][0], n = o.length; out.add(h3.latLngToCell(o.reduce((s, q) => s + q[1], 0) / n, o.reduce((s, q) => s + q[0], 0) / n, t)); }
    return [t, [...out]];
  }
  const areaOf = (B, c) => { for (let r = 10; r >= 5; r--) { const v = B.at.get(h3.cellToParent(c, r)); if (v !== undefined) return v; } return null; };
  /* {main: the area with most of the shape, one: it holds most of the surveyed part, same: it is the shape}; null without a survey there */
  async function surveyOf(ctx) {
    const has = await blockList(); if (!has.size) return null; const [t, cells] = shapeCells(ctx), at = cells.map((c) => h3.cellToCenterChild(c, 10)), ids = [...new Set(at.map((c) => h3.cellToParent(c, 5)))].filter((b) => has.has(b));
    if (!ids.length) return null; if (ids.length > 12) return { one: false };
    const B = new Map(await Promise.all(ids.map(async (b) => [b, await block(b)]))), found = new Map(); let total = 0, main = null;
    at.forEach((c) => { const b = B.get(h3.cellToParent(c, 5)), i = b && areaOf(b, c); if (i == null) return; let f = found.get(i); if (!f) found.set(i, (f = { i, n: 0, a: b.areas[i] })); f.n++; total++; if (!main || f.n > main.n) main = f; });
    if (!main) return null; const [level, name, observed, walk, kind, size, los, year] = main.a, common = main.n * 7 ** (10 - t);
    return { main: { i: main.i, level, name, observed, walk, kind, los, year }, one: main.n / total >= 0.7, same: main.n / cells.length >= 0.8 && common / size >= 0.8 };
  }
  /* mean level of service of a survey area under the scoring on show: the baked one, or for a Custom score that of the live cells of a city; null if there is none */
  async function areaLevel(area) {
    const A = window.__scoreApi, name = window.NATION_CFG && A && A.presetName ? A.presetName() : window.__scorePresetName ? window.__scorePresetName() : 'Fit';
    if (name !== 'Custom') return area.los[name] === undefined ? null : area.los[name];
    const S = window.__scoreScenarios; if (window.NATION_CFG || !S || !A) return null; const D = await A.load().catch(() => null); if (!D || !D.vR) return null;
    const mine = new Set();
    for (const b of await blockList()) { const B = await block(b); if (!B) continue;
      B.at.forEach((i, c) => { if (i !== area.i) return; const r = h3.getResolution(c); (r > D.R ? [h3.cellToParent(c, D.R)] : h3.cellToChildren(c, D.R)).forEach((k) => { const n = D.vR.get(k); if (n !== undefined) mine.add(n); }); }); }
    if (!mine.size) return null; const los = await S.scoresOf('base'); let s = 0, w = 0; mine.forEach((c) => { const p = D.pop[c] > 0 ? D.pop[c] : 1e-6; s += p * los[c]; w += p; }); return s / w;
  }
  const inRing = (x, y, ring) => { let ins = false; for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) { const a = ring[i], b = ring[j]; if ((a[1] > y) !== (b[1] > y) && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]) ins = !ins; } return ins; };
  /* [base, scenario]: the people-weighted level of service of a hexagon or a census polygon of a city, both under the scoring on show */
  async function scenarioLevels(ctx, scn) {
    const S = window.__scoreScenarios, D = await window.__scoreApi.load().catch(() => null); if (!D || !D.vR) return null; const cells = [], g = ctx.geometry;
    if (ctx.cell) { const r = h3.getResolution(ctx.cell), add = (c) => { if (c !== undefined) cells.push(c); }; if (r < D.R) h3.cellToChildren(ctx.cell, D.R).forEach((k) => add(D.vR.get(k))); else add(D.vR.get(h3.cellToParent(ctx.cell, D.R))); }
    else for (const p of !g ? [] : g.type === 'Polygon' ? [g.coordinates] : g.type === 'MultiPolygon' ? g.coordinates : []) for (let c = 0; c < D.nc; c++) if (inRing(D.cx[c], D.cy[c], p[0]) && !p.slice(1).some((h) => inRing(D.cx[c], D.cy[c], h))) cells.push(c);
    if (!cells.length) return null; const mean = (los) => { let a = 0, w = 0; for (const c of cells) { const p = D.pop[c] > 0 ? D.pop[c] : 1e-6; a += p * los[c]; w += p; } return a / w; };
    if (scn.id === 'edits') { const v = ctx.cell && window.__scoreCellValue(ctx.cell, h3.getResolution(ctx.cell)); return v ? [v.base, v.score] : null; }
    return [mean(await S.scoresOf('base')), mean(await S.scoresOf(scn.id))];
  }
  const link = async () => { try { const N = window.NATION_CFG, A = window.__scoreApi, sel = document.getElementById('scorePreset'), n = N ? (A && A.presetName ? A.presetName() : '') : sel && sel.selectedOptions[0] ? sel.value + ' ' + sel.selectedOptions[0].textContent : '';
    const s = N ? Object.fromEntries(((A && A.baked && A.baked()) || []).map((p) => [p.name, p])) : CFG.scoring ? (await (await fetch(CFG.scoring)).json()).scorings || {} : {}; return ((/Literature/.test(n) ? s.Literature : s.Fit) || {}).share_mapping || null; } catch (e) { return null; } };
  let linkP = null, linkOf; const est = (m, los) => window.__potEstShare(los, 0, m);   // stats_potential.js
  window.__cellPopupExtra = async function (ctx, el) {
    const root = el && el.querySelector('.mcx'); if (!root) return; el.classList.add('mc'); el.style.maxWidth = 'none'; shell().drop();
    if (root.contains(document.activeElement)) document.activeElement.blur(); root.scrollTop = 0;   // the popup puts the focus on its first button, which is far down
    fit({ getElement: () => (el.isConnected ? el : null) }); const row = ctx.row;
    const all = root.querySelector('[data-all]'), box = root.querySelector('.all');
    if (all) all.addEventListener('click', () => {
      if (box.innerHTML) { box.innerHTML = ''; return; }
      const keys = Object.keys(row).filter((k) => ok(row[k]) && typeof row[k] !== 'boolean' && !/^_|^h3|GEOID|^geo_?id$/i.test(k)), lab = window.__fieldLabelsFor ? window.__fieldLabelsFor(keys) : {}, S = place(ctx);
      const G = [['Transit and travel', /commut|transit|walk|bike|car_|vehicle|motor|level_of_service/i], ['Work and income', /job|worker|labor|employ|income|poverty|wage|business/i], ['Homes', /household|housing|owner|renter|tenure|dwelling|rent|home|building|gba_|built/i], ['Education', /educat|school|degree|bachelor|university/i], ['Elections', /^elec_/i], ['People', /./]];
      const fmt = (k) => (window.__columnText && window.__columnText(k, row[k])) || (window.__shapePopupNum ? window.__shapePopupNum(row[k], k) : num(row[k]));
      const draw = (q) => { const sets = G.map(([g]) => [g, []]); keys.filter((k) => !q || String(lab[k] || k).toLowerCase().includes(q)).forEach((k) => sets[G.findIndex(([, re]) => re.test(k))][1].push(k));
        list.innerHTML = axis(S) + sets.filter((s) => s[1].length).map(([g, ks]) => '<div class="g">' + g + '</div>' + ks.sort((a, b) => String(lab[a]).localeCompare(String(lab[b]))).map((k) => '<div class="d"><span class="n" title="' + esc(lab[k] || k) + '">' + esc(lab[k] || k) + '</span><span class="v">' + fmt(k) + '</span>' + dot(S ? S.pct(k, row[k]) : null) + '</div>').join('')).join(''); };
      box.innerHTML = '<div style="height:8px"></div><input type="search" placeholder="Search..."><div></div>'; const inp = box.querySelector('input'), list = box.lastChild; inp.addEventListener('input', () => draw(inp.value.trim().toLowerCase())); draw('');
    });
    const sel = (document.getElementById('scorePreset') || {}).value; if (!linkP || linkOf !== sel) { linkP = link(); linkOf = sel; } const rk = REAL.find((k) => ok(row[k])), real = rk ? frac(row[rk]) : null, m = await linkP, scn = scenario(), survey = await surveyOf(ctx);
    const main = survey && survey.one ? survey.main : null, areaLos = main && !scn && m ? await areaLevel(main) : null;
    const small = (t) => '<small style="display:block;font-size:12px;opacity:.7;line-height:1.2">' + esc(t) + '</small>', cols = (w) => '<div class="f" style="grid-template-columns:92px 1fr ' + w + '">';
    const line = (t, v, sub) => cols(sub && sub[0] ? '80px' : '38px') + '<span>' + t + (sub && sub[1] ? small(sub[1]) : '') + '</span>' + MS.bar(v) + '<em style="white-space:nowrap">' + pct(v) + (sub && sub[0] ? ' ' + sub[0] : '') + '</em></div>';
    const seen = (y) => 'Observed' + (y ? '</span> <span>(' + esc(y) + ')' : '');   // the word on its own, for the translation
    const MS = window.__modeSplit, wk = WALKED.find((k) => ok(row[k[0]])); MS.style();
    /* the bus and the car at the ends of the bar: the two parts of the trips it is full with; walking under it, on its own: a part of all trips */
    const ends = cols('38px').replace('">', ';min-height:18px">') + '<span></span><span style="display:flex;justify-content:space-between">' + MS.bus + MS.car + '</span><em></em></div>';
    const walked = (label, v, at) => cols('38px').replace('">', ';margin-top:7px;padding-top:7px;border-top:1px solid rgba(110,125,145,.22)">') + '<span>' + label + small('Share of all trips') + (at ? small(at) : '') + '</span><span>' + MS.thin(v) + '</span><em>' + pct(v) + '</em></div>';
    const caption = '<div style="font-size:12px;opacity:.7;margin:-4px 0 5px">Share of motorized trips</div>' + ends;
    const chip = (t) => '<span style="font-size:12px;font-weight:600;padding:1px 7px;border-radius:9px;background:rgba(110,125,145,.22);white-space:nowrap">' + esc(t) + '</span>';
    const card = (level, name, h, light) => '<div class="ar" style="border-radius:9px;padding:7px 9px 8px;margin-top:6px;' + (light ? 'background:rgba(110,125,145,.09)' : 'border:1px solid rgba(110,125,145,.45)') + '"><div style="display:flex;align-items:center;gap:6px;margin-bottom:4px">' + chip(level) + (name ? '<b style="font-size:12.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' + esc(name) + '</b>' : '') + '</div>' + h + '</div>';
    /* the clicked shape: its level and name */
    const title = (root.querySelector('.h b') || {}).textContent || '', cut = String(ctx.title || '').indexOf(':'), shape = ctx.cell ? ['Hexagon', ''] : cut > 0 ? [ctx.title.slice(0, cut).replace(/^\p{L}/u, (c) => c.toUpperCase()), ctx.title.slice(cut + 1).trim()] : ['', title];
    const put = (h) => { if (root.isConnected && h) root.querySelector('.share').innerHTML = sect('Transit share', h); };
    const change = (a, b) => { const d = 100 * (b - a); return '<span style="color:' + (d > 0.05 ? '#0072b2' : d < -0.05 ? '#d55e00' : 'inherit') + '">(' + (d >= 0.05 ? '+' : d <= -0.05 ? '−' : '') + Math.abs(d).toFixed(1) + ')</span>'; };
    if (scn) {   // a scenario or an edited network: what the base predicts, what the scenario does and the change
      const foot = wk ? walked(wk[1], frac(row[wk[0]]), survey && survey.main && survey.main.level) : '';
      const draw = (a, b) => { const h = (ok(a) ? line('Base', a, ['', 'Predicted']) : '') + (ok(b) ? line('Scenario', b, [ok(a) ? change(a, b) : '', scn.name]) : ''); put(h ? caption + h + foot : foot); };
      draw(null, null);
      if (row.__share) { draw(row.__shareBase, null); row.__share.then((v) => { if (v == null) return; row.predicted_transit_share = v; draw(row.__shareBase, v); }); }
      else if (m) scenarioLevels(ctx, scn).then((v) => { if (v) draw(est(m, v[0]), est(m, v[1])); });
    } else {
      const predicted = m && ok(row.level_of_service) ? est(m, +row.level_of_service) : ok(row.predicted_transit_share) ? +row.predicted_transit_share : null;
      const pred = (v) => (ok(v) ? line('Predicted', v) : '');
      const draw = (e) => {
        if (main) {
          const own = card(main.level, main.name, (ok(main.observed) ? line('<span>' + seen(main.year) + '</span>', main.observed) : '') + pred(ok(areaLos) ? est(m, areaLos) : null) + (ok(main.walk) ? walked(main.kind === 'active' ? 'Walking and cycling' : 'Walking', main.walk) : ''));
          return put(caption + own + (survey.same || !ok(e) ? '' : card(shape[0], shape[1], pred(e), true)));
        }
        const h = (ok(real) ? line('<span>' + seen((window.SCORE_CFG || window.NATION_CFG || {}).shareYear) + '</span>', real) : '') + pred(e) + (wk ? walked(wk[1], frac(row[wk[0]])) : '');
        put(h ? caption + card(shape[0], shape[1], h, !survey && !ok(real)) : '');
      };
      draw(predicted); if (row.__share) row.__share.then((v) => { if (v == null) return; row.predicted_transit_share = v; draw(v); });   // under a scoring that the page works out
    }
    if (ctx.cell && window.__uSample && __uSample.reach) {
      const R = await __uSample.reach(ctx.cell).catch(() => null), N = R && R.length ? await stopsOf(ctx.cell).catch(() => null) : null; if (!N || !root.isConnected) return;
      root.querySelector('.reach').innerHTML = sect('Best stops from here', '<div class="sh"><span></span><span>Headway</span><span>Speed</span><span>Walk</span><span>Score</span></div>' + R.slice(0, 3).map((x, i) => '<button class="sb" type="button" data-i="' + i + '"><span class="n">' + esc(pretty(N.names[x.stop]) || 'Stop') + (x.share >= 0.005 && x.share < 0.995 ? ' <span style="font-weight:400;font-size:11.5px;opacity:.8">' + ofPeople(x.share) + '</span>' : '') + '</span><span class="w"><span class="md"><span class="on">' + (NAME[MODES[x.mode]] || '') + '</span></span></span><span class="v">' + (x.h > 0 ? short(x.h) : '') + '</span><span class="v">' + (x.v > 0 ? Math.round(x.v) + ' km/h' : '') + '</span><span class="v">' + Math.max(10, Math.round(x.dist / 10) * 10) + ' m</span><span class="q" style="background:' + blue(x.score) + ';color:' + ink(blue(x.score)) + '">' + Math.round(x.score) + '</span></button>').join(''));
      root.querySelectorAll('.reach .sb').forEach((b) => b.addEventListener('click', () => { const q = N.at(R[+b.dataset.i].stop); let best = null, bd = 0.003; for (const k of records()) { const d = Math.hypot((k.lon - q[0]) * 0.75, k.lat - q[1]); if (d < bd) { bd = d; best = k; } } if (best) stopCard(best, [best.lon, best.lat]); }));
      fit({ getElement: () => (el.isConnected ? el : null) });
    }
  };
})();
