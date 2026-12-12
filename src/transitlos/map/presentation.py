"""Presentation mode of a MapLibre page, driven by URL parameters (and a "copy presentation link" button in the normal view).

    ?present=1                 presentation mode: bigger legend, layer controls folded away, the statistics panel open with its dropdown boxes hidden
    ps=<state>                 the whole state of the page (every layer-panel and statistics-panel control, the stats tab, dark / 3D, the camera): made by the "copy presentation link" button
    shape=circles|hexagons|census|none   base layer           badges=1   route badges per stop (+stops)
    z=<zoom> lat=<lat> lng=<lng>         camera               circle=<column>   circle size column
    tab=placerank|ranking|distribution|potential|correlation|discretization|metadata   opens the stats panel on that tab (``census`` is the correlation tab, ``regression`` the potential tab)
    col=<column>               column of the opened tab (Distribute by / regression field)
    opacity=<column> alpha=<0..1>        opacity-by column and the flat shape opacity
    state=<name>               scope (US / Spain pages, handled by the scope panel)
Every parameter works without `present=1` too (a shareable view); `present=1` only changes the chrome.
"""

PRESENTATION_JS = r"""
(function() {
  var P = new URLSearchParams(location.search);
  var present = P.get('present') === '1' || P.get('present') === 'true';
  var wasCollapsed = null, ctlHiddenByUs = false;
  var DROPDOWNS = '#statsPanel select,#statsPanel .compareWithWrap,#statsPanel label:has(> select),#statsAreaBtnRow,#distScenarioWrap,#potScenarioWrap,#corScenarioWrap,' +
    '#distAreaWrap,#potAreaWrap,#corAreaWrap,[id$=ComparePopover],#extCensusRow,#distAggSelect';
  var st = document.createElement('style');
  st.textContent =
    'body.presentation #downloadButton,body.presentation #routeEditToggleBtn,body.presentation #route-toolbar,body.presentation #top-center-bar,body.presentation #editSummaryBar,' +
    'body.presentation #addressSearch,body.presentation #circleLegend,body.presentation #opacityLegend,body.presentation #devLegend,body.presentation #distAggSelect,' +
    'body.presentation #copyPresentationLink{display:none!important}' +
    'body.presentation #layer-switcher{padding:10px 14px;zoom:1.35}body.presentation #legend-slot{display:block!important}' +
    'body.presentation #statsPanel{zoom:1.2;width:min(600px,48vw)!important;height:calc(80vh/1.2)!important;font-size:13px}' +
    'body.presentation #statsPanel *{scrollbar-width:none}body.presentation{overflow:hidden}' +
    'body.presentation #corBars > div:nth-child(n+6){display:none!important}' +
    '#statsPanel.ctlHidden select,#statsPanel.ctlHidden .compareWithWrap,#statsPanel.ctlHidden label:has(> select),#statsPanel.ctlHidden #statsAreaBtnRow,#statsPanel.ctlHidden #distScenarioWrap,' +
    '#statsPanel.ctlHidden #potScenarioWrap,#statsPanel.ctlHidden #corScenarioWrap,#statsPanel.ctlHidden #distAreaWrap,#statsPanel.ctlHidden #potAreaWrap,#statsPanel.ctlHidden #corAreaWrap,' +
    '#statsPanel.ctlHidden [id$=ComparePopover],#statsPanel.ctlHidden #extCensusRow,#statsPanel.ctlHidden #distAggSelect,#statsPanel.ctlHidden .__csel-wrap,#statsPanel.ctlHidden label:has(.__csel-wrap){display:none!important}' +
    '#statsCtlToggle{position:absolute;top:4px;right:34px;z-index:6;border:1px solid #ccc;background:#f4f4f4;border-radius:3px;font:11px sans-serif;padding:1px 6px;cursor:pointer}' +
    '.presBtn{display:block;border:0;border-top:1px solid #ddd;border-radius:0;background:transparent;width:29px;height:29px;margin:0;padding:0;font-size:15px;line-height:29px;text-align:center;cursor:pointer}' +
    '.presBtn.on{background:#dbe8ff}';
  document.head.appendChild(st);

  function until(test, fn, tries) {
    var n = 0, t = setInterval(function() {
      var r = null; try { r = test(); } catch (e) {}
      if (r) { clearInterval(t); try { fn(r); } catch (e) { console.warn('presentation', e); } }
      else if (++n > (tries || 60)) clearInterval(t);
    }, 400);
  }
  function setSel(id, v) {
    var s = document.getElementById(id); if (!s) return false;
    if (!Array.prototype.some.call(s.options, function(o) { return o.value === v; })) return false;
    s.value = v; s.dispatchEvent(new Event('change', {bubbles: true})); return true;
  }
  var $ = function(id) { return document.getElementById(id); };

  /* ---- presentation mode on / off ---- */
  function setPresent(on) {
    document.body.classList.toggle('presentation', on);
    var b = $('presentationBtn'); if (b) b.classList.toggle('on', on);
    var body = $('layer-switcher-body');
    if (on) {   // the legend stays (bigger), the layer controls fold away, the statistics panel opens with its dropdown boxes hidden
      if (body && !body.classList.contains('collapsed')) {
        if (window.__layerPanel && $('layer-controls-toggle')) window.__layerPanel('controls');
        if (!body.classList.contains('collapsed')) body.classList.add('collapsed');   // the arrows are not there yet: fold the controls directly
        wasCollapsed = false;
      }
      var panel = $('statsPanel');
      if (panel && panel.style.display === 'none' && $('statsButton')) $('statsButton').click();
      if (panel && !ctlHiddenByUs && !(window.__presentState && window.__presentState.ctlHidden === false)) { panel.classList.add('ctlHidden'); ctlHiddenByUs = true; }
    } else {
      if (body && wasCollapsed === false && body.classList.contains('collapsed')) {
        if (window.__layerPanel && $('layer-controls-toggle')) window.__layerPanel('controls'); else body.classList.remove('collapsed');
        wasCollapsed = null;
      }
      var p2 = $('statsPanel'); if (p2 && ctlHiddenByUs) { p2.classList.remove('ctlHidden'); ctlHiddenByUs = false; }
    }
    if (window.__mainMap) setTimeout(function() { window.__mainMap.resize(); }, 120);
  }
  window.__setPresentation = setPresent;

  /* ---- the state of the page: every control of the layer panel and of the statistics panel, the tab, the camera ---- */
  var CONTROLS = '#layer-switcher-body select,#layer-switcher-body input,#statsPanel select,#statsPanel input,#scopeBar select,#scopeBar input';
  function captureControls() {
    var ctl = {}, radio = {};
    document.querySelectorAll(CONTROLS).forEach(function(e) {
      var t = (e.type || '').toLowerCase();
      if (t === 'text' || t === 'search' || t === 'button' || t === 'file' || t === 'color') return;
      if (t === 'radio') { if (e.checked && e.name) radio[e.name] = e.value; return; }
      if (!e.id) return;
      ctl[e.id] = (t === 'checkbox') ? !!e.checked : e.value;
    });
    return {ctl: ctl, radio: radio};
  }
  function currentState() {
    var s = captureControls(), m = window.__mainMap, sp = $('statsPanel'), tb = sp && sp.querySelector('.statsTabBtn.active');
    s.v = 1;
    if (m) { var c = m.getCenter(); s.cam = [+c.lng.toFixed(5), +c.lat.toFixed(5), +m.getZoom().toFixed(2), +m.getPitch().toFixed(1), +m.getBearing().toFixed(1)]; }
    s.dark = document.documentElement.classList.contains('mapdark');
    var d3 = $('flex3dButton'); if (d3) s.d3 = d3.classList.contains('active') || d3.getAttribute('aria-pressed') === 'true';
    s.stats = !!(sp && sp.style.display !== 'none');
    if (tb) s.tab = tb.getAttribute('data-tab');
    if (document.body.classList.contains('presentation')) s.ctlHidden = !!(sp && sp.classList.contains('ctlHidden'));   // made in the normal view: the presentation default (dropdowns hidden) applies
    return s;
  }
  var enc = function(o) { return btoa(unescape(encodeURIComponent(JSON.stringify(o)))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); };
  var dec = function(t) { t = t.replace(/-/g, '+').replace(/_/g, '/'); while (t.length % 4) t += '='; return JSON.parse(decodeURIComponent(escape(atob(t)))); };
  function currentLink() {
    var u = new URL(location.href), q = u.searchParams;
    ['shape', 'badges', 'z', 'lat', 'lng', 'circle', 'opacity', 'alpha', 'tab', 'col'].forEach(function(k) { q.delete(k); });   // the full state below replaces the single parameters
    q.set('present', '1'); q.set('ps', enc(currentState()));
    return u.toString();
  }
  window.__presentationLink = currentLink;

  function applyState(s) {
    var n = 0;
    var radios = s.radio || {};
    Object.keys(radios).forEach(function(name) {
      var r = document.querySelector('input[type=radio][name="' + name + '"][value="' + radios[name] + '"]'); if (r && !r.checked) { r.click(); n++; }
    });
    var ctl = s.ctl || {};
    Object.keys(ctl).forEach(function(id) {
      var e = $(id); if (!e) return;
      var t = (e.type || '').toLowerCase(), v = ctl[id];
      if (t === 'checkbox') { if (e.checked !== v) { e.click(); n++; } }
      else if (e.value !== String(v)) {
        if (e.tagName === 'SELECT' && !Array.prototype.some.call(e.options, function(o) { return o.value === String(v); })) return;   // not there yet: a later pass
        e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); n++;
      }
    });
    if (s.dark !== undefined && s.dark !== document.documentElement.classList.contains('mapdark') && $('mapDarkBtn')) { $('mapDarkBtn').click(); n++; }
    if (s.d3 !== undefined && $('flex3dButton') && s.d3 !== ($('flex3dButton').classList.contains('active'))) { $('flex3dButton').click(); n++; }
    var sp = $('statsPanel');
    if (s.stats && sp && sp.style.display === 'none' && $('statsButton')) { $('statsButton').click(); n++; }
    if (s.tab) { var b = sp && sp.querySelector('.statsTabBtn[data-tab="' + s.tab + '"]'); if (b && !b.classList.contains('active')) { b.click(); n++; } }
    if (sp && s.ctlHidden !== undefined) sp.classList.toggle('ctlHidden', !!s.ctlHidden);
    return n;
  }
  function restore(s) {
    window.__presentState = s;
    var passes = [1500, 3500, 7000, 12000], i = 0;
    var run = function() {
      applyState(s);
      if (s.cam && window.__mainMap) window.__mainMap.jumpTo({center: [s.cam[0], s.cam[1]], zoom: s.cam[2], pitch: s.cam[3] || 0, bearing: s.cam[4] || 0});
      if (++i < passes.length) setTimeout(run, passes[i] - passes[i - 1]); else if (present) setPresent(true);
    };
    setTimeout(run, passes[0]);
  }

  /* ---- legacy single parameters (kept for older links): shape, badges, z/lat/lng, circle, opacity, alpha, tab, col, state ---- */
  var shape = P.get('shape');
  if (shape) until(function() { return document.querySelector('input[name=__base_group][value="' + shape + '"]'); }, function(r) { r.click(); });
  if (P.get('badges') === '1') until(function() { return $('ovStopRouteBadgesCheckbox'); }, function(c) { var s = $('ovStopsCheckbox'); if (s && !s.checked) s.click(); if (!c.checked) c.click(); });
  if (P.get('z') || P.get('lat') || P.get('lng')) until(function() { return window.__mainMap; }, function(m) {
    var c = m.getCenter(), o = {center: [parseFloat(P.get('lng') || c.lng), parseFloat(P.get('lat') || c.lat)]};
    if (P.get('z')) o.zoom = parseFloat(P.get('z'));
    m.jumpTo(o); setTimeout(function() { m.jumpTo(o); }, 3500); setTimeout(function() { m.jumpTo(o); }, 7000);
  });
  if (P.get('circle')) until(function() { return $('circleFieldSelect'); }, function() { setSel('circleFieldSelect', P.get('circle')); });
  if (P.get('opacity')) until(function() { return $('opacitySelect'); }, function() { setSel('opacitySelect', P.get('opacity')); });
  if (P.get('alpha') != null && P.get('alpha') !== '') until(function() { return $('shapeOpacitySlider'); }, function(sl) { sl.value = Math.round(parseFloat(P.get('alpha')) * 100); sl.dispatchEvent(new Event('input', {bubbles: true})); });
  var tab = P.get('tab'); if (tab === 'census') tab = 'correlation'; if (tab === 'regression') tab = 'potential';
  if (tab) until(function() { return document.querySelector('#statsPanel .statsTabBtn[data-tab="' + tab + '"]'); }, function(b) {
    if ($('statsPanel').style.display === 'none') $('statsButton').click();
    b.click(); var col = P.get('col'); if (col && tab === 'distribution') setTimeout(function() { setSel('distMainSelect', col); }, 600);
  }, 90);

  /* ---- the buttons: presentation mode, copy the link, hide the dropdown boxes of the statistics panel ---- */
  function copy(text, btn, done) {
    var ok = function() { var o = btn.textContent; btn.textContent = '✓'; setTimeout(function() { btn.textContent = o; }, 1500); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(ok, function() { window.prompt('Presentation link', text); });
    else window.prompt('Presentation link', text);
  }
  until(function() { return document.querySelector('.maplibregl-ctrl-top-left .maplibregl-ctrl-group'); }, function(g) {
    if (!$('presentationBtn')) {
      var b = document.createElement('button'); b.id = 'presentationBtn'; b.type = 'button'; b.className = 'presBtn'; b.textContent = '▶'; b.title = 'Presentation mode';
      b.addEventListener('click', function() { setPresent(!document.body.classList.contains('presentation')); });
      g.appendChild(b);
      var l = document.createElement('button'); l.id = 'copyPresentationLink'; l.type = 'button'; l.className = 'presBtn'; l.textContent = '🔗';
      l.title = 'Copy presentation link: this map as it is now, in presentation mode';
      l.addEventListener('click', function() { copy(currentLink(), l); });
      g.appendChild(l);
    }
  }, 120);
  until(function() { return $('statsPanel'); }, function(sp) {
    if ($('statsCtlToggle')) return;
    var t = document.createElement('button'); t.id = 'statsCtlToggle'; t.type = 'button'; t.textContent = '⇕'; t.title = 'Hide / show all the dropdown boxes of the statistics panel';
    t.addEventListener('click', function() { sp.classList.toggle('ctlHidden'); ctlHiddenByUs = false; });
    sp.appendChild(t);
  }, 120);

  var ps = P.get('ps');
  if (ps) { try { restore(dec(ps)); } catch (e) { console.warn('presentation state', e); if (present) setPresent(true); } }
  else if (present) until(function() { return $('layer-switcher-body') && $('statsPanel'); }, function() { setPresent(true); });
  if (present) document.body.classList.add('presentation');
})();
"""


def presentation_script() -> str:
    """The presentation-mode script of the maps.

    Returns:
        ``<script>`` block.
    """
    return "<script>" + PRESENTATION_JS + "</script>\n"
