
(function() {
  var startCollapsed = /\/nolegend\/?$/i.test(window.location.pathname);
  window.__legendCycleState = startCollapsed ? 0 : 1;

  function legendContainer() {
    var el = document.getElementById('mapLegend');
    return el ? el.parentElement : null;
  }
  function layerControlContainer() {
    var ref = __PY_0__;
    if (!ref) { window.__layerControlRef = ref = __PY_1__; }
    try { return ref && ref.getContainer ? ref.getContainer() : null; }
    catch (e) { return null; }
  }
  function applyState() {
    var legendEl = legendContainer();
    var lcEl = layerControlContainer();
    var s = window.__legendCycleState;
    if (legendEl) legendEl.style.display = (s >= 1) ? '' : 'none';
    if (lcEl) lcEl.style.display = (s === 2) ? '' : 'none';
  }

  var btn = document.createElement('div');
  btn.id = 'legendToggleBtn';
  btn.title = 'Toggle legend / layers';
  btn.textContent = '\ud83d\uddfa\ufe0f';
  btn.style.cssText = 'position:absolute;top:10px;right:10px;z-index:1001;'
    + 'width:34px;height:34px;line-height:34px;text-align:center;font-size:18px;'
    + 'background:#fff;border-radius:6px;box-shadow:0 1px 4px rgba(0,0,0,0.4);'
    + 'cursor:pointer;user-select:none;transition:transform 0.12s, box-shadow 0.12s;';
  btn.addEventListener('mouseenter', function() { btn.style.transform = 'scale(1.08)'; btn.style.boxShadow = '0 2px 8px rgba(0,0,0,0.4)'; });
  btn.addEventListener('mouseleave', function() { btn.style.transform = ''; btn.style.boxShadow = '0 1px 4px rgba(0,0,0,0.4)'; });
  btn.addEventListener('click', function(e) {
    e.stopPropagation();
    window.__legendCycleState = (window.__legendCycleState + 1) % 4;
    applyState();
  });
  L.DomEvent.disableClickPropagation(btn);
  document.body.appendChild(btn);

  // Applied on load (below) AND once more shortly after, since the native
  // layer control may not exist yet on first pass for maps that set
  // `window.__layerControlRef` inside their own later `load` handler (see
  // the `stops_gdf` branch further down in this function).
  window.addEventListener('load', function() {
    applyState();
    setTimeout(applyState, 300);
  });
})();
