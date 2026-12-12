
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

function __redrawMatching(pred) {
  if (!window.__vgLayers) return;
  Object.keys(window.__vgLayers).forEach(function(k) {
    if (pred(k) && window.__vgLayers[k].redraw) window.__vgLayers[k].redraw();
  });
}
function __redrawAll() { __redrawMatching(function() { return true; }); }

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
// Picks the resolution whose zoom band contains `z`, for legend text that
// tracks whichever resolution is actually being displayed at the current
// zoom. Falls back to the finest (highest-numbered) resolution if `z` is
// past every band's upper end (shouldn't happen -- bands partition the
// whole [0,25] range -- but keeps this defensive rather than returning
// undefined).
function __resForZoom(z) {
  var best = null;
  Object.keys(__circleZoomBands).forEach(function(resKey) {
    var band = __circleZoomBands[resKey];
    if (z >= band[0] && z <= band[1]) best = resKey;
  });
  if (best != null) return best;
  var keys = Object.keys(__circleZoomBands).map(Number);
  if (!keys.length) return null;
  // 2026-09-06 bug fix (live report -- circle legend showing a tiny max
  // value like "10" at very low zoom, when the huge res-5 circles actually
  // on screen hold thousands of people): `z` past every band means EITHER
  // zoomed in further than the finest resolution's band (rare, should keep
  // showing the finest res) OR zoomed OUT further than the coarsest
  // resolution's band lower bound (the common case at low zoom -- H3
  // resolution numbers increase with granularity, so the coarsest
  // resolution is the LOWEST key, not the highest). Picking `Math.max`
  // unconditionally always answered "finest resolution", so a low-zoom
  // legend was reading the finest resolution's tiny per-cell domain
  // instead of the coarse resolution's actual (huge) one.
  var minKey = Math.min.apply(null, keys), maxKey = Math.max.apply(null, keys);
  var belowAll = z < __circleZoomBands[String(minKey)][0];
  return String(belowAll ? minKey : maxKey);
}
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
window.__fmtLegendNum = function(v, refAbs) {
  if (v == null || isNaN(v)) return '';
  var abs = Math.abs(v);
  if (abs === 0) return '0';
  var ref = (refAbs != null && isFinite(refAbs)) ? Math.abs(refAbs) : abs;
  var noDecimals = ref >= 100;
  // >=4-digit values get a k/M suffix instead of a long run of digits (e.g.
  // 12345 -> "12.3k", not "12,345") -- chosen from the VALUE's own
  // magnitude, not the group's, so a small sibling in a mixed-magnitude
  // legend (e.g. min=50 next to max=10050) still reads "50", not a
  // group-scale "0k". Only the decimals-or-not policy above is shared
  // across the group.
  // Bug fix: the tier decision must use the magnitude AFTER whatever
  // rounding will actually be displayed, not the raw value -- e.g. 999.6
  // with `noDecimals` true previously read `abs >= 1e3` as false (raw
  // 999.6 < 1000), fell through to the no-suffix path, and
  // `Math.round(999.6)` then printed "1,000" with no "k" at all, even
  // though every neighboring 4-digit value in the same legend got one.
  var tierAbs = noDecimals ? Math.round(abs) : abs;
  var scale = 1, suffix = '';
  if (tierAbs >= 1e6) { scale = 1e6; suffix = 'M'; }
  else if (tierAbs >= 1e3) { scale = 1e3; suffix = 'k'; }
  if (scale > 1) {
    var scaled = v / scale;
    if (noDecimals) {
      var rounded = Math.round(scaled);
      // A k-value that rounds up to a full 1000 belongs in the next
      // suffix tier (e.g. 999,999 -> "1M", not the confusing "1,000k").
      if (suffix === 'k' && Math.abs(rounded) >= 1000) return Math.round(v / 1e6) + 'M';
      return rounded.toLocaleString() + suffix;
    }
    // 3 significant figures: 2 decimals under 10, 1 decimal under 100, none above.
    var scaledAbs = Math.abs(scaled);
    var dec = scaledAbs >= 100 ? 0 : (scaledAbs >= 10 ? 1 : 2);
    var s = scaled.toFixed(dec);
    if (dec > 0) s = s.replace(/0+$/, '').replace(/\.$/, '');
    return s + suffix;
  }
  if (noDecimals) return Math.round(v).toLocaleString();
  if (abs >= 1) {
    // 1 decimal place, unless that rounds to a whole number (or the field is
    // already an integer) -- then show no decimal at all.
    var rounded1 = Math.round(v * 10) / 10;
    if (Math.abs(rounded1 - Math.round(rounded1)) < 1e-9) return Math.round(rounded1).toLocaleString();
    return rounded1.toFixed(1);
  }
  // abs < 1: a flat 1-decimal-place rule rounds anything under 0.05 to "0"
  // -- real bug found 2026-08-12, e.g. pop_density's true per-cell domain
  // sits in the 1e-6..1e-2 range, so its legend always read "0/0/0" no
  // matter the actual (correctly computed) min/mid/max. Scale the decimal
  // count to the value's own magnitude instead, keeping ~3 significant
  // figures at any scale, then trim trailing zeros.
  var decimals = Math.min(2, Math.max(1, 2 - Math.floor(Math.log10(abs))));
  var s = v.toFixed(decimals);
  s = s.replace(/0+$/, '').replace(/\.$/, '');
  return s === '' || s === '-' ? '0' : s;
};

function __updateCircleLegend(field) {
  // Item 1: mirror the opacity legend's unit-label treatment -- prefer the
  // circle-size <select>'s own selected <option> text (which already carries
  // the field's unit suffix via `field_label`/`field_unit_suffix`) over the
  // bare field name, falling back to the bare name if the select/option
  // can't be found for some reason.
  var circleSelect = document.getElementById('circleFieldSelect');
  var circleLabel = field || '';
  if (circleSelect) {
    for (var oi = 0; oi < circleSelect.options.length; oi++) {
      if (circleSelect.options[oi].value === field) { circleLabel = circleSelect.options[oi].textContent; break; }
    }
  }
  document.getElementById('circleLegendField').textContent = circleLabel;
  var domains = __radiusFieldDomains;
  // Bug fix (live user report): `window.__leafletMapRef` only exists on
  // the Folium renderer -- on MapLibre (`window.__mainMap`) this whole
  // branch was always skipped, so the legend stayed frozen at the FINEST
  // resolution's tiny per-cell domain no matter how far zoomed out, while
  // the circles themselves correctly grew (real per-resolution radius
  // expressions, computed separately server-side) -- exactly "circles get
  // bigger at low zoom but the legend numbers don't track them."
  var __zoomMapRef = window.__leafletMapRef || window.__mainMap;
  if (__zoomMapRef && Object.keys(__radiusFieldDomainsByRes).length) {
    var res = __resForZoom(__zoomMapRef.getZoom());
    if (res != null && __radiusFieldDomainsByRes[res]) domains = __radiusFieldDomainsByRes[res];
  }
  // The legend circles use the map's own radius function (the page's `__circleRadiusPx` and `__radiusRangeAt`, the ones that draw the circles): at the zoom on screen, for the field's domain
  // of the resolution drawn, times the "Circle size" slider. Three sizes: 4 %, 25 % and 100 % of the domain's top value; the circle is exactly as large as the same value on the map.
  var __zr = window.__leafletMapRef || window.__mainMap, __z = __zr ? __zr.getZoom() : 10;
  var __d = domains && field ? domains[field] : null, __d1 = (__d && __d[1] > 0) ? __d[1] : null, __vals = null;
  if (__d1 && typeof __circleRadiusPx === 'function' && typeof __radiusRangeAt === 'function' && (window.__circleLayerIds || []).length) {
    var __rs = __resForZoom(__z), __rid = null;
    (window.__circleLayerIds || []).forEach(function(id) { var m = /h3_(\d+)/.exec(id); if (m && m[1] === String(__rs)) __rid = id; });
    var __rr = __radiusRangeAt(__rid || window.__circleLayerIds[0], __z);
    __vals = [0.04, 0.25, 1].map(function(sh) { return sh * __d1; });
    ['circleLegendC1', 'circleLegendC2', 'circleLegendC3'].forEach(function(id, i) {
      var e = document.getElementById(id); if (!e) return;
      var d2 = 2 * __circleRadiusPx(__vals[i], __d1, __rr[1], __rr[0]);
      e.style.width = d2.toFixed(1) + 'px'; e.style.height = d2.toFixed(1) + 'px';
    });
  }
  if (!__vals) {   // no circle layers (Folium): the old three classes of an absolute scale
    var __legR = [3, 9, 15];
    __vals = __legR.map(function(r) { return Math.pow(10, (r - 2.5) / 3); });
  }
  __vals = __vals.map(function(v) { return Math.max(1, v); });   // a circle never stands for less than 1
  var refAbs = Math.max.apply(null, __vals);
  document.getElementById('circleLegendMin').textContent = __fmtLegendNum(__vals[0], refAbs);
  document.getElementById('circleLegendMid').textContent = __fmtLegendNum(__vals[1], refAbs);
  document.getElementById('circleLegendMax').textContent = __fmtLegendNum(__vals[2], refAbs);
}

document.getElementById('circleFieldSelect').addEventListener('change', function(e) {
  window.__circleField = e.target.value;
  __updateCircleLegend(e.target.value);
  __redrawMatching(function(k) { return k.indexOf('circles:') === 0; });
});
__updateCircleLegend(window.__circleField);
// Bug fix (live user report, same root cause as the `__leafletMapRef` fix
// in `__updateCircleLegend` above): the ONLY place that re-called this
// function on zoom was inside `if (__leafletMap) {...}`, Folium-only --
// on MapLibre nothing ever refreshed the legend after the initial call
// above, so even with the correct per-resolution domain lookup it would
// stay frozen at whatever resolution was active on page load.
if (window.__mainMap && typeof window.__mainMap.on === 'function') {
  window.__mainMap.on('zoomend', function() { __updateCircleLegend(window.__circleField); });
}

document.getElementById('opacitySelect').addEventListener('change', function(e) {
  window.__opacityField = e.target.value;
  var legend = document.getElementById('opacityLegend');
  if (e.target.value === 'none') {
    legend.style.display = 'none';
  } else {
    legend.style.display = 'block';
    // Item 11: the dropdown's own <option> text already carries the field's
    // unit suffix (see `field_label`/`field_unit_suffix`) -- reuse it here
    // instead of the bare field name so the legend shows units too.
    var selOpt = e.target.options[e.target.selectedIndex];
    document.getElementById('opacityLegendField').textContent = selOpt ? selOpt.textContent : e.target.value;
    var d = __opacityFieldDomains[e.target.value];
    document.getElementById('opacityLegendMin').textContent = d ? __fmtLegendNum(d[0]) : '';
    document.getElementById('opacityLegendMax').textContent = d ? __fmtLegendNum(d[1]) : '';
  }
  __redrawAll();
});

document.getElementById('opacityContrastSlider').addEventListener('input', function(e) {
  var pct = parseInt(e.target.value, 10);
  window.__opacityContrast = pct / 100;
  document.getElementById('opacityContrastValue').textContent = pct + '%';
  if (window.__opacityField && window.__opacityField !== 'none') { __redrawAll(); }
});
document.getElementById('opacityContrastValue').textContent = '50%';

// Shared opacity slider for whichever shape (hexagons/circles/census) is
// currently active -- on top of, not instead of, the data-driven "Opacity
// by" field above (that one maps a field's value to opacity; this one is a
// simple global boost/fade).
document.getElementById('shapeOpacitySlider').addEventListener('input', function(e) {
  var pct = parseInt(e.target.value, 10);
  window.__shapeOpacity = pct / 100;
  // Remember this value against whichever shape is active, so switching
  // shapes and switching back restores what the user set, rather than
  // reverting to the type's original default.
  if (window.__shapeOpacityByType.hasOwnProperty(__activeShape)) {
    window.__shapeOpacityByType[__activeShape] = window.__shapeOpacity;
  }
  document.getElementById('shapeOpacityValue').textContent = pct + '%';
  __redrawMatching(function(k) { return k.indexOf('streets:') !== 0 && k.indexOf('development:') !== 0; });
});

// --- Shape dropdown (item F): hexagons/circles/census/none -----------------
var __shapeLayers = __PY_6__;
// Whichever shape `MultiHierarchyMap` was told to show by default (census
// where the study has census geometries, hexagons otherwise) -- this is the
// layer folium already attached, so the dropdown only has to AGREE with it,
// never swap anything at load time.
var __activeShape = __PY_7__;
document.getElementById('shapeSelect').value = __activeShape;
// Load the newly-active shape's own remembered/default opacity into the
// shared slider (issue 7: circles default to 80%, hexagons/census to 70%).
function __syncShapeOpacitySlider() {
  var op = window.__shapeOpacityByType.hasOwnProperty(__activeShape)
    ? window.__shapeOpacityByType[__activeShape] : 0.7;
  window.__shapeOpacity = op;
  var pct = Math.round(op * 100);
  var slider = document.getElementById('shapeOpacitySlider');
  if (slider) slider.value = pct;
  document.getElementById('shapeOpacityValue').textContent = pct + '%';
}
__syncShapeOpacitySlider();
document.getElementById('shapeSelect').addEventListener('change', function(e) {
  if (!__leafletMap) return;
  var oldVar = __shapeLayers[__activeShape];
  if (oldVar && window[oldVar]) __leafletMap.removeLayer(window[oldVar]);
  __activeShape = e.target.value;
  __syncShapeOpacitySlider();
  var newVar = __shapeLayers[__activeShape];
  if (__activeShape !== 'none' && newVar && window[newVar]) __leafletMap.addLayer(window[newVar]);
  // Explicit, not solely reliant on the `baselayerchange` event (which only
  // fires when a layer is actually added) -- selecting "none" adds nothing,
  // so the circle-field controls need to be hidden here directly too.
  var isCircles = __activeShape === 'circles';
  document.getElementById('circleFieldRow').style.display = isCircles ? 'block' : 'none';
  document.getElementById('circleLegend').style.display = isCircles ? 'block' : 'none';
  __redrawMatching(function(k) { return k.indexOf('streets:') !== 0 && k.indexOf('development:') !== 0; });
});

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

// --- Scale bar ------------------------------------------------------------
// Bottom-left, where Leaflet's own control container keeps it flush to the
// corner. The stats button shares this corner but is offset upward
// (`bottom:56px`, see `_stats_panel_html`) so the two stack rather than
// overlap.
if (__leafletMap && L.control.scale) {
  L.control.scale({position: 'bottomleft', metric: true, imperial: true, maxWidth: 140}).addTo(__leafletMap);
}

// --- Settings panel toggle (mirrors #statsButton/#statsPanel) -------------
document.getElementById('mapSettingsButton').addEventListener('click', function() {
  var panel = document.getElementById('mapControls');
  panel.style.display = (panel.style.display === 'none') ? 'block' : 'none';
});

// --- Basemap opacity slider (item C) --------------------------------------
document.getElementById('basemapOpacitySlider').addEventListener('input', function(e) {
  if (!__leafletMap) return;
  var pct = parseInt(e.target.value, 10);
  document.getElementById('basemapOpacityValue').textContent = pct + '%';
  var op = pct / 100;
  // ONLY the dedicated `basemapPane` (the raster background tile layer) --
  // NOT Leaflet's default `tilePane`, which is where the hexagon/circle/
  // census/streets/development VectorGrid canvases render too (they don't
  // specify their own `pane` option), so setting opacity there faded
  // everything but the stops layer (which uses `markerPane`), a real bug.
  var basemapPane = __leafletMap.getPane('basemapPane');
  if (basemapPane) basemapPane.style.opacity = op;
});
document.getElementById('basemapOpacityValue').textContent = '60%';

// A persistent CSS rule (toggled via a class on the map container), not a
// one-off `img.style.filter` write to whatever tile <img> elements happen to
// exist at the moment the checkbox is clicked. The old approach reset to
// color on every zoom/pan: Leaflet's TileLayer creates brand-new <img>
// elements for every newly-visible tile coordinate as you zoom, and those
// never got the greyscale filter applied at all -- only the *already
// rendered* tiles at click-time did. A CSS class targets the selector
// itself, so it applies uniformly to every tile <img>, present or future,
// without any per-tile JS bookkeeping.
var __bwStyleTag = document.createElement('style');
__bwStyleTag.textContent =
  '.bw-basemap-active .leaflet-tile-pane img.leaflet-tile { filter: grayscale(100%); }';
document.head.appendChild(__bwStyleTag);
document.getElementById('bwCheckbox').addEventListener('change', function(e) {
  if (!__leafletMap) return;
  var container = __leafletMap.getContainer();
  container.classList.toggle('bw-basemap-active', e.target.checked);
});

// Background (raster basemap) tile layers always render in their own pane,
// pinned *below* Leaflet's default 'tilePane' (zIndex 200) where the
// VectorGrid hexagon/circle/census/streets/development canvases live.
// Without this, switching basemap appended the newly-added raster
// L.tileLayer after the already-attached vector canvases in the DOM (later
// DOM siblings paint on top within the same pane's stacking context), so it
// visually covered every shape layer until the user re-picked a shape and
// forced its canvas to re-attach on top again -- the exact "polygons/
// hexagons disappear until reselected" bug. A dedicated lower-zIndex pane
// makes the basemap render underneath regardless of add/DOM order, so this
// can never regress no matter what order layers get (re)added in.
if (__leafletMap && !__leafletMap.getPane('basemapPane')) {
  __leafletMap.createPane('basemapPane');
  __leafletMap.getPane('basemapPane').style.zIndex = 150;
}

var __backgroundLayers = {};
var __backgroundSpecs = __PY_10__;
var __activeBackground = __PY_11__;
var __defaultBasemapSwapped = false;
// Without WebGL / web workers (e.g. Colab's output frame) MapLibre draws no tiles: after a few seconds
// swap it for the same OpenFreeMap tiles drawn on canvas (Leaflet.VectorGrid).
function __watchVectorTiles(key, spec) {
  var gl = __backgroundLayers[key], loaded = false;
  try { gl.getMaplibreMap().on('sourcedata', function(e) { if (e.tile) loaded = true; }); } catch (e) {}
  setTimeout(function() {
    if (loaded || __backgroundLayers[key] !== gl) return;
    var show = __leafletMap.hasLayer(gl);
    if (show) __leafletMap.removeLayer(gl);
    function build() {
      fetch('https://tiles.openfreemap.org/planet').then(function(r) { return r.json(); }).then(function(tj) {
        var st = {water: {fill: true, fillColor: '#c8d6e5', fillOpacity: 1, stroke: false, weight: 0},
          landcover: {fill: true, fillColor: '#dfe6d8', fillOpacity: 0.7, stroke: false, weight: 0},
          park: {fill: true, fillColor: '#d5e3cf', fillOpacity: 0.8, stroke: false, weight: 0},
          building: {fill: true, fillColor: '#e2e2e2', fillOpacity: 0.8, stroke: false, weight: 0},
          waterway: {color: '#c8d6e5', weight: 1}, transportation: {color: '#ffffff', weight: 1.5, opacity: 1},
          boundary: {color: '#b8b8c8', weight: 1, dashArray: '4 3'}};
        var vg = L.vectorGrid.protobuf(tj.tiles[0], {
          vectorTileLayerStyles: new Proxy(st, {get: function(t, k) { return t[k] || []; }}),
          maxNativeZoom: 14, attribution: spec.attribution, pane: 'basemapPane'});
        __backgroundLayers[key] = vg;
        if (show && __activeBackground === key) vg.addTo(__leafletMap);
      });
    }
    if (window.L && L.vectorGrid) { build(); return; }
    var sc = document.createElement('script');
    sc.src = 'https://unpkg.com/leaflet.vectorgrid@1.3.0/dist/Leaflet.VectorGrid.bundled.min.js';
    sc.onload = build; document.head.appendChild(sc);
  }, 8000);
}
function __setBackground(key) {
  if (!__leafletMap) return;
  if (!__backgroundLayers[key]) {
    var spec = __backgroundSpecs[key];
    __backgroundLayers[key] = spec.style
      ? L.maplibreGL({style: spec.style, attribution: spec.attribution, pane: 'basemapPane'})
      : L.tileLayer(spec.url, {attribution: spec.attribution, maxZoom: 20, pane: 'basemapPane'});
    if (spec.style) { __watchVectorTiles(key, spec); }
  }
  if (__defaultBasemapSwapped && __backgroundLayers[__activeBackground]) {
    __leafletMap.removeLayer(__backgroundLayers[__activeBackground]);
  } else {
    // The initial basemap was created by folium/geohierarchy directly in
    // Leaflet's default 'tilePane', not our dedicated 'basemapPane' -- find
    // it via the map's own layer registry and remove it, whether this is the
    // first user-driven switch OR the one-time swap-in below (so the basemap
    // opacity slider works on the very first drag, not only after the user
    // has changed the background dropdown at least once).
    __leafletMap.eachLayer(function(layer) { if (layer instanceof L.TileLayer || (L.MaplibreGL && layer instanceof L.MaplibreGL)) __leafletMap.removeLayer(layer); });
    __defaultBasemapSwapped = true;
  }
  __backgroundLayers[key].addTo(__leafletMap);
  __activeBackground = key;
}
document.getElementById('backgroundSelect').addEventListener('change', function(e) { __setBackground(e.target.value); });
// Swap the folium-created default basemap into 'basemapPane' immediately on
// load (not lazily on first dropdown change) so the basemap-opacity slider
// (which only touches 'basemapPane') works right away.
__setBackground(__activeBackground);
// Apply the slider's own default (60%, issue 7) to the actual pane -- just
// setting the label text above doesn't touch the pane's real CSS opacity,
// which otherwise stays at the browser default (fully opaque) until the
// user first drags the slider.
(function() {
  var basemapPane = __leafletMap && __leafletMap.getPane('basemapPane');
  if (basemapPane) basemapPane.style.opacity = 0.6;
})();

__reorderLayers();
__makeStreetsClickThrough();
