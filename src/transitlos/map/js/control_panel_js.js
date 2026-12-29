
window.__opacityField = 'none';
window.__opacityContrast = 0.5;
// Per-shape-type opacity defaults (issue 7, verbatim user request): census
// and hexagons default to 70%, circles to 80% -- circles get their own
// independently-defaulted value even though all three shapes still share
// the single `shapeOpacitySlider` control (only one shape is ever active at
// a time, so the slider just needs to load/store the value for whichever
// shape is currently selected; see the `shapeSelect` change handler below).
window.__shapeOpacityByType = {hexagons: 0.7, circles: 0.8, census: 0.7};
window.__shapeOpacity = 1;
window.__circleField = __PY_0__;
var __leafletMap = __PY_1__;
window.__leafletMapRef = __leafletMap;

// The native layer control (radio buttons for hexagons/circles/census,
// checkboxes for streets/development/stops) is now fully superseded by this
// panel's shape dropdown + overlay checkboxes -- hidden, not removed (see
// this function's docstring for why removal would break other logic).
var __hideLayerControlStyle = document.createElement('style');
__hideLayerControlStyle.textContent = '.leaflet-control-layers { display: none !important; }';
document.head.appendChild(__hideLayerControlStyle);

// "Opacity by <field>" mapping: `norm` is the field's p15-p85-normalized
// [0,1] value (see `_percentile_domain(..., 15, 85)`). The Contrast slider
// (`window.__opacityContrast`, 0..1) sets both the achievable opacity range
// ([1 - 0.95*c, 1]) and a gamma shaping of `norm` (exponent `1 + 2*c`).
// At contrast=0 every feature renders at opacity 1 regardless of its value
// (control effectively off); at contrast=1 low values fall to ~0.05 while
// high values stay fully opaque. The single implementation lives in
// `opacityFromField` (see `_opacity_helper_js`) and is shared verbatim by
// the hexagon, circle AND census layers.

//__FM__controls#0
// The streets overlay is deliberately drawn ABOVE the active shape (see
// `__reorderLayers`), and Leaflet.VectorGrid gives every interactive tile
// canvas `pointer-events: auto`. Those two together meant the streets canvas
// swallowed every click meant for the hexagon/circle/census fill underneath
// it -- whichever canvas is topmost at a pixel receives the DOM click, and a
// canvas that finds no feature there simply discards it rather than passing
// it down to the canvas below. Streets carry no popup worth opening (their
// only property is level_of_service, already shown by the shape popup), so they
// opt out of hit-testing entirely and let clicks through to the shape below.
// Re-applied on `overlayadd` because toggling the checkbox re-attaches a
// fresh container.
// NOTE it has to be set on every TILE canvas, not once on the layer's
// container div: VectorGrid writes `pointerEvents = 'auto'` onto each canvas
// element itself (`L.Canvas.Tile.initialize`), and an explicit value on the
// child beats an inherited `none` from the parent -- setting only the
// container looked right and changed nothing (verified headless: the streets
// canvas was still `elementFromPoint`'s answer). Tiles are created lazily as
// you pan/zoom, so new ones are caught via `tileload` as well.
function __makeStreetsClickThrough() {
  if (!window.__vgLayers) return;
  Object.keys(window.__vgLayers).forEach(function(k) {
    if (k.indexOf('streets:') !== 0) return;
    var lyr = window.__vgLayers[k];
    var tiles = lyr._tiles || {};
    Object.keys(tiles).forEach(function(tk) {
      if (tiles[tk].el && tiles[tk].el.style) tiles[tk].el.style.pointerEvents = 'none';
    });
    if (!lyr.__clickThroughBound) {
      lyr.__clickThroughBound = true;
      lyr.on('tileload', function(e) {
        if (e.tile && e.tile.style) e.tile.style.pointerEvents = 'none';
      });
    }
  });
}

function __reorderLayers() {
  // Streets, then development-opportunity borders (in that order, so development ends
  // up on top of both), always rendered above whichever shape (hexagons/circles/
  // census) is currently active. Switching the active shape (a `baselayerchange`)
  // freshly attaches that shape's canvas to the map, which can otherwise land above
  // the already-attached streets/development canvases -- so this has to re-run on
  // every shape change too, not just when streets/development are toggled.
  if (!window.__vgLayers) return;
  Object.keys(window.__vgLayers).forEach(function(k) {
    if (k.indexOf('streets:') === 0 && window.__vgLayers[k].bringToFront) window.__vgLayers[k].bringToFront();
  });
  Object.keys(window.__vgLayers).forEach(function(k) {
    if (k.indexOf('development:') === 0 && window.__vgLayers[k].bringToFront) window.__vgLayers[k].bringToFront();
  });
}

if (__leafletMap) {
  __leafletMap.on('overlayadd overlayremove baselayerchange', __reorderLayers);
  __leafletMap.on('overlayadd baselayerchange', __makeStreetsClickThrough);
  __leafletMap.on('zoomend', function() {
    // Streets re-render for the zoom-gated visibility cutoff (`street_min_zoom`,
    // see `_edges_style_js`); development borders re-render for their
    // zoom-responsive stroke weight (see `_development_style_js`). Both style
    // functions already read the live zoom off `window.__leafletMapRef`, but
    // VectorGrid only re-invokes a level's style function when that level's
    // canvas is told to `.redraw()` -- it does not re-run styling on its own
    // just because the map zoomed, so without this the already-rendered tile
    // is left showing whatever weight/opacity it was drawn with.
    __redrawMatching(function(k) { return k.indexOf('streets:') === 0 || k.indexOf('development:') === 0; });
    __updateCircleLegend(window.__circleField);
  });
  __leafletMap.on('overlayadd', function(e) {
    if (e.name === 'development') document.getElementById('devLegend').style.display = 'block';
  });
  __leafletMap.on('overlayremove', function(e) {
    if (e.name === 'development') document.getElementById('devLegend').style.display = 'none';
  });
  __leafletMap.on('baselayerchange', function(e) {
    var isCircles = e.name === 'circles';
    document.getElementById('circleFieldRow').style.display = isCircles ? 'block' : 'none';
    document.getElementById('circleLegend').style.display = isCircles ? 'block' : 'none';
  });
}

var __radiusFieldDomains = __PY_2__;
var __opacityFieldDomains = __PY_3__;
var __radiusFieldDomainsByRes = __PY_4__;
var __circleZoomBands = __PY_5__;
//__FM__legend#0
// Assigned onto `window`, not a plain top-level `function` declaration --
// this whole block runs inside its own `window.addEventListener('load',
// function() {...})` closure, and `_stats_panel_js`'s `renderRegression`
// (a completely separate injected `<script>` with its own `load` closure)
// calls this same helper. A closure-local `function __fmtLegendNum(){}`
// is invisible outside its own closure, throwing "__fmtLegendNum is not
// defined" the moment `renderRegression` reached its axis-tick-label code
// -- silently aborting *after* `regSummary`'s R^2 text was already set but
// before the SVG plot ever rendered (exactly the "shows R^2, no graph" bug,
// found 2026-08-12 via headless-browser reproduction). `window` is shared
// across every closure, so this makes the helper reachable from any of
// this page's independently-injected scripts.
// 2026-09-06, explicit user request ("numbers with k or M to try avoiding
// numbers with more than 3 significant digits. No decimals if some of the
// legend values are above 100"): `refAbs` is the largest magnitude among a
// legend's related values (e.g. a circle-size legend's min/mid/max shown
// together) -- when given and >= 100, EVERY value in that group drops
// decimals for a consistent look, even a small one that would otherwise
// still show a decimal (a legend reading "0.5 / 50 / 12k" mixes precision
// levels the moment any sibling value is large). Single-value call sites
// (regression axis ticks, etc.) omit `refAbs`, keeping this function's
// original per-value behavior for them.
//__FM__legend#1
//__FM__controls#1
// --- Overlay checkboxes (streets/development/stops), driven the same way --
var __streetsVar = __PY_8__;
document.getElementById('streetsCheckbox').addEventListener('change', function(e) {
  if (!__leafletMap || !__streetsVar || !window[__streetsVar]) return;
  if (e.target.checked) __leafletMap.addLayer(window[__streetsVar]);
  else __leafletMap.removeLayer(window[__streetsVar]);
});

var __developmentVar = __PY_9__;
document.getElementById('developmentCheckbox').addEventListener('change', function(e) {
  if (!__leafletMap || !__developmentVar || !window[__developmentVar]) return;
  if (e.target.checked) __leafletMap.addLayer(window[__developmentVar]);
  else __leafletMap.removeLayer(window[__developmentVar]);
});

document.getElementById('stopsCheckbox').addEventListener('change', function(e) {
  if (!__leafletMap || !window.__stopsClusterLayer) return;
  if (e.target.checked) __leafletMap.addLayer(window.__stopsClusterLayer);
  else __leafletMap.removeLayer(window.__stopsClusterLayer);
});

// --- Master "Show routes" checkbox (whole transit-lines overlay) ----------
// Independent of the per-mode bus/tram/rail checkboxes just below: this
// gates `window.__routesMasterVisible`, which `__updateRouteLayers` ANDs in
// alongside the per-mode flag and zoom threshold, so toggling it off/on
// never disturbs which individual modes are checked.
document.getElementById('showRoutesCheckbox').addEventListener('change', function(e) {
  window.__routesMasterVisible = e.target.checked;
  if (window.__updateRouteLayers) window.__updateRouteLayers();
});

// --- Transit-line mode checkboxes (bus/tram/rail) -------------------------
// These only record *intent*; actual visibility is the AND of this flag and
// the mode's own zoom threshold, which is why both this handler and the
// map's `zoomend` go through the same `window.__updateRouteLayers`
// (published by `_routes_layer_block` -- a separate `load` closure, hence
// the `window.` indirection).
[['busLinesCheckbox', 'bus'], ['tramLinesCheckbox', 'tram'], ['railLinesCheckbox', 'rail']].forEach(function(pair) {
  var el = document.getElementById(pair[0]);
  if (!el) return;
  el.addEventListener('change', function(e) {
    if (!window.__routeModeVisible) return;
    window.__routeModeVisible[pair[1]] = e.target.checked;
    if (window.__updateRouteLayers) window.__updateRouteLayers();
    // The same flag gates the stop markers, their popup route badges and the
    // on-map route annotations (see `_stops_layer_block`'s `stopIsVisible`).
    if (window.__updateStopVisibility) window.__updateStopVisibility();
    else if (window.__updateStopAnnotations) window.__updateStopAnnotations();
  });
});

// --- On-map stop annotations (stop names / route badges) ------------------
[['stopNamesCheckbox', 'names'], ['stopRoutesCheckbox', 'routes']].forEach(function(pair) {
  var el = document.getElementById(pair[0]);
  if (!el) return;
  el.addEventListener('change', function(e) {
    if (!window.__stopAnnoOpts) return;
    window.__stopAnnoOpts[pair[1]] = e.target.checked;
    if (window.__updateStopAnnotations) window.__updateStopAnnotations();
  });
});

//__FM__controls#2
