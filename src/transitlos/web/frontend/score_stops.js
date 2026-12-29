/* The stop symbols of the pages: a group of stops is drawn as large as a single stop, every stop layer stays above all the other layers (area bounds, cells, routes) and
 * stands upright facing the viewer when the map is tilted; a click on a group zooms in to where its stops are single ones and opens the popup of the best of them.
 * Redefines layout properties of the layers the page's map code added (transitlos.map js), so the baked pages need no new bake. */
(function () {
  const IDS = ['__stops_hl', '__stops_cluster', '__stops_cluster_count', '__stops_cluster_score', '__stops_mode_icon', '__stops_score_label', '__stops_label', 'mc-stops-i'];
  const SIZE = ['interpolate', ['linear'], ['zoom'], 10, 0.27, 13, 0.31, 16, 0.36];   // the icon size of a stop and of a group: small over a whole city, larger in a street
  let busy = false;

  function fonts(m) {   // the glyphs of the basemap's server: a text layer without a font asks for one it does not serve (404, text drawn locally)
    for (const l of (m.getStyle().layers || [])) {
      if (l.type !== 'symbol' || !l.layout || l.layout['text-field'] == null || l.layout['text-font']) continue;
      try { m.setLayoutProperty(l.id, 'text-font', ['Noto Sans Regular']); } catch (e) { /* layer gone */ }
    }
  }
  function style(m) {
    const set = (id, k, v) => { try { if (m.getLayer(id) && JSON.stringify(m.getLayoutProperty(id, k)) !== JSON.stringify(v)) m.setLayoutProperty(id, k, v); } catch (e) { /* the layer is not ready */ } };
    for (const id of ['__stops_cluster', '__stops_mode_icon']) { set(id, 'icon-size', SIZE); try { if (m.getLayer(id) && m.getPaintProperty(id, 'icon-halo-width') !== 1.2) m.setPaintProperty(id, 'icon-halo-width', 1.2); } catch (e) { /* the layer is not ready */ } }
    set('__stops_cluster_count', 'text-size', 7.5);
    set('__stops_score_label', 'text-size', 8); set('__stops_score_label', 'text-offset', [0, 0.95]);
    set('__stops_cluster_score', 'text-size', 8);
    set('__stops_cluster_score', 'text-offset', [0, 0.95]);
    for (const id of IDS) {
      if (!m.getLayer(id)) continue;
      const t = m.getLayer(id).type;
      if (t === 'symbol') {   // upright facing the viewer, whatever the pitch of the map
        set(id, 'icon-pitch-alignment', 'viewport'); set(id, 'icon-rotation-alignment', 'viewport'); set(id, 'text-pitch-alignment', 'viewport'); set(id, 'text-rotation-alignment', 'viewport');
      }
    }
  }
  function lift(m) {   // the stop layers on top of everything, in their order
    if (busy) return; busy = true;
    try {
      const have = IDS.filter((id) => m.getLayer(id)), all = (m.getStyle().layers || []).map((l) => l.id), tail = all.slice(all.length - have.length);
      if (have.length && tail.join() !== have.join()) have.forEach((id) => m.moveLayer(id));
    } catch (e) { /* style being replaced */ }
    busy = false;
  }
  function open(m, lonlat) {   // the popup of the stop drawn at this place (the page's own click handler of the stop layer)
    const pt = m.project(lonlat);
    m.fire('click', { type: 'click', point: pt, lngLat: m.unproject(pt), originalEvent: { stopPropagation() {}, preventDefault() {} } });
  }
  function onGroup(m, e) {
    const f = m.queryRenderedFeatures(e.point, { layers: ['__stops_cluster'] })[0]; if (!f) return;
    const src = m.getSource('__stops_overlay'), id = f.properties.cluster_id;
    m.stop();
    src.getClusterLeaves(id, 5000, 0).then((leaves) => {
      let best = null; for (const l of leaves) if (!best || (l.properties.stop_score || 0) > (best.properties.stop_score || 0)) best = l;
      const c = (best || f).geometry.coordinates.slice();
      src.getClusterExpansionZoom(id).then((z) => {
        let zoom = Math.min(17.5, Math.max(z, m.getZoom() + 1)), tries = 0;
        const arrive = () => {   // the best stop is a single stop when it is drawn by the stop layer: otherwise one level further in
          m.once('idle', () => {
            const p = m.project(c), hit = m.queryRenderedFeatures([[p.x - 6, p.y - 6], [p.x + 6, p.y + 6]], { layers: ['__stops_mode_icon'] });
            if (!hit.length && tries++ < 4 && zoom < 17.5) { zoom = Math.min(17.5, zoom + 1); m.easeTo({ center: c, zoom, duration: 300 }); arrive(); return; }
            open(m, c);
          });
        };
        m.easeTo({ center: c, zoom, duration: 500 }); arrive();
      }).catch(() => {});
    }).catch(() => {});
  }
  function install() {
    const m = window.__mainMap || window.__map;
    if (!m || !m.getLayer || !m.getLayer('__stops_cluster')) { setTimeout(install, 500); return; }
    style(m); lift(m); fonts(m);
    m.on('idle', () => { style(m); lift(m); fonts(m); });
    m.on('styledata', () => lift(m));
    m.on('click', '__stops_cluster', (e) => onGroup(m, e));
  }
  install();
})();
