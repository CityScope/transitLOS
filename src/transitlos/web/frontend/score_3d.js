/* 3D view and the "Buildings" geometry of a  map (only when window.SCORE_CFG.buildings, or window.VIEW3D_CFG.buildings of a country's page, is set: the folder of the buildings' PMTiles).
 * A country's buildings carry the score of their cell (`columns` of NATION_CFG) as properties; only an edited scoring is read from the page.
 *
 *   Buildings geometry   a radio besides hexagons / circles / census (from zoom 14; zoomed out it shows the census geometry): every building footprint coloured by the score of its cell (the cell's
 *                        value is the one the Scoring tab computes, through the same `access_override` feature-state of the other geometries).
 *   3D                   a button: terrain (mountains) extruded from elevation tiles, the map tilted; with the Buildings geometry the buildings
 *                        are extruded to their height. Off: flat map, the pitch back to 0.
 * Terrain tiles: the city's own terrarium elevation tiles (CFG.terrain, written by scoring/build_terrain.py), else the public AWS ones (elevation only,
 * no background map: the basemap stays the OpenMapTiles one).
 * Colours: one `match` expression on the building's cell (`h3_11`) for the cells on screen, set on the layer after every move: no per-building state.
 */
(function () {
  const CFG = window.SCORE_CFG || window.VIEW3D_CFG || {};
  const NATION = !!window.VIEW3D_CFG;
  if (!CFG.buildings) return;
  const GROUP = 'input[name="__base_group"]';
  const OTHER = /^(hexagons|circles|census):/;
  let m = null, on3d = false, building = false;
  
  function layersOf(re) { return (m.getStyle().layers || []).filter((l) => re.test(l.source || '')).map((l) => l.id); }
  const BUILDING_ZOOM = CFG.buildingsLo ? 12 : 14;   // buildings are drawn from this zoom (grouped rectangles from 12, footprints from 14); below it the census geometry is shown
  const probes = () => ['bld-probe', 'bld-lo-probe'].filter((id) => m.getLayer(id));
  const pairs2d = () => ['bld-2d', 'bld-lo-2d'].filter((id) => m.getLayer(id)), pairs3d = () => ['bld-3d', 'bld-lo-3d'].filter((id) => m.getLayer(id));
  const saved = new Map();    // layer -> its visibility before the buildings geometry took over
  function applyLevel() {
    if (!building) return;
    const low = m.getZoom() < BUILDING_ZOOM;
    for (const id of layersOf(OTHER)) {
      if (!saved.has(id)) saved.set(id, m.getLayoutProperty(id, 'visibility') || 'visible');
      const census = /^census:/.test(m.getLayer(id).source || '');
      m.setLayoutProperty(id, 'visibility', census && low ? 'visible' : 'none');
    }
  }
  function restoreLayers() { saved.forEach((v, id) => { if (m.getLayer(id)) m.setLayoutProperty(id, 'visibility', v); }); saved.clear(); }
  document.addEventListener('change', (e) => { const t = e.target; if (building && t && t.name === '__base_group' && t.value !== 'building') { building = false; restoreLayers(); refreshBuildings(); } }, true);   // capture: before the page's handler of the new geometry, which has the last word
  /* the cells of the buildings on screen (colorcols.js scales a column and draws its legend from them) */
  window.__buildingCells = () => {
    const cells = new Set();
    if (building && m.getZoom() >= BUILDING_ZOOM) for (const f of m.queryRenderedFeatures({ layers: probes() })) if (f.properties && f.properties.h3_11) cells.add(f.properties.h3_11);
    return [...cells];
  };
  function setBuilding(flag) {
    building = flag;
    if (flag) { applyLevel(); clearTimeout(tm); colourBuildings(); }   // no 200 ms wait at the switch
    else restoreLayers();
    refreshBuildings();
  }
  let tm = 0, liveReady = false;
  /* baseline scores in small chunks (<buildings>/base/<res-7 cell>.bin.gz: n, n ids uint64, n scores uint8), fetched for the area on screen only */
  const chunks = new Map(), CH_RES = 7;   // key -> Map(cell id -> score), or null while loading / missing
  const pending = new Map();
  function chunk(key) {
    if (!pending.has(key)) pending.set(key, (async () => {
      try {
        const r = await fetch(CFG.buildings + '/base/' + key + '.bin.gz'); if (!r.ok) { chunks.set(key, null); return; }
        const buf = await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
        const n = Number(new BigUint64Array(buf, 0, 1)[0]), ids = new BigUint64Array(buf, 8, n), sc = new Uint8Array(buf, 8 + 8 * n, n), mp = new Map();
        for (let i = 0; i < n; i++) mp.set(ids[i].toString(16), sc[i] / 2.55);
        chunks.set(key, mp);
      } catch (e) { chunks.set(key, null); }
    })());
    return pending.get(key);
  }
  async function loadChunks(cells) {   // false when the city has no chunks
    if (!window.h3 || !window.DecompressionStream || !window.__scoreRamp) return false;
    const keys = new Set(); for (const c of cells) keys.add(window.h3.cellToParent(c, CH_RES));
    await Promise.all([...keys].map(chunk));
    return [...keys].some((k) => chunks.get(k));
  }
  function baseColour(c) {
    const mp = chunks.get(window.h3.cellToParent(c, CH_RES));
    if (!mp) return null;
    for (let r = 11; r >= 8; r--) { const id = r === 11 ? c : window.h3.cellToParent(c, r); if (mp.has(id)) return window.__scoreRamp(mp.get(id)); }
    return null;
  }
  let cellLoad = null; window.addEventListener('cellvaluesload', () => { clearTimeout(cellLoad); cellLoad = setTimeout(() => { if (building) colourBuildings(); }, 60); });
  async function colourBuildings() {
    if (!building || !m.getLayer('bld-2d')) return;
    if (NATION) { paintCells(nationColour()); return; }
    let cc = (c) => window.__scoreCellColour ? window.__scoreCellColour(c, 11) : null;
    const by = window.__colorBy || 'level_of_service', column = !!window.__colorCols && window.__colorCols.is(by);
    if (by !== 'level_of_service') {   // "Color by": the cell's own colour; a column needs no scores
      if (!column && window.__scoreApi && window.__scoreApi.load) await window.__scoreApi.load();
      if (!window.__scoreCellColour) return;
    } else if (!liveReady) {   // until the whole city's scores have loaded: the baseline scores of the chunks on screen
      const cs = new Set(); for (const f of m.queryRenderedFeatures({ layers: probes() })) if (f.properties && f.properties.h3_11) cs.add(f.properties.h3_11);
      if (!cs.size) return;   // the building tiles have not arrived: the next sourcedata / moveend colours them
      if (await loadChunks(cs)) cc = baseColour;
      else if (window.__scoreApi && window.__scoreApi.load) { await window.__scoreApi.load(); liveReady = true; }
      if (!window.__scoreCellColour && cc !== baseColour) return;
    }
    if (!building) return;
    paintCells(cc);
  }
  /* a country: the "Color by" column, else the edited scoring, else the score the tiles carry */
  function nationColour() {
    const api = window.__scoreApi, cols = (window.NATION_CFG || {}).columns || {}, col = cols[api && api.presetName ? api.presetName() : 'Fit'] || 'level_of_service';
    const own = new Map(); for (const f of m.queryRenderedFeatures({ layers: probes() })) { const p = f.properties || {}; if (p.h3_11 && p[col] != null) own.set(p.h3_11, p[col]); }
    const by = window.__colorCols && window.__colorCols.is(window.__colorBy) ? window.__colorCols : null;
    return (c) => { if (by) return by.cell(c, 11); const v = window.__scoreCellValue && window.__scoreCellValue(c, 11); const x = v ? v.score : own.get(c); return x == null ? null : (window.__scoreRamp || ramp)(x); };
  }
  const RAMP = ['#d73027', '#f46d43', '#fdae61', '#fee08b', '#ffffbf', '#d9ef8b', '#a6d96a', '#66bd63', '#1a9850'];
  const ramp = (v) => RAMP[Math.max(0, Math.min(8, Math.round(v / 12.5)))];
  function paintCells(cc) {
    const cells = new Set();
    for (const f of m.queryRenderedFeatures({ layers: probes() })) if (f.properties && f.properties.h3_11) cells.add(f.properties.h3_11);
    const op = opacityOf(cells);   // the slider's opacity, lowered by the "Opacity by" column of the cell a building stands in: {base, per: Map cell -> opacity, low} or a number
    const mix = (col, o) => { const q = /rgb\((\d+),\s*(\d+),\s*(\d+)\)/.exec(col); if (!q || o >= 1) return col; return 'rgb(' + [1, 2, 3].map((i) => Math.round(+q[i] * o + 235 * (1 - o))).join(',') + ')'; };   // extrusions take one opacity: the cell's opacity is blended into its colour
    const expr = ['match', ['get', 'h3_11']], e3 = ['match', ['get', 'h3_11']], opx = ['match', ['get', 'h3_11']];
    for (const c of cells) {
      const col = cc(c); if (!col) continue;
      expr.push(c, col); e3.push(c, typeof op === 'number' ? col : mix(col, op.per.has(c) ? op.per.get(c) : op.low)); if (typeof op !== 'number' && op.per.has(c)) opx.push(c, op.per.get(c));
    }
    expr.push('#c9c9c9'); e3.push('#c9c9c9'); opx.push(typeof op === 'number' ? op : op.low);
    const scored = [...cells].filter((c) => cc(c));   // a building whose cell has no score (nor any coarser cell) is not coloured: not drawn
    const flt = scored.length ? ['in', ['get', 'h3_11'], ['literal', scored]] : ['==', 1, 0];
    for (const id of pairs2d()) { m.setFilter(id, flt); m.setPaintProperty(id, 'fill-color', expr.length > 3 ? expr : '#c9c9c9'); m.setPaintProperty(id, 'fill-opacity', typeof op === 'number' || opx.length <= 3 ? (typeof op === 'number' ? op : op.low) : opx); }
    for (const id of pairs3d()) { m.setFilter(id, flt); m.setPaintProperty(id, 'fill-extrusion-color', e3.length > 3 ? e3 : '#c9c9c9'); m.setPaintProperty(id, 'fill-extrusion-opacity', typeof op === 'number' ? op : 1); }   // with an "Opacity by" column the opacity is in the colour (the slider's value is its maximum)   // with an "Opacity by" column the opacity is in the colour (the slider's value is its maximum)
  }
  /* "Opacity by" for the buildings: their tiles carry no census columns, so the value is the one of the cell they stand in (the cells' own table, see opfill.js) */
  function opacityOf(cells) {
    const field = window.__opacityField, base = window.__shapeOpacity == null ? 0.9 : window.__shapeOpacity;
    if (!field || field === 'none' || !window.__opacityOf) return base;
    if (!window.__statsCellValue || !window.h3) return base;
    const per = new Map();
    for (const c of cells) {
      const v = window.__statsCellValue(field, c);
      if (v != null) per.set(c, window.__opacityOf(field, v));
    }
    return per.size ? { base, per, low: window.__opacityOf(field, -Infinity) } : base;   // a cell without a value: the lowest opacity of the mapping
  }
  /* a click on a building: the card of its cell (cell_popup.py, mapcards.js) with one line of the building's own data */
  const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  function buildingLine(q) {
    const has = (v) => v != null && v !== '' && v !== 'null' && v !== 'unknown', out = [], n = (v) => Math.round(v).toLocaleString();
    if (has(q.use_class)) out.push(esc(String(q.use_class).replace(/_/g, ' ')));
    if (+q.height_m > 0) out.push('<span>Height</span> ' + n(q.height_m) + ' m');
    if (+q.floors_above > 0) out.push('<span>Floors</span> ' + n(q.floors_above));
    if (+q.built_area_m2 > 0) out.push('<span>Floor area</span> ' + n(q.built_area_m2) + ' m²');
    return out.join(' · ');
  }
  function dressCard() {   // the line goes under the card's level of service
    const card = window.__areaCard; if (!card || card.building) return;
    window.__areaCard = Object.assign((ctx, opts, help) => {
      const html = card(ctx, opts, help);
      return opts.building ? html.replace('<div class="reach"></div>', '<div style="padding:0 14px 10px;font-size:12px">' + opts.building + '</div><div class="reach"></div>') : html;
    }, { building: true });
  }
  function showBuilding(e) {
    const f = e.features && e.features[0]; if (!f || !window.__openCellPopup) return;
    const top = (window.__mapClickPriorityLayers || []).filter((id) => m.getLayer(id));   // a stop or a line on the building opens its own card
    if ((top.length && m.queryRenderedFeatures(e.point, { layers: top }).length) || (window.__lineAt && window.__lineAt(e.point))) return;
    const q = f.properties || {}, ll = q.h3_11 && window.h3 ? window.h3.cellToLatLng(q.h3_11) : [e.lngLat.lat, e.lngLat.lng];
    dressCard();
    window.__openCellPopup(ll[1], ll[0], { at: e.lngLat, title: 'Building', building: buildingLine(q) });
  }
  function schedule() { clearTimeout(tm); tm = setTimeout(colourBuildings, 200); }
  window.__scoreRepaintBuildings = schedule;
  function refreshBuildings() {
    if (!m.getLayer('bld-2d')) return;
    for (const id of pairs2d()) m.setLayoutProperty(id, 'visibility', building && !on3d ? 'visible' : 'none');
    for (const id of pairs3d()) m.setLayoutProperty(id, 'visibility', building && on3d ? 'visible' : 'none');
    schedule();
  }
  let exag = 1, exagBox = null;   // height exaggeration: 1 = the heights and the terrain at the scale of x and y
  function applyExag() {
    if (on3d && m.getSource('score-dem')) m.setTerrain({ source: 'score-dem', exaggeration: exag });
    for (const id of pairs3d()) m.setPaintProperty(id, 'fill-extrusion-height', ['*', exag, ['to-number', ['coalesce', ['get', 'height_m'], 6], 6]]);
  }
  function exagControl() {
    if (exagBox) return exagBox;
    exagBox = document.createElement('div'); exagBox.id = 'scoreExag'; exagBox.style.cssText = 'margin-top:4px;display:none;';
    exagBox.innerHTML = '<label style="display:block;">Height exaggeration <span style="color:#666;">1x</span><br><input type="range" min="0.5" max="4" step="0.1" value="1" style="width:100%;"></label>';
    const r = exagBox.querySelector('input'), b = exagBox.querySelector('span');
    r.addEventListener('input', () => { exag = +r.value; b.textContent = exag + 'x'; applyExag(); });
    const sel = document.getElementById('basemapSelect'), lab = sel && sel.closest('label'), row = lab && lab.parentNode;   // the right panel, above the basemap
    if (row && row.parentNode) row.parentNode.insertBefore(exagBox, row); else m.getContainer().appendChild(exagBox);
    return exagBox;
  }
  let prevGeom = null;   // the geometry chosen before 3D switched to the buildings
  function chooseGeometry(v) {
    const sel = document.getElementById('baseGroupSelect');
    if (sel) { sel.value = v; sel.dispatchEvent(new Event('change', { bubbles: true })); return; }
    const r = document.querySelector(GROUP + '[value="' + v + '"]'); if (r && !r.checked) { r.checked = true; r.dispatchEvent(new Event('change', { bubbles: true })); }
  }
  function set3d(flag) {
    on3d = flag;
    if (flag && !building && CFG.buildings) { const sel = document.getElementById('baseGroupSelect'); const c = document.querySelector(GROUP + ':checked'); prevGeom = sel ? sel.value : (c && c.value); chooseGeometry('building'); }   // 3D shows the buildings extruded
    else if (!flag && prevGeom) { const p = prevGeom; prevGeom = null; if (building) chooseGeometry(p); }
    if (flag) {
      m.setTerrain({ source: 'score-dem', exaggeration: exag });
      m.jumpTo({ pitch: 60 });   // an instant tilt (an animated one left only the basemap drawn in tests)
    } else {
      m.setTerrain(null);
      m.jumpTo({ pitch: 0 });
    }
    exagControl().style.display = flag ? '' : 'none';
    refreshBuildings();
    const b = document.getElementById('score3dButton'); if (b) { b.style.background = flag ? '#2b6cb0' : 'transparent'; b.style.color = flag ? '#fff' : '#222'; }
  }
  function init() {
    m = window.__mainMap || window.__map; if (!m) return setTimeout(init, 300);
    try { if (m.setMaxPitch) m.setMaxPitch(85); } catch (e) { /* older library: the default 60 degrees */ }   // the tilt can go almost to the horizon
    const go = () => {
      if (m.getSource('buildings')) return;
      m.addSource('buildings', { type: 'vector', tiles: ['pmtiles://' + CFG.buildings + '/buildings.pmtiles/{z}/{x}/{y}'], minzoom: 14, maxzoom: 15 });
      const col = '#c9c9c9';   // replaced by colourBuildings(): one match expression on the cell of the building, not a state per building
      m.addLayer({ id: 'bld-2d', type: 'fill', source: 'buildings', 'source-layer': 'buildings', minzoom: 14, layout: { visibility: 'none' }, paint: { 'fill-color': col, 'fill-opacity': 0.9 } });
      m.addLayer({ id: 'bld-probe', type: 'fill', source: 'buildings', 'source-layer': 'buildings', minzoom: 14, paint: { 'fill-opacity': 0 } });   // finds the buildings on screen, drawn or not (the two drawn layers only hold the ones with a score)
      m.addLayer({ id: 'bld-3d', type: 'fill-extrusion', source: 'buildings', 'source-layer': 'buildings', minzoom: 14, layout: { visibility: 'none' },
                  paint: { 'fill-extrusion-color': col, 'fill-extrusion-height': ['*', exag, ['to-number', ['coalesce', ['get', 'height_m'], 6], 6]], 'fill-extrusion-base': 0, 'fill-extrusion-opacity': 1 } });
      if (CFG.buildingsLo) {   // the footprints grouped in rectangles for the zooms where single buildings are too many
        m.addSource('buildings_lo', { type: 'vector', tiles: ['pmtiles://' + CFG.buildings + '/buildings_lo.pmtiles/{z}/{x}/{y}'], minzoom: 12, maxzoom: 13 });
        m.addLayer({ id: 'bld-lo-2d', type: 'fill', source: 'buildings_lo', 'source-layer': 'buildings_lo', minzoom: 12, maxzoom: 14, layout: { visibility: 'none' }, paint: { 'fill-color': col, 'fill-opacity': 0.9 } });
        m.addLayer({ id: 'bld-lo-probe', type: 'fill', source: 'buildings_lo', 'source-layer': 'buildings_lo', minzoom: 12, maxzoom: 14, paint: { 'fill-opacity': 0 } });
        m.addLayer({ id: 'bld-lo-3d', type: 'fill-extrusion', source: 'buildings_lo', 'source-layer': 'buildings_lo', minzoom: 12, maxzoom: 14, layout: { visibility: 'none' },
                    paint: { 'fill-extrusion-color': col, 'fill-extrusion-height': ['*', exag, ['to-number', ['coalesce', ['get', 'height_m'], 6], 6]], 'fill-extrusion-base': 0, 'fill-extrusion-opacity': 1 } });
      }
      if (window.__opacityTargets) window.__opacityTargets.building = () => { if (building) refreshBuildings(); };   // the slider and "Opacity by" of the page drive this layer too
      for (const id of ['bld-2d', 'bld-3d', 'bld-lo-2d', 'bld-lo-3d']) { m.on('click', id, showBuilding); m.on('mouseenter', id, () => { m.getCanvas().style.cursor = 'pointer'; }); m.on('mouseleave', id, () => { m.getCanvas().style.cursor = ''; }); }
      const tm = CFG.terrainMeta;   // {bounds, minzoom, maxzoom} of the city's own elevation tiles: the page asks for none outside them
      m.addSource('score-dem', Object.assign({ type: 'raster-dem', tiles: [CFG.terrain ? CFG.terrain + '/{z}/{x}/{y}.png?v=' + (CFG.tilesVersion || '') : 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'],
                                              encoding: 'terrarium', tileSize: 256, maxzoom: tm ? tm.maxzoom : 14 }, tm ? { bounds: tm.bounds, minzoom: tm.minzoom } : {}));
      // the radio besides the other geometries
      const census = document.querySelector(GROUP + '[value="census"]') || document.querySelector(GROUP);   // (a city without census geometry has the other radios)
      if (census) {
        const lab = census.closest('label'), nl = document.createElement('label'); nl.style.display = 'none';   // the radio stays hidden and drives the map; the page's dropdown gets the entry
        nl.innerHTML = '<input type="radio" name="__base_group" value="building"> buildings';
        lab.parentNode.insertBefore(nl, lab.nextSibling);
        const addOption = () => {   // the page turns its radios into one dropdown (baseGroupSelect): the new geometry is an option of it
          const sel = document.getElementById('baseGroupSelect');
          if (!sel) return false;
          if (!sel.dataset.scoreBuilding) {   // the page's own handler only knows the radios it was built with: this one drives the buildings radio
            sel.dataset.scoreBuilding = '1';
            sel.addEventListener('change', () => {
              const r = document.querySelector(GROUP + '[value="building"]');
              if (sel.value === 'building' && r && !r.checked) { r.checked = true; r.dispatchEvent(new Event('change', { bubbles: true })); }
            });
          }
          if (![...sel.options].some((o) => o.value === 'building')) { const o = document.createElement('option'); o.value = 'building'; o.textContent = '🏢 buildings'; sel.insertBefore(o, sel.querySelector('option[value="none"]')); }
          return true;
        };
        let tries = 0; const t = setInterval(() => { if (addOption() || ++tries > 400) clearInterval(t); }, 500);
      }
      document.querySelectorAll(GROUP).forEach((el) => el.addEventListener('change', () => setTimeout(() => { const c = document.querySelector(GROUP + ':checked'); setBuilding(!!c && c.value === 'building'); }, 0)));
      if (NATION) window.addEventListener('scoringchange', schedule);
      window.addEventListener('colorbychange', schedule);
      /* finer geometries come in a zoom earlier (census levels) where their tiles do and the stops are gone at street level, where they would hide the cells */
      const levels = (m.getStyle().layers || []).filter((l) => /^census:/.test(l.source || '') && m.getLayer(l.id)), late = new Set();   // the zooms where a level starts and has no tiles before
      levels.forEach((l) => { const z = m.getLayer(l.id).minzoom || 0; if (z && (m.getSource(l.source).minzoom || 0) > z - 1) late.add(z); });
      const earlier = (z) => (z > 0 && z < 24 && !late.has(z) ? z - 1 : z);
      for (const l of (NATION ? [] : m.getStyle().layers || [])) {
        const lay = m.getLayer(l.id); if (!lay) continue;
        if (/^census:/.test(l.source || '')) m.setLayerZoomRange(l.id, earlier(lay.minzoom || 0), earlier(lay.maxzoom || 24));
        else if (/^__stops_/.test(l.id)) m.setLayerZoomRange(l.id, lay.minzoom || 0, 17);
      }
      m.on('zoom', applyLevel); m.on('moveend', schedule); m.on('sourcedata', (e) => { if (e.sourceId === 'buildings' && e.isSourceLoaded) schedule(); });
      const btn = document.createElement('button'); btn.id = 'score3dButton'; btn.type = 'button'; btn.textContent = '3D'; btn.title = '3D view';
      btn.style.cssText = 'display:block;border:0;border-top:1px solid #ddd;border-radius:0;background:transparent;color:#222;cursor:pointer;font:700 11px sans-serif;width:29px;height:29px;padding:0;margin:0;';
      btn.onclick = () => set3d(!on3d);
      // in the group of the zoom buttons and the compass, above the dark-mode button
      const place = () => {
        const grp = document.querySelector('.maplibregl-ctrl-top-left .maplibregl-ctrl-group'); if (!grp) return false;
        if (btn.parentNode !== grp) { const d = document.getElementById('mapDarkBtn'); grp.insertBefore(btn, d && d.parentNode === grp ? d : null); }
        return true;
      };
      let pt = 0; const pti = setInterval(() => { if (place() || ++pt > 40) clearInterval(pti); }, 500); place();
    };
    // the cell scores the buildings are coloured with (about 14 MB) load in the background once the page is idle, not at the first switch to the buildings
    let pl = 0; const slow = (() => { const c = navigator.connection || {}; return c.saveData || /^(slow-2g|2g|3g)$/.test(c.effectiveType || '') || (navigator.hardwareConcurrency || 8) <= 2 || (navigator.deviceMemory || 8) <= 2; })();   // a slow link or a very small device: nothing is loaded before it is asked for
    const pre = setInterval(() => { if (slow || (window.SCORE_CFG && SCORE_CFG.baked)) { clearInterval(pre); return; } if (window.__scoreApi && window.__scoreApi.load) { clearInterval(pre); setTimeout(() => { try { window.__scoreApi.load().then((D) => { if (D) { liveReady = true; schedule(); } }); } catch (e) { /* loaded at the switch */ } }, 3000); } else if (++pl > 60) clearInterval(pre); }, 1000);
    if (m.isStyleLoaded()) go(); else { const t = setInterval(() => { if (m.isStyleLoaded()) { clearInterval(t); go(); } }, 500); }   // (the map's `load` may already have fired)
  }
  init();
})();
