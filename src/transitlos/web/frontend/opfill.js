/* The value of a census column at any map cell, for "Opacity by" and "Color by": the tiles of the fine resolutions (10, 11) and the buildings carry no census columns, so it is read from the
   cells' own table (results/popup9, geohierarchy's CellTable: one column of the tiles in view) and set as the feature state `opv`, which the expression reads when the tile has no such property. */
(function () {
  const map = () => window.__mainMap || window.__map;
  const seen = new Map(), index = {};
  function areaOf(f) {
    const S = window.__statsData || {}, cur = window.__currentArea;
    if (cur && S[cur] && S[cur].h3_cell && S[cur][f] !== undefined) return cur;
    return Object.keys(S).find((a) => S[a] && S[a].h3_cell && S[a][f] !== undefined);
  }
  /* res 9 and finer: the res-9 cells; coarser hexagons: their own tables (r<res>/), where the build wrote them */
  const table = (id) => { let r = 9; try { r = window.h3.getResolution(String(id)); } catch (e) {} return window.__cellTable && window.__cellTable(((window.COLUMN_CFG && window.COLUMN_CFG.cells) || window.__popup9Base || 'results/popup9/') + (r < 9 ? 'r' + r + '/' : '')); };
  const asked = new Set();
  /* reads a column for the cells (once); then the listeners of `cellvaluesload` paint again */
  function want(f, ids) {
    const T = table(ids[0]); if (!T) return Promise.resolve(false);
    return T.load(f, ids).then((ok) => { if (ok) window.dispatchEvent(new CustomEvent('cellvaluesload', { detail: f })); return ok; });
  }
  window.__loadCellValues = want;
  let timer = null, lastField = null;
  function apply() {
    const f = window.__opacityField, m = map();
    if (!m || !f || f === 'none' || !window.h3) return;
    if (lastField !== f) { seen.clear(); lastField = f; }
    const layers = (m.getStyle().layers || []).filter((l) => (l.type === 'fill' || l.type === 'circle') && /^(hexagons|circles):h3_/.test(l.id) && (l.layout || {}).visibility !== 'none').map((l) => l.id);
    if (!layers.length) return;
    const bare = m.queryRenderedFeatures({ layers }).filter((ft) => ft.id !== undefined && ft.id !== null && !(ft.properties && ft.properties[f] !== undefined && ft.properties[f] !== null));
    const groups = new Map();   // one table per resolution
    for (const ft of bare) { const T = table(ft.id); if (T) { if (!groups.has(T)) groups.set(T, []); groups.get(T).push(ft); } }
    groups.forEach((fts, T) => T.load(f, fts.map((ft) => String(ft.id))).then(() => {
      if (window.__opacityField !== f) return;
      for (const ft of fts) {
        const id = String(ft.id), v = T.value(f, id); if (v === null || v === undefined) continue;
        const k = ft.source + '\u0001' + id; if (seen.get(k) === v) continue;
        seen.set(k, v); m.setFeatureState({ source: ft.source, sourceLayer: ft.sourceLayer, id: ft.id }, { opv: v });
      }
    }));
  }
  const later = () => { clearTimeout(timer); timer = setTimeout(apply, 350); };
  function start() {
    const m = map(), sel = document.getElementById('opacitySelect');
    if (!m || !sel) { setTimeout(start, 800); return; }
    sel.addEventListener('change', later); m.on('moveend', later); m.on('sourcedata', (e) => { if (e.isSourceLoaded && window.__opacityField && window.__opacityField !== 'none') later(); });
  }
  start();
  /* the value of a column at an H3 cell, or null while its tile is on the way (`cellvaluesload` tells when it is there): the Color by of the score tab reads the cells through it */
  let queue = new Map(), wait = null;
  window.__statsCellValue = function (f, id) {
    id = String(id); const T = table(id); if (!T) return null;
    const v = T.value(f, id); if (v !== undefined) return v;
    const R = T.index ? T.index.chunk_res : 6; let t; try { t = f + '|' + window.h3.cellToParent(id, Math.min(R, window.h3.getResolution(id))); } catch (e) { return null; }
    if (!asked.has(t)) { asked.add(t); if (!queue.has(f)) queue.set(f, []); queue.get(f).push(id); if (!wait) wait = setTimeout(() => { const q = queue; queue = new Map(); wait = null; q.forEach((ids, g) => want(g, ids)); }, 30); }
    return null;
  };
  /* the 2nd and 98th percentile of a stats column: the ends of the colour scale */
  const dom = {};
  window.__statsColumnDomain = function (f) {
    if (dom[f]) return dom[f];
    const a = areaOf(f); if (!a) return null; const col = window.__statsData[a][f]; if (!col) return null;
    const v = Array.from(col).filter((x) => x !== null && x === x && isFinite(x)).sort((x, y) => x - y); if (v.length < 2) return null;
    return (dom[f] = [v[Math.floor(0.02 * (v.length - 1))], v[Math.ceil(0.98 * (v.length - 1))]]);
  };
})();
