/* A nation-wide map: the contours of the metropolitan areas (solid) and of the UN urban cores (dotted), on one chip of the control panel. File: stats_chunks/un_areas.geojson (transitlos.country.outlines). */
(function () {
  'use strict';
  const url = window.NATION_CFG && NATION_CFG.unAreas; if (!url) return;
  const map = () => window.__mainMap || window.__map, IDS = ['un-metro-halo', 'un-metro', 'un-core-halo', 'un-core']; let on = false;
  function layers(m) {
    if (m.getSource('un-areas')) return; const z = (a, b, c) => ['interpolate', ['linear'], ['zoom'], 5, a, 9, b, 13, c], all = m.getStyle().layers, before = (all.find((l) => /^__stops|^stops|^__route/.test(l.id)) || {}).id;
    m.addSource('un-areas', { type: 'geojson', data: url }); const kind = (k) => ['==', ['get', 'kind'], k], line = { 'line-cap': 'round', 'line-join': 'round' };
    [['un-metro-halo', 'metro', { 'line-color': '#fff', 'line-opacity': 0.8, 'line-width': z(2.4, 4, 5.5) }], ['un-metro', 'metro', { 'line-color': '#1f2937', 'line-width': z(1, 1.8, 2.6) }],
      ['un-core-halo', 'core', { 'line-color': '#fff', 'line-opacity': 0.8, 'line-width': z(2.6, 4.6, 6) }], ['un-core', 'core', { 'line-color': '#000', 'line-width': z(1.5, 2.6, 3.6), 'line-dasharray': [0.01, 1.9] }]]
      .forEach(([id, k, paint]) => m.addLayer({ id, type: 'line', source: 'un-areas', filter: kind(k), layout: line, paint }, before));
  }
  function show() { const m = map(); if (!m || !m.isStyleLoaded || (!m.isStyleLoaded() && !m.getSource('un-areas'))) return setTimeout(show, 250); if (on) layers(m); IDS.forEach((id) => { if (m.getLayer(id)) m.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none'); }); }
  function chip() {
    const box = document.getElementById('layer-switcher'), d = box && box.querySelector('details'), last = d && d.closest('.pnl-b'); if (!last || document.getElementById('ovUnAreasCheckbox')) return !!last;
    const b = document.createElement('div'); b.className = 'pnl-b'; const sw = (t, dot) => '<span style="display:inline-flex;align-items:center;gap:6px;margin-right:12px;"><i style="width:22px;border-top:' + (dot ? '3px dotted #000' : '2px solid #1f2937') + ';"></i><span>' + t + '</span></span>';
    b.innerHTML = '<div class="pnl-chips"><label><input type="checkbox" id="ovUnAreasCheckbox" autocomplete="off"><span>Metro areas</span></label></div><div class="pnl-l" style="display:none;">' + sw('Metro area') + sw('UN urban core', 1) + '</div>';
    last.parentNode.insertBefore(b, last); b.querySelector('input').addEventListener('change', (e) => { on = e.target.checked; b.lastChild.style.display = on ? '' : 'none'; show(); }); return true;
  }
  if (!chip()) window.addEventListener('panelready', chip);
})();
