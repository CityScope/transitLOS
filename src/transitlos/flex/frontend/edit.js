/* Map editor engine: routes, stops and new lines changed in the browser, the flexible score recomputed from them without the server.
 *
 * Data (transitlos.flex.export.export_routes, under <area>/routes/): routes.json (routes, the stations each serves, the departure tiles),
 * lines.json (route shapes), dep_<tile>.bin (every departure at every station: route, direction sector, mode rank, time, window distance and
 * time of its speed). Tiles are fetched only for the stations an edit touches.
 *
 * Edits are factors on whole routes (user rule): a route's speed factor divides the time of all its departures, its headway factor multiplies
 * its headway at every station it serves (the new timetable runs from the departure closest to the middle of the scoring window at the new
 * interval, both ways to the window's ends), its mode replaces the mode of all its departures; routes and stops can be deleted; new lines add
 * stations (a point within STATION_M of an existing station joins it). Every station an edit touches gets its profiles rebuilt exactly as the
 * server builds them (profiles.feed_candidates: mode tiers x minimum speed in 5 km/h steps, headway the better direction, speed sum of distance
 * over sum of time; then flexcore.c select_profiles: dominance and the cap); stations no edit touches keep their exported profiles. Cells of
 * new stations: straight distance x the area's detour factor, up to MAX_WALK_M.
 *
 *   const E = FlexEdit.create(D, base, scoreParams)   D = the area's flex data (flex_tab.js), base = its folder URL
 *   await E.load(); E.routes; E.lines; const changed = await E.apply(); E.afterCells(S, los)
 */
(function (root) {
  const CFG = { tau: 0.30, gamma: 2.0, delta: 0.05, domH: 0.10, domV: 0.05, hMax: 1e9, vMin: 0, sMin: 0 };   // core.Config defaults
  const STEP = 5, STATION_M = 150, MAX_WALK_M = 1500;
  const AX_HEAD = 1, AX_MODE = 2, AX_SPEED = 3;

  function headway(times, T) {   // direction_subset.direction_headway_minutes on times sorted, s after the window start
    const n = times.length; if (!n) return Infinity;
    let s = 0;
    for (let i = 1; i < n; i++) { const g = times[i] - times[i - 1]; s += g * g; }
    const ini = times[0] + (T - times[n - 1]);
    return (s + ini * ini) / T / 60;
  }
  function metres(lon1, lat1, lon2, lat2) {
    const dy = (lat2 - lat1) * 110574, dx = (lon2 - lon1) * 111320 * Math.cos((lat1 + lat2) * Math.PI / 360);
    return Math.hypot(dx, dy);
  }

  /* profiles.feed_candidates for one station's departures {t, sec, rank, dist, tm[, grp]} -> [{mode, h, v}]. The server builds the
   * candidates of each feed group (feeds loaded together on one day) on its own and pools them at a station both groups have: so does this. */
  function candidates(dep, T) {
    if (dep.grp && dep.grp.length) {
      const gs = [...new Set(dep.grp)];
      if (gs.length > 1) {
        const out = [];
        for (const g of gs) {
          const sub = { t: [], sec: [], rank: [], dist: [], tm: [] };
          for (let i = 0; i < dep.t.length; i++) if (dep.grp[i] === g) for (const k in sub) sub[k].push(dep[k][i]);
          out.push(...candidates(sub, T));
        }
        return out;
      }
    }
    const n = dep.t.length, spd = new Float64Array(n), out = [];
    for (let i = 0; i < n; i++) spd[i] = (isFinite(dep.dist[i]) && isFinite(dep.tm[i]) && dep.tm[i] > 0) ? dep.dist[i] / 1000 / (dep.tm[i] / 3600) : NaN;
    for (let mode = 0; mode < 3; mode++) {
      let any = false, top = -Infinity;
      for (let i = 0; i < n; i++) if (dep.rank[i] >= mode) { any = true; if (isFinite(spd[i]) && spd[i] > top) top = spd[i]; }
      if (!any) continue;
      top = isFinite(top) ? Math.floor(top / STEP) * STEP : 0;
      const seen = new Set();
      for (let k = 0; k <= Math.round(top / STEP); k++) {
        const cut = k * STEP, s0 = [], s1 = [];
        let nk = 0, sd = 0, st = 0, ok = false;
        for (let i = 0; i < n; i++) {
          if (dep.rank[i] < mode || (isFinite(spd[i]) && spd[i] < cut)) continue;
          nk++;
          (dep.sec[i] ? s1 : s0).push(dep.t[i]);
          if (isFinite(dep.dist[i]) && isFinite(dep.tm[i]) && dep.tm[i] > 0) { ok = true; sd += dep.dist[i]; st += dep.tm[i]; }
        }
        if (!nk || seen.has(nk)) continue;
        seen.add(nk);
        s0.sort((a, b) => a - b); s1.sort((a, b) => a - b);
        const hw = Math.min(headway(s0, T), headway(s1, T));
        if (!isFinite(hw) || !ok) continue;
        out.push({ mode, h: hw, v: sd / 1000 / (st / 3600) });
      }
    }
    return out;
  }

  /* flexcore.c select_core on profiles (axes headway, mode, speed) */
  function selectCore(it, cap) {
    const n = it.length, ax = [AX_HEAD, AX_MODE, AX_SPEED], na = 3;
    let hmin = 1e18, hmax = -1e18, vmin = 1e18, vmax = -1e18, qmax = -1e18;
    for (const x of it) { hmin = Math.min(hmin, x.h); hmax = Math.max(hmax, x.h); vmin = Math.min(vmin, x.v); vmax = Math.max(vmax, x.v); qmax = Math.max(qmax, x.q); }
    const lh = Math.log(hmax) - Math.log(hmin), lv = vmax - vmin, g = [null, new Float64Array(n), new Float64Array(n), new Float64Array(n)];
    for (let i = 0; i < n; i++) {
      g[AX_HEAD][i] = lh > 1e-9 ? (Math.log(hmax) - Math.log(it[i].h)) / lh : 1;
      g[AX_MODE][i] = it[i].mode / 2;
      g[AX_SPEED][i] = lv > 1e-9 ? (it[i].v - vmin) / lv : 1;
    }
    const clampg = (x) => (x < 1e-3 ? 1e-3 : (x > 1 ? 1 : x)), chosen = new Uint8Array(n), out = [];
    const add = (i) => { if (!chosen[i] && out.length < cap) { chosen[i] = 1; out.push(i); } };
    let bi = 0;
    for (let i = 1; i < n; i++) if (it[i].q > it[bi].q) bi = i;
    add(bi);
    for (let size = 1; size < na && out.length < cap; size++) {
      const idx = []; for (let j = 0; j < size; j++) idx.push(j);
      for (;;) {
        let hasMode = false;
        for (let j = 0; j < size; j++) if (ax[idx[j]] === AX_MODE) hasMode = true;
        for (let li = 0; li < (hasMode ? 3 : 1) && out.length < cap; li++) {
          const level = hasMode ? 2 - li : -1;
          const sc = (i) => { let s = 0; for (let j = 0; j < size; j++) s += Math.log(clampg(g[ax[idx[j]]][i])); return Math.exp(s / size); };
          let best = -1;
          for (let i = 0; i < n; i++) { if (level >= 0 && it[i].mode !== level) continue; const s = sc(i); if (s > best) best = s; }
          if (best < 0) continue;
          let pick = -1;
          for (let i = 0; i < n; i++) {
            if (level >= 0 && it[i].mode !== level) continue;
            if (sc(i) >= best * (1 - CFG.tau) && (pick < 0 || it[i].q > it[pick].q)) pick = i;
          }
          if (pick >= 0) add(pick);
        }
        let j = size - 1;
        while (j >= 0 && idx[j] === na - size + j) j--;
        if (j < 0) break;
        idx[j]++;
        for (let k = j + 1; k < size; k++) idx[k] = idx[k - 1] + 1;
      }
    }
    while (out.length < cap) {
      let pick = -1, bgain = -1, bdmin = 0;
      for (let i = 0; i < n; i++) {
        if (chosen[i]) continue;
        let dm = 1e18;
        for (const c of out) { let s = 0; for (const a of ax) { const dd = g[a][i] - g[a][c]; s += dd * dd; } s = Math.sqrt(s / na); if (s < dm) dm = s; }
        const qq = qmax > 0 ? it[i].q / qmax : 1, gain = Math.pow(qq < 0 ? 0 : qq, CFG.gamma) * dm;
        if (gain > bgain) { bgain = gain; pick = i; bdmin = dm; }
      }
      if (pick < 0 || bdmin < CFG.delta) break;
      add(pick);
    }
    return out;
  }
  /* flexcore.c select_profiles_one: floors, exact dominance, tolerance merge best first, cap P. cand [{mode,h,v}], q(mode,h,v) the stop score */
  function selectProfiles(cand, P, q) {
    const it = [];
    for (const c of cand) {
      if (!(c.h <= CFG.hMax) || !(c.v >= CFG.vMin)) continue;
      const qq = q(c.mode, c.h, c.v);
      if (qq < CFG.sMin) continue;
      it.push({ mode: c.mode, h: c.h, v: c.v, q: qq });
    }
    const m = it.length, keep = new Uint8Array(m);
    for (let i = 0; i < m; i++) {
      keep[i] = 1;
      for (let j = 0; j < m && keep[i]; j++) {
        if (i === j) continue;
        const ge = it[j].mode >= it[i].mode && it[j].h <= it[i].h && it[j].v >= it[i].v;
        const eq = it[j].mode === it[i].mode && it[j].h === it[i].h && it[j].v === it[i].v;
        if (ge && (!eq || j < i)) keep[i] = 0;
      }
    }
    const ord = [];
    for (let i = 0; i < m; i++) if (keep[i]) ord.push(i);
    for (let a = 1; a < ord.length; a++) { const x = ord[a]; let b = a - 1; while (b >= 0 && it[ord[b]].q < it[x].q) { ord[b + 1] = ord[b]; b--; } ord[b + 1] = x; }
    const kept = [];
    for (const a of ord) {
      let dom = false;
      for (const b of kept) if (it[b].mode >= it[a].mode && it[b].h <= it[a].h * (1 + CFG.domH) && it[b].v >= it[a].v * (1 - CFG.domV)) { dom = true; break; }
      if (!dom) kept.push(a);
    }
    const it2 = kept.map((k) => it[k]);
    return (it2.length <= P ? it2 : selectCore(it2, P).map((k) => it2[k]));
  }

  function create(D, base, scoreParams) {
    const E = { D, base: base + 'routes/', routes: [], lines: null, T: 57600, detour: 1.3, tiles: {}, tileOf: null,
                route: {}, stDel: new Set(), newRoutes: [], newStations: [], modified: new Set(), extras: [], listeners: [] };
    const P = D.P, S0 = D.S;
    E.S0 = S0;
    let qS = null;
    const q = (mode, h, v) => {   // default stop score (the profile selection uses the scoring the data were built with)
      if (!qS) qS = FlexScore.prepare(scoreParams);
      const out = new Float32Array(1);
      FlexScore.stopScores(qS, Int8Array.of(mode), Float32Array.of(h), Float32Array.of(v), 1, out);
      return out[0];
    };
    E.baseMd = D.md.slice(); E.baseHh = D.hh.slice(); E.baseVv = D.vv.slice(); E.baseNp = D.np.slice();

    E.load = async function () {
      if (E.ready) return E.ready;
      E.ready = (async () => {
        const j = await (await fetch(E.base + 'routes.json')).json();
        E.routes = j.routes || []; E.group = E.routes.map((r) => { const m = /^g(\d+):/.exec(r.id); return m ? +m[1] : 0; }); E.T = (j.window ? j.window[1] - j.window[0] : 57600); E.detour = j.detour || 1.3;
        E.tileDeg = j.tile_deg || 0.05; E.tileIndex = j.tiles || {};
        E.tileOf = new Map();
        for (const k in E.tileIndex) for (const s of E.tileIndex[k].s) E.tileOf.set(s, k);
        try { E.lines = await (await fetch(E.base + 'lines.json')).json(); } catch (e) { E.lines = { type: 'FeatureCollection', features: [] }; }
        const ll = await fetch(base + 'stop_lonlat.bin');
        E.lonlat = new Float32Array(await ll.arrayBuffer());
        E.names = [];
        try {
          const [ps, pn] = await Promise.all([fetch(base + 'pt_station.bin').then((r) => r.arrayBuffer()), fetch(base + 'pt_names.json').then((r) => r.json())]);
          const st = new Int32Array(ps);
          for (let i = 0; i < st.length; i++) if (pn[i] && (!E.names[st[i]] || pn[i].length < E.names[st[i]].length)) E.names[st[i]] = pn[i];   // the shortest of its stops' names (the station, not a platform)
        } catch (e) { /* stop names are optional */ }
        E.stRoutes = new Map();   // station -> routes serving it (routes.json)
        E.routes.forEach((r, i) => { for (const s of r.st) { let a = E.stRoutes.get(s); if (!a) E.stRoutes.set(s, (a = [])); a.push(i); } });
      })();
      return E.ready;
    };
    async function tile(k) {
      if (E.tiles[k]) return E.tiles[k];
      const info = E.tileIndex[k], n = info.n, buf = await (await fetch(E.base + 'dep_' + k + '.bin')).arrayBuffer();
      const t = { dist: new Float32Array(buf, 0, n), tm: new Float32Array(buf, 4 * n, n), t: new Uint16Array(buf, 8 * n, n), route: new Uint16Array(buf, 10 * n, n),
                  sec: new Uint8Array(buf, 12 * n, n), rank: new Uint8Array(buf, 13 * n, n), at: new Map() };
      t.part = buf.byteLength >= 15 * n ? new Uint8Array(buf, 14 * n, n) : null;   // the parent station (of a feed group) of each departure
      info.s.forEach((s, i) => t.at.set(s, [info.o[i], info.o[i + 1]]));
      E.tiles[k] = t;
      return t;
    }
    E.loadStations = async function (list) {
      const ks = new Set();
      for (const s of list) { if (s >= S0) continue; const k = E.tileOf.get(s); if (k && !E.tiles[k]) ks.add(k); }
      const keys = [...ks];   // a few at a time: a long route spans many tiles
      for (let i = 0; i < keys.length; i += 6) await Promise.all(keys.slice(i, i + 6).map(tile));
    };
    E.R0 = () => E.routes.length;
    E.routeInfo = (r) => (r < E.routes.length ? E.routes[r] : E.newRoutes[r - E.routes.length]);
    /* per route: v speed factor, h headway factor, mode (null = its own), del, skip [stations it no longer serves], add [stations it now serves] */
    E.edit = (r) => E.route[r] || (E.route[r] = { v: 1, h: 1, mode: null, del: false, skip: [], add: [] });
    E.isEdited = (r) => { const e = E.route[r]; return !!(e && (e.v !== 1 || e.h !== 1 || e.mode !== null || e.del || e.skip.length || e.add.length)); };
    E.skips = (s, r) => { const e = E.route[r]; return !!(e && e.skip.indexOf(s) >= 0); };
    E.stationsOf = function (r) {
      const e = E.route[r], st = r < E.routes.length ? E.routes[r].st : E.newRoutes[r - E.routes.length].st;
      return e && e.add.length ? [...new Set([...st, ...e.add])] : st;
    };
    E.routesAt = function (s) {   // every route at s, the ones that skip it included (the station's table shows them, to restore)
      const out = (E.stRoutes.get(s) || []).slice();
      for (const r in E.route) if (E.route[r].add.indexOf(s) >= 0 && out.indexOf(+r) < 0) out.push(+r);
      E.newRoutes.forEach((nr, i) => { if (!nr.gone && nr.st.indexOf(s) >= 0) out.push(E.routes.length + i); });
      return out;
    };
    E.typical = function (r) {   // the route's median headway and speed over its own stations (the timetable of a stop added to it)
      if (r >= E.routes.length) { const nr = E.newRoutes[r - E.routes.length]; return { h: nr.h, v: nr.v }; }
      if (E._typ && E._typ[r]) return E._typ[r];
      const hs = [], vs = [];
      for (const s of E.routes[r].st) { const c = E.stats(s, [r], false); if (c) { if (isFinite(c.h)) hs.push(c.h); if (isFinite(c.v)) vs.push(c.v); } }
      const med = (a, d) => { if (!a.length) return d; a.sort((x, y) => x - y); return a[Math.floor(a.length / 2)]; };
      const t = { h: med(hs, 15), v: med(vs, 20) };
      if (hs.length) (E._typ || (E._typ = {}))[r] = t;   // cached once the route's stations are loaded
      return t;
    };
    E.lonlatOf = (s) => (s < S0 ? [E.lonlat[2 * s], E.lonlat[2 * s + 1]] : [E.newStations[s - S0].lon, E.newStations[s - S0].lat]);
    E.nameOf = (s) => (s < S0 ? (E.names[s] || '') : (E.newStations[s - S0].name || ''));

    function timetable(h) {   // departures every h min from the middle of the window to both ends
      const T = E.T, mid = T / 2, step = h * 60, out = [];
      if (!(step > 0) || !isFinite(step)) return out;
      for (let x = mid; x >= 0; x -= step) out.push(x);
      for (let x = mid + step; x <= T; x += step) out.push(x);
      return out.sort((a, b) => a - b);
    }
    /* departures at station s, with or without the edits: {t, sec, rank, dist, tm, route} */
    E.departures = function (s, edits = true) {
      const o = { t: [], sec: [], rank: [], dist: [], tm: [], route: [], grp: [] };
      if (edits && E.stDel.has(s)) return o;
      if (s < S0) {
        const k = E.tileOf.get(s), tl = k && E.tiles[k], at = tl && tl.at.get(s);
        if (at) {
          let i = at[0];
          while (i < at[1]) {
            const r = tl.route[i], sc = tl.sec[i];
            let j = i;
            while (j < at[1] && tl.route[j] === r && tl.sec[j] === sc) j++;
            const e = edits ? E.route[r] : null;
            if (!(e && (e.del || e.skip.indexOf(s) >= 0))) {
              const rank = e && e.mode !== null ? e.mode : tl.rank[i], vf = e ? e.v : 1;
              if (e && e.h !== 1) {   // a new timetable at the scaled headway, from the departure closest to the middle of the window
                const times = []; let sd = 0, nd = 0, stt = 0, nt = 0;
                for (let x = i; x < j; x++) { times.push(tl.t[x]); if (isFinite(tl.dist[x])) { sd += tl.dist[x]; nd++; } if (isFinite(tl.tm[x]) && tl.tm[x] > 0) { stt += tl.tm[x]; nt++; } }
                const hNew = headway(times, E.T) * e.h, step = hNew * 60;
                let anchor = times[0];
                for (const x of times) if (Math.abs(x - E.T / 2) < Math.abs(anchor - E.T / 2)) anchor = x;
                const gen = [];
                if (step > 0 && isFinite(step)) { for (let x = anchor; x >= 0; x -= step) gen.push(x); for (let x = anchor + step; x <= E.T; x += step) gen.push(x); }
                const dm = nd ? sd / nd : NaN, tmm = nt ? stt / nt / vf : NaN;
                for (const x of gen) { o.t.push(x); o.sec.push(sc); o.rank.push(rank); o.dist.push(dm); o.tm.push(tmm); o.route.push(r); o.grp.push(tl.part ? tl.part[i] : E.group[r]); }
              } else {
                for (let x = i; x < j; x++) { o.t.push(tl.t[x]); o.sec.push(sc); o.rank.push(rank); o.dist.push(tl.dist[x]); o.tm.push(tl.tm[x] / vf); o.route.push(r); o.grp.push(tl.part ? tl.part[x] : E.group[r]); }
              }
            }
            i = j;
          }
        }
      }
      if (edits) {   // new lines, and stops added to a route: a regular timetable both ways at the route's (new line's) headway and speed
        const g = o.grp.length ? o.grp[0] : -1;   // it runs with the station's services (the first feed group there)
        const add = (r, base, e, mode0) => {
          if (e.del || e.skip.indexOf(s) >= 0) return;
          const times = timetable(base.h * e.h), v = base.v * e.v, rank = e.mode !== null ? e.mode : mode0;
          for (const sc of [0, 1]) for (const x of times) { o.t.push(x); o.sec.push(sc); o.rank.push(rank); o.dist.push(v / 3.6 * 600); o.tm.push(600); o.route.push(r); o.grp.push(g); }
        };
        for (const r in E.route) { const e = E.route[r]; if (+r < E.routes.length && e.add.indexOf(s) >= 0) add(+r, E.typical(+r), e, E.routes[r].mode); }
        E.newRoutes.forEach((nr, k) => {
          if (nr.gone || nr.st.indexOf(s) < 0) return;
          const r = E.routes.length + k;
          add(r, nr, E.route[r] || { v: 1, h: 1, mode: null, del: false, skip: [], add: [] }, nr.mode);
        });
      }
      return o;
    };
    /* headway (min, the better direction), speed (km/h), mode and stop score (0-100, current scoring) of some routes at station s */
    E.stats = function (s, routes, edits = true, params = null) {
      const d = E.departures(s, edits), keep = new Set(routes), s0 = [], s1 = [];
      let sd = 0, st = 0, mode = -1;
      for (let i = 0; i < d.t.length; i++) {
        if (!keep.has(d.route[i])) continue;
        (d.sec[i] ? s1 : s0).push(d.t[i]);
        if (isFinite(d.dist[i]) && isFinite(d.tm[i]) && d.tm[i] > 0) { sd += d.dist[i]; st += d.tm[i]; }
        if (d.rank[i] > mode) mode = d.rank[i];
      }
      if (mode < 0) return null;
      s0.sort((a, b) => a - b); s1.sort((a, b) => a - b);
      const h = Math.min(headway(s0, E.T), headway(s1, E.T)), v = st > 0 ? sd / 1000 / (st / 3600) : NaN;
      const S = FlexScore.prepare(params || scoreParams), out = new Float32Array(1);
      FlexScore.stopScores(S, Int8Array.of(mode), Float32Array.of(h), Float32Array.of(isFinite(v) ? v : 0), 1, out);
      return { h, v, mode, score: 100 * out[0] };
    };

    function grow(n) {   // room for new stations in the flex arrays
      if (n <= D.S) return;
      const md = new Int8Array(n * P).fill(-1), hh = new Float32Array(n * P), vv = new Float32Array(n * P), np = new Int32Array(n), ss = new Float32Array(n * P);
      md.set(D.md); hh.set(D.hh); vv.set(D.vv); np.set(D.np);
      D.md = md; D.hh = hh; D.vv = vv; D.np = np; D.ss = ss; D.S = n;
    }
    E.addStation = function (lon, lat, name) {   // an existing station within STATION_M, else a new one
      let best = -1, bd = STATION_M;
      for (let s = 0; s < S0; s++) { if (E.stDel.has(s)) continue; const d = metres(lon, lat, E.lonlat[2 * s], E.lonlat[2 * s + 1]); if (d < bd) { bd = d; best = s; } }
      E.newStations.forEach((ns, i) => { if (ns.gone) return; const d = metres(lon, lat, ns.lon, ns.lat); if (d < bd) { bd = d; best = S0 + i; } });
      if (best >= 0) return best;
      E.newStations.push({ lon, lat, name: name || '' });
      grow(S0 + E.newStations.length);
      return S0 + E.newStations.length - 1;
    };
    E.addRoute = function (o) {   // {name, mode 0/1/2, h min, v km/h, color, st [stations], coords [[lon,lat]...]}
      E.newRoutes.push(Object.assign({ gone: false }, o));
      return E.routes.length + E.newRoutes.length - 1;
    };
    E.removeNewRoute = function (r) { const nr = E.newRoutes[r - E.routes.length]; if (nr) nr.gone = true; };

    function cellIndex() {   // grid of the cell centres (0.01 degree)
      if (E.grid) return E.grid;
      const g = new Map();
      for (let c = 0; c < D.nc; c++) { const k = Math.floor(D.cx[c] * 100) + ':' + Math.floor(D.cy[c] * 100); let a = g.get(k); if (!a) g.set(k, (a = [])); a.push(c); }
      return (E.grid = g);
    }
    function cellsNear(lon, lat, r) {
      const g = cellIndex(), out = [], dLat = r / 110574, dLon = r / (111320 * Math.cos(lat * Math.PI / 180));
      for (let x = Math.floor((lon - dLon) * 100); x <= Math.floor((lon + dLon) * 100); x++)
        for (let y = Math.floor((lat - dLat) * 100); y <= Math.floor((lat + dLat) * 100); y++)
          for (const c of (g.get(x + ':' + y) || [])) { const d = metres(lon, lat, D.cx[c], D.cy[c]); if (d <= r) out.push([c, d]); }
      return out;
    }

    function rebuildOne(s) {   // the profiles of one station from its departures with the edits (the tiles of the station must be loaded)
      const b = s * P;
      let cand = E.stDel.has(s) ? [] : candidates(E.departures(s), E.T);
      if (s < S0 && !E.tileOf.has(s) && !E.stDel.has(s))   // no departures exported for it: its own profiles stay, with what an edit adds
        for (let j = 0; j < E.baseNp[s]; j++) cand.push({ mode: E.baseMd[b + j], h: E.baseHh[b + j], v: E.baseVv[b + j] });
      const prof = selectProfiles(cand, P, q);
      for (let j = 0; j < P; j++) {
        const p = prof[j];
        D.md[b + j] = p ? p.mode : -1; D.hh[b + j] = p ? p.h : 0; D.vv[b + j] = p ? p.v : 0;
      }
      D.np[s] = prof.length;
    }
    /* the same for a list of stations, without the async loading (the scenario searches evaluate many headway changes: the tiles are loaded once before) */
    E.rebuildStations = function (list) { for (const s of list) rebuildOne(s); };

    /* every station an edit touches gets its profiles rebuilt; the others go back to the exported ones */
    E.apply = async function () {
      await E.load();
      const touched = new Set(E.stDel);
      for (const r in E.route) if (E.isEdited(+r)) for (const s of E.stationsOf(+r)) touched.add(s);
      E.newRoutes.forEach((nr) => { if (!nr.gone) for (const s of nr.st) touched.add(s); });
      await E.loadStations([...touched]);
      const all = new Set([...touched, ...E.modified]), prevCells = E.extraCells || [];
      for (const s of all) {
        const b = s * P;
        if (s < S0 && !touched.has(s)) {   // back to the exported profiles
          D.md.set(E.baseMd.subarray(b, b + P), b); D.hh.set(E.baseHh.subarray(b, b + P), b); D.vv.set(E.baseVv.subarray(b, b + P), b); D.np[s] = E.baseNp[s];
          continue;
        }
        rebuildOne(s);
      }
      E.modified = touched;
      E.extras = [];   // cells of the new stations (not joined to an existing one)
      E.newStations.forEach((ns, i) => {
        const s = S0 + i;
        if (ns.gone || E.stDel.has(s) || !D.np[s]) return;
        if (!ns.cells) ns.cells = cellsNear(ns.lon, ns.lat, MAX_WALK_M / E.detour).map(([c, d]) => [c, d * E.detour]);
        for (const [c, d] of ns.cells) E.extras.push(c, s, d);
      });
      E.extraCells = [];
      for (let i = 0; i < E.extras.length; i += 3) E.extraCells.push(E.extras[i]);
      E.listeners.forEach((f) => f());
      return { stations: [...all], cells: [...new Set([...prevCells, ...E.extraCells])] };   // what changed (flex_tab rescores only these cells)
    };
    E.afterCells = function (S, los) {   // the new stations' cells (max with what the cell already has, as cellScores)
      const x = E.extras;
      for (let i = 0; i < x.length; i += 3) {
        const c = x[i], s = x[i + 1], d = x[i + 2], b = s * P;
        let best = los[c] / 100;
        for (let j = 0; j < D.np[s]; j++) { const v = FlexScore.outValue(S, FlexScore.walkValue(S, d, D.md[b + j], D.ss[b + j])); if (v > best) best = v; }
        los[c] = best * 100;
      }
    };
    /* the edits as JSON (stations by their coordinates, routes by their ids: valid for a rebuilt map) and back */
    const stKey = (s) => { const ll = E.lonlatOf(s); return ll[0].toFixed(6) + ',' + ll[1].toFixed(6); };
    function stOf(key) {
      const [lon, lat] = key.split(',').map(Number);
      for (let s = 0; s < S0; s++) if (Math.abs(E.lonlat[2 * s] - lon) < 2e-6 && Math.abs(E.lonlat[2 * s + 1] - lat) < 2e-6) return s;
      return E.addStation(lon, lat);
    }
    E.serialize = function () {
      const routes = {};
      for (const r in E.route) {
        if (!E.isEdited(+r) || +r >= E.routes.length) continue;
        const e = E.route[r];
        routes[E.routes[r].id] = { v: e.v, h: e.h, mode: e.mode, del: e.del, skip: e.skip.map(stKey), add: e.add.map(stKey) };
      }
      const lines = [];
      E.newRoutes.forEach((nr, k) => {
        if (nr.gone) return;
        const e = E.route[E.routes.length + k] || { v: 1, h: 1, mode: null, del: false };
        lines.push({ name: nr.name, mode: e.mode !== null ? e.mode : nr.mode, h: nr.h * e.h, v: nr.v * e.v, color: nr.color, st: nr.st.map(stKey), coords: nr.coords });
      });
      return { version: 1, routes, stations_deleted: [...E.stDel].map(stKey), lines };
    };
    E.restore = function (o) {
      E.route = {}; E.stDel.clear(); E.newRoutes.forEach((r) => { r.gone = true; });
      const byId = new Map(E.routes.map((r, i) => [r.id, i]));
      for (const id in (o.routes || {})) {
        const r = byId.get(id); if (r === undefined) continue;
        const x = o.routes[id], e = E.edit(r);
        e.v = x.v || 1; e.h = x.h || 1; e.mode = x.mode == null ? null : x.mode; e.del = !!x.del;
        e.skip = (x.skip || []).map(stOf); e.add = (x.add || []).map(stOf);
      }
      for (const k of (o.stations_deleted || [])) E.stDel.add(stOf(k));
      for (const l of (o.lines || [])) E.addRoute({ name: l.name, long: '', mode: l.mode, h: l.h, v: l.v, color: l.color, text: '#fff', st: l.st.map(stOf), coords: l.coords });
    };
    E.hasEdits = () => E.stDel.size > 0 || E.newRoutes.some((r) => !r.gone) || Object.keys(E.route).some((r) => E.isEdited(+r));
    E.reset = async function () { E.route = {}; E.stDel.clear(); E.newRoutes.forEach((r) => { r.gone = true; }); return E.apply(); };
    return E;
  }
  root.FlexEdit = { create, candidates, selectProfiles, headway };
})(typeof window !== 'undefined' ? window : globalThis);
