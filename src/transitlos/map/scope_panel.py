"""Scope selector of the stats panels: which data every tab shows (nation / state / county / place) and what it is
compared with (none / nation / state / county / place), plus the Original / With-edits scenario.

Injected into a MapLibre `map.html` that already has the stats panel (`build._inject_maplibre_stats_panel_into_saved_html`).
Data comes from `stats_chunks/` (written by the study, e.g. `usa_fixed_score/code/stats_chunks.py`):
  * `index.json`: `{"states": [{key, name, bbox, rings, counties: [{id, name}], places: [{id, name}], n}]}`;
  * `<key>.json.gz`: column-oriented cells of one state (`h3_cell`, `level_of_service`, ..., `county`, `place` = index or -1).
    With `split` in the config that file is a sample of the state's cells and `p_<county id>.json.gz` holds every cell of a county (a place's index entry names its county in `c`).
The nation is `window.__statsData.metro` (the coarse grid embedded in the page).
Rules (user spec): Nation switches everything else off; State needs a state picked (clicking it again deactivates it);
County and Place are mutually exclusive and only offered after a state is picked, choosing from that state's list (type to
filter). Zooming out until the view covers several states resets to the nation and no comparison; zooming into a single state
selects that state automatically.
"""

from __future__ import annotations
from typing import Optional, Sequence
import json

SCOPE_BAR_HTML = """
<style>#statsAreaBtnRow { display: none !important; }</style>
<div id="scopeBar" style="margin-bottom:8px;">
  <div style="display:flex;gap:6px;">
    <div class="scopeSide" data-side="primary" style="flex:1;position:relative;min-width:0;">
      <button type="button" class="scopeMainBtn" style="width:100%;text-align:left;padding:5px 8px;border:1px solid #d5d9de;border-radius:5px;background:#f5f6f8;cursor:pointer;font:12px sans-serif;color:#333;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;"></button>
      <div class="scopePop" style="display:none;position:absolute;top:100%;left:0;z-index:1002;background:white;border:1px solid #d5d9de;border-radius:5px;box-shadow:0 2px 8px rgba(0,0,0,.2);padding:8px;margin-top:2px;width:250px;"></div>
    </div>
    <div class="scopeSide" data-side="compare" style="flex:1;position:relative;min-width:0;">
      <button type="button" class="scopeMainBtn" style="width:100%;text-align:left;padding:5px 8px;border:1px solid #d5d9de;border-radius:5px;background:#f5f6f8;cursor:pointer;font:12px sans-serif;color:#333;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;"></button>
      <div class="scopePop" style="display:none;position:absolute;top:100%;right:0;z-index:1002;background:white;border:1px solid #d5d9de;border-radius:5px;box-shadow:0 2px 8px rgba(0,0,0,.2);padding:8px;margin-top:2px;width:250px;"></div>
    </div>
  </div>
</div>
"""

#: The area under the map centre and its selector in the top bar, for a map with outline files (``CFG.outlines``: ``transitlos.country.outlines``).
AREA_JS = r"""  // ---- the area under the map centre ----------------------------------------------------------------------------
  var ZOOM = {state: 6.5, county: 8, place: 10}, OUT = {}, at = {county: {}, place: {}};   // the first zoom of every level; outline files; id -> [state, position]
  function outline(f) {
    if (OUT[f]) return OUT[f].then ? null : OUT[f];
    OUT[f] = fetch(CFG.dir + '/outlines/' + f + '.json.gz').then(function(r) { if (!r.ok) throw new Error(r.status); return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).json(); })
      .then(function(d) { OUT[f] = d; onView(); return d; }).catch(function(e) { console.warn('outline', f, e); setTimeout(function() { delete OUT[f]; }, 5000); });
    return null;
  }
  function hit(shapes, x, y) {
    for (var id in shapes) {
      var b = shapes[id].b, r = shapes[id].r; if (x < b[0] || x > b[2] || y < b[1] || y > b[3]) continue;
      for (var i = 0; i < r.length; i++) if (inRing(x, y, r[i])) return id;
    }
    return null;
  }
  var chosen = null, flying = false;   // a municipality chosen in the selector: the area on show until the map leaves it
  function centreArea() {   // the scope of the map: country, then the region and the province the centre is in as the map zooms in, never finer by itself; null while a file loads
    var z = map.getZoom(), c = map.getCenter(), s = blank(true), P = outline('county'); if (z < ZOOM.state) return s; if (!P) return null;
    var id = hit(P, c.lng, c.lat), u = id && at.county[id]; if (!u) return s;
    s.state = u[0]; if (z < ZOOM.county) return s;
    if (chosen && z >= ZOOM.place) { var M = outline('p_' + id); if (!M) return null; var m = hit(M, c.lng, c.lat), w = m === chosen && at.place[m]; if (w) { s.state = w[0]; s.place = w[1]; return s; } }
    if (!flying) chosen = null; s.county = u[1]; return s;
  }
  function follow() {
    var s = centreArea(); if (!s) return;
    var cls = levelOf(s) === 'nation' ? 'multi' : ['single', s.state, s.county, s.place].join(':');
    if (cls !== lastClass) {
      lastClass = cls; scope.primary = s; scope.manual = false; pickerOpen.primary = null;
      setEditAllowed(editLevelOk()); ['primary', 'compare'].forEach(renderPop); rerender();
    }
  }
  // the selector: the areas of the level on show, with the wider ones above
  function options() {
    var s = scope.primary, lv = levelOf(s), L = Object.assign({state: 'State', county: 'County', place: 'Place'}, CFG.labels), st = s.state && byKey[s.state], esc = function(t) { return String(t).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;'); };
    var opt = function(v, t, on) { return '<option value="' + esc(v) + '"' + (on ? ' selected' : '') + '>' + esc(t) + '</option>'; }, sorted = function(a) { return a.sort(function(x, y) { return x[1].localeCompare(y[1]); }); }, rows, finer = '', cur = null, up = opt('nation', CFG.nation_name || 'Nation', lv === 'nation');
    if (lv === 'county' || lv === 'place') {
      var ci = lv === 'county' ? s.county : st.places[s.place].c; if (st.counties.length > 1) up += opt('state:' + s.state, st.name);
      if (lv === 'place') { up += opt('county:' + st.counties[ci].id, st.counties[ci].name); cur = 'place:' + st.places[s.place].id; rows = st.places.filter(function(p) { return p.c === ci; }).map(function(p) { return ['place:' + p.id, p.name]; }); }
      else {
        cur = 'county:' + st.counties[ci].id; rows = []; INDEX.states.forEach(function(x) { x.counties.forEach(function(c) { rows.push(['county:' + c.id, c.name]); }); });
        finer = '<optgroup label="' + esc(L.place) + '">' + sorted(st.places.filter(function(p) { return p.c === ci; }).map(function(p) { return ['place:' + p.id, p.name]; })).map(function(r) { return opt(r[0], r[1]); }).join('') + '</optgroup>';   // its municipalities, to choose one
      }
    } else { cur = s.state && 'state:' + s.state; rows = INDEX.states.map(function(x) { return ['state:' + x.key, x.name]; }); }
    return up + '<optgroup label="' + esc(L[lv === 'nation' ? 'state' : lv]) + '">' + sorted(rows).map(function(r) { return opt(r[0], r[1], r[0] === cur); }).join('') + '</optgroup>' + finer;
  }
  function go(value) {
    var i = value.indexOf(':'), lv = i < 0 ? value : value.slice(0, i), id = value.slice(i + 1), P = outline('county'), box, c = null, o;
    var fly = function() {
      var cam = map.cameraForBounds([[box[0], box[1]], [box[2], box[3]]], {padding: 40}), min = ZOOM[lv] || 0, max = {nation: ZOOM.state, state: ZOOM.county, county: ZOOM.place, place: 15}[lv] - 0.05;
      map.flyTo({center: c || cam.center, zoom: Math.min(max, Math.max(min ? min + 0.05 : 0, cam.zoom)), duration: 900});
    };
    var within = function(q) { var x = (q.b[0] + q.b[2]) / 2, y = (q.b[1] + q.b[3]) / 2; return q.r.some(function(r) { return inRing(x, y, r); }) ? [x, y] : q.c; };
    if (lv === 'nation') { if (home) { map.flyTo(Object.assign({duration: 900}, home)); return; } box = INDEX.states.reduce(function(b, s) { return [Math.min(b[0], s.bbox[0]), Math.min(b[1], s.bbox[1]), Math.max(b[2], s.bbox[2]), Math.max(b[3], s.bbox[3])]; }, [180, 90, -180, -90]); fly(); }
    else if (lv === 'state') {   // its middle where that is in it, else in its largest unit
      var st = byKey[id]; box = st.bbox; c = [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]; o = P && hit(P, c[0], c[1]);
      if (P && !(o && at.county[o][0] === id)) c = within(P[st.counties.slice().sort(function(a, b) { return b.pop - a.pop; })[0].id]);
      fly();
    } else if (lv === 'county') { o = P && P[id]; if (o) { box = o.b; c = within(o); fly(); } }
    else { var w = at.place[id], f = 'p_' + byKey[w[0]].counties[byKey[w[0]].places[w[1]].c].id; Promise.resolve(OUT[f] || outline(f) || OUT[f]).then(function(M) { o = M && M[id]; if (o) { box = o.b; c = within(o); fly(); } }); }
  }
  /* The map moves to a row of the ranking (dotcard.js); false = its place is not known here. */
  window.__scopeGoTo = function(level, id) {
    if (!INDEX || !CFG.outlines) return false; id = String(id);
    if (level === 'state' ? !byKey[id] : (level === 'county' || level === 'place') && !at[level][id]) return false;
    if (level === 'state' || level === 'county' || level === 'place') return function() { chosen = null; go(level + ':' + id); };
    var u = Object.keys(at.county).filter(function(k) { return id.indexOf(k) === 0; })[0], f = level === 'metro' || level === 'core' ? 'boxes' : (level === 'district' || level === 'section') && u ? 'b_' + u : null; if (!f) return false;
    return function() {
      chosen = null; Promise.resolve(outline(f) || OUT[f]).then(function(M) { var b = M && (level === 'metro' || level === 'core' ? M[level] || {} : M)[id]; if (b) map.fitBounds([[b[0], b[1]], [b[2], b[3]]], {padding: 60, maxZoom: 16, duration: 900}); });
    };
  };
  var home = null;
  window.__fillAreaSelect = function() {
    if (!INDEX || !CFG.outlines) return; var el = document.getElementById('topBarAreaSelect');
    if (!el) {
      var sc = document.getElementById('topBarScenarioSelect'); if (!sc) return;
      el = document.createElement('select'); el.id = 'topBarAreaSelect'; el.setAttribute('aria-label', 'Area'); el.style.cssText = 'border:none;background:transparent;font:600 12px sans-serif;color:#1a1a1a;padding:2px 4px;cursor:pointer;max-width:190px;text-overflow:ellipsis;';
      var bar = document.createElement('span'); bar.style.cssText = 'width:1px;background:#ddd;align-self:stretch;margin:0 6px;'; sc.parentNode.insertBefore(el, sc); sc.parentNode.insertBefore(bar, sc);
      el.addEventListener('change', function() {
        chosen = el.value.indexOf('place:') === 0 ? el.value.slice(6) : null; flying = !!chosen;
        if (flying) map.once('movestart', function() { map.once('moveend', function() { flying = false; onView(); }); });
        go(el.value);
      });
      if (map.getZoom() < ZOOM.state) home = {center: map.getCenter(), zoom: map.getZoom()};
    }
    var h = options(); if (el.getAttribute('data-html') !== h) { el.innerHTML = h; el.setAttribute('data-html', h); el.value = (el.querySelector('option[selected]') || {value: 'nation'}).value; }   // through the property: the drawn dropdown shows its text
  };
"""

SCOPE_JS = r"""
(function() {
  var CFG = __CFG__;
  if (CFG.address_zoom) { window.__addressZoom = CFG.address_zoom; window.__addressCountry = "us"; }   // the top bar's address search: US results, zoom 6
  var map = window.__mainMap;
  var INDEX = null, byKey = {}, byMetro = {}, stateData = {}, pending = {}, subsetCache = {}, lru = [];
  var MAX_STATES = 4;   // state tables kept in memory (the nation table is always kept)
  var scope = {
    primary: {on: true, state: null, county: null, place: null, metro: null},
    compare: {on: false, state: null, county: null, place: null, metro: null},
    manual: false,
  };
  var pickerOpen = {primary: null, compare: null};
  window.__scopeActive = true; window.__scopeFollows = !!CFG.outlines;   // the scope is always the area on show

  function blank(on) { return {on: on, state: null, county: null, place: null, metro: null}; }
  function levelOf(s) {
    if (!s.on) return 'none';
    if (s.metro) return 'metro';
    if (s.place != null) return 'place';
    if (s.county != null) return 'county';
    if (s.state) return 'state';
    return 'nation';
  }
  function labelOf(s) {
    var lv = levelOf(s), st = s.state && byKey[s.state];
    if (lv === 'none') return 'None';
    if (lv === 'nation') return CFG.nation_name || 'Nation';
    if (lv === 'metro') return byMetro[s.metro].name;
    if (lv === 'state') return st.name;
    if (lv === 'county') return st.counties[s.county].name + ', ' + st.name;
    return st.places[s.place].name + ', ' + st.name;
  }
  window.__scopeLabel = function(area) { return labelOf(area === 'core' ? scope.compare : scope.primary); };
  window.__scopeSameState = function() { return scope.primary.state === scope.compare.state; };
  window.__scopeCompareOn = function() { return scope.compare.on; };
  // Nation level has no edit mode: edits never change nation-scope data (and the editor itself is hidden, see setEditAllowed).
  window.__scopeNoEdits = function(area) { return levelOf(area === 'core' ? scope.compare : scope.primary) === 'nation'; };

  // ---- data ----------------------------------------------------------------------------------------------------
  function fetchState(key) {
    if (stateData[key] || pending[key]) return;
    // the nation sample (tens of MB) loads when the stats panel is opened, not at page start (the panel's button re-renders the tab)
    if (key === 'Nation') { var sp = document.getElementById('statsPanel'); if (!sp || sp.style.display === 'none') return; }
    pending[key] = true;
    fetch(CFG.dir + '/' + key + '.json.gz').then(function(r) { return r.arrayBuffer(); }).then(function(buf) {
      var u8 = new Uint8Array(buf);
      if (u8[0] === 0x1f && u8[1] === 0x8b && typeof DecompressionStream !== 'undefined') {
        var ds = new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip')));
        return ds.json();
      }
      return JSON.parse(new TextDecoder().decode(u8));
    }).then(function(d) {
      if (key === 'Nation') { window.__nationFactor = d.factor; delete d.factor; }
      stateData[key] = d; delete pending[key];
      if (key !== 'Nation') { touch(key); evict(); }
      rerender();
    })
      .catch(function(e) { console.warn('stats chunk failed', key, e); delete pending[key]; });
  }
  function touch(key) { var i = lru.indexOf(key); if (i >= 0) lru.splice(i, 1); lru.push(key); }
  function evict() {
    var inUse = {};
    [scope.primary, scope.compare].forEach(function(s) { var f = fileOf(s); if (f) inUse[f] = true; });
    while (lru.length > MAX_STATES) {
      var drop = lru.find(function(k) { return !inUse[k]; });
      if (!drop) break;
      lru.splice(lru.indexOf(drop), 1); delete stateData[drop];
      Object.keys(subsetCache).forEach(function(ck) { if (ck.indexOf(drop + ':') === 0) delete subsetCache[ck]; });
    }
  }
  function subset(key, kind, idx) {
    var ck = key + ':' + kind + ':' + idx;
    if (subsetCache[ck]) return subsetCache[ck];
    var d = stateData[key], sel = [];
    var col = d[kind];
    for (var i = 0; i < col.length; i++) if (col[i] === idx) sel.push(i);
    var out = {};
    Object.keys(d).forEach(function(c) {
      if (c === 'county' || c === 'place' || !Array.isArray(d[c])) return;
      var a = d[c], b = new Array(sel.length);
      for (var j = 0; j < sel.length; j++) b[j] = a[sel[j]];
      out[c] = b;
    });
    if (d.equity_curve) out.equity_curve = {field: d.equity_curve.field};   // the part's own curves are fitted here where the country has none (stats_potential.js), its correlations by the page's scoring code from the variables of the whole
    if (d.correlation) Object.defineProperty(out, '__variables', {value: d.correlation});
    subsetCache[ck] = out;
    return out;
  }
  function fileOf(s) {   // the table a scope reads
    var lv = levelOf(s), st = s.state && byKey[s.state];
    if (lv === 'none') return null;
    if (lv === 'nation') return 'Nation';
    if (lv === 'metro') return s.metro;
    if (!CFG.split || lv === 'state') return s.state;
    if (lv === 'place' && st.places[s.place].own) return 'm_' + st.places[s.place].id;   // a large municipality has a table of its own, of finer hexagons
    return 'p_' + st.counties[lv === 'county' ? s.county : st.places[s.place].c].id;
  }
  // 'country': the whole country whatever the area on show, for the potential, which has one model for it
  function scopeOf(area) { return area === 'core' ? scope.compare : area === 'country' ? blank(true) : scope.primary; }
  window.__scopeFile = function(area) { return fileOf(scopeOf(area)); };
  function dataFor(s) {
    var lv = levelOf(s);
    if (lv === 'none') return null;
    if (lv === 'nation') { fetchState('Nation'); return stateData['Nation'] || (window.__statsData || {}).metro; }  // res-8 sample once loaded
    if (lv === 'metro') { fetchState(s.metro); if (!stateData[s.metro]) return null; touch(s.metro); return stateData[s.metro]; }
    var file = fileOf(s);
    fetchState(file);
    if (!stateData[file]) return null;
    touch(file);
    if (lv === 'state' || (CFG.split && lv === 'county') || file.slice(0, 2) === 'm_') return stateData[file];
    return subset(file, lv, lv === 'county' ? s.county : s.place);
  }
  window.__scopeStateKey = function() { return scope.primary.state; };
  window.__stateAt = stateAt;   // state / community whose polygon holds a lon/lat (the top bar's score samples the map centre)
  window.__scopeCountyId = function() { var s = scope.primary, st = s.state && byKey[s.state]; return (st && s.county != null && st.counties[s.county]) ? st.counties[s.county].id : null; };
  window.__scopePlaceId = function() { var s = scope.primary, st = s.state && byKey[s.state]; return (st && s.place != null && st.places[s.place]) ? st.places[s.place].id : null; };
  // Names of the municipalities / provinces / counties from the index, for the click popups of census polygons (`cell_popup.py`).
  window.__geoNameOf = function(level, id) {
    if (!INDEX) return null;
    id = String(id);
    var look = function(kind, key) {
      for (var i = 0; i < INDEX.states.length; i++) { var arr = INDEX.states[i][kind] || []; for (var j = 0; j < arr.length; j++) if (String(arr[j].id) === key) return arr[j].name; }
      return null;
    };
    if (level === 'section' || level === 'district') {
      var pl = look('places', id.slice(0, 5));
      return pl ? pl + ' - district ' + id.slice(5, 7) + (level === 'section' ? ' section ' + id.slice(7) : '') : null;
    }
    if (level === 'province' || level === 'county') return look('counties', id);
    if (level === 'municipality' || level === 'place') return look('places', id);
    return null;
  };
  window.__scopeMetro = function() { var m = scope.primary.on && scope.primary.metro && byMetro[scope.primary.metro]; return m || null; };   // {key, name, members, ...} of the active metropolitan area
  window.__scopePicked = function() { return scope.manual && scope.primary.on; };   // the user chose the area: it no longer follows the map
  window.__scopeLevel = function() { return levelOf(scope.primary); };   // 'nation' | 'state' | 'county' | 'place' | 'none'
  window.__scopeData = function(area) {
    if (area === 'core') return dataFor(scope.compare);
    return dataFor(scopeOf(area)) || (window.__statsData || {}).metro;  // nation while a state file is still loading
  };

  // ---- re-render -----------------------------------------------------------------------------------------------
  var rerenderTimer = null;
  function rerender() {
    renderButtons();
    clearTimeout(rerenderTimer);
    rerenderTimer = setTimeout(function() {
      if (window.__refreshTopBar) window.__refreshTopBar();   // the score at the top is that of the area on show
      var panel = document.getElementById('statsPanel');
      if (panel && panel.style.display !== 'none' && window.__renderActiveTab) window.__renderActiveTab();
    }, 120);
  }
  window.__scopeRerender = rerender;

  // ---- pickers -------------------------------------------------------------------------------------------------
  function norm(t) { return (t || '').toLowerCase(); }
  function renderPop(side) {
    var s = scope[side], pop = document.querySelector('.scopeSide[data-side="' + side + '"] .scopePop');
    var kind = pickerOpen[side], lv = levelOf(s);
    var html = '';
    if (side === 'compare') {   // the comparison is off until activated here; its level then defaults to the nation
      html += '<label style="display:flex;align-items:center;gap:6px;font:12px sans-serif;margin-bottom:' + (s.on ? '8' : '0') + 'px;cursor:pointer;">' +
        '<input type="checkbox" data-act="cmpToggle" ' + (s.on ? 'checked' : '') + '> Compare with another level</label>';
      if (!s.on) { pop.innerHTML = html; return; }
    }
    html += '<div style="display:flex;gap:4px;flex-wrap:wrap;margin-bottom:6px;">';
    var btn = function(id, text, active, disabled, title) {
      return '<button type="button" data-act="' + id + '" ' + (disabled ? 'disabled ' : '') + 'title="' + (title || '') + '" ' +
        'style="padding:4px 8px;border:1px solid #c9ced6;border-radius:4px;font:12px sans-serif;cursor:' + (disabled ? 'not-allowed' : 'pointer') + ';' +
        'background:' + (active ? '#2b6cb0' : '#f5f6f8') + ';color:' + (active ? '#fff' : (disabled ? '#aaa' : '#333')) + ';">' + text + '</button>';
    };
    html += btn('nation', 'Nation', lv === 'nation', false);
    var LBL = Object.assign({state: 'State', county: 'County', place: 'Place'}, CFG.labels);
    var first = 'select a' + (/^[aeiou]/i.test(LBL.state) ? 'n ' : ' ') + LBL.state.toLowerCase() + ' first';
    html += btn('state', LBL.state, !!s.state && s.on, false);
    html += btn('county', LBL.county, lv === 'county', !s.state || !s.on, first);
    html += btn('place', LBL.place, lv === 'place', !s.state || !s.on, first);
    if (INDEX && INDEX.metros && INDEX.metros.length) html += btn('metro', 'Metro area', lv === 'metro', false);
    html += '</div>';
    if (kind) {
      html += '<input type="search" class="scopeFilter" autocomplete="off" placeholder="Search ' + (LBL[kind] || kind).toLowerCase() + ' (type a name)..." ' +
        'style="width:100%;box-sizing:border-box;padding:6px;border:1px solid #c9ced6;border-radius:4px;font:12px sans-serif;">' +
        '<div class="scopeResults" style="margin-top:4px;"></div><div class="scopeHint" style="color:#888;font:12px sans-serif;margin-top:3px;"></div>';
    }
    pop.innerHTML = html;
    var f = pop.querySelector('.scopeFilter');
    if (f) {
      var items;
      if (kind === 'state') items = INDEX.states.map(function(x) { return {i: x.key, name: x.name, pop: x.pop || 0}; });
      else if (kind === 'metro') items = INDEX.metros.map(function(x) { return {i: x.key, name: x.name, pop: x.pop || 0}; });
      else items = byKey[s.state][kind === 'county' ? 'counties' : 'places'].map(function(x, i) { return {i: i, name: x.name, pop: x.pop || 0}; });
      var box = pop.querySelector('.scopeResults'), hint = pop.querySelector('.scopeHint'), cur = 0, shown = [];
      var fmtPop = function(p) { return p >= 1e6 ? (p / 1e6).toFixed(1) + 'M' : p >= 1e3 ? Math.round(p / 1e3) + 'k' : String(Math.round(p)); };
      var paint = function() {
        var q = norm(f.value).trim(), ranked = items.filter(function(it) { return !q || norm(it.name).indexOf(q) >= 0; });
        // best match first: names starting with the text, then word starts, then anywhere; ties by population
        var rank = function(it) { var n = norm(it.name); return !q ? 3 : n.indexOf(q) === 0 ? 0 : n.indexOf(' ' + q) >= 0 ? 1 : 2; };
        ranked.sort(function(a, b) { return rank(a) - rank(b) || b.pop - a.pop || (a.name < b.name ? -1 : 1); });
        shown = ranked.slice(0, 8); cur = Math.min(cur, Math.max(shown.length - 1, 0));
        box.innerHTML = shown.length ? shown.map(function(it, n) {
          return '<div class="scopeItem" data-i="' + it.i + '" style="display:flex;justify-content:space-between;gap:8px;padding:4px 6px;cursor:pointer;border-radius:3px;font:12px sans-serif;' +
            (n === cur ? 'background:#e6effa;' : '') + '"><span>' + it.name + '</span></div>';
        }).join('') : '<div style="padding:4px 6px;color:#888;font:12px sans-serif;">No match</div>';
        hint.textContent = ranked.length > shown.length ? 'Showing ' + shown.length + ' of ' + ranked.length + ' - keep typing to narrow' : ranked.length + ' result' + (ranked.length === 1 ? '' : 's');
      };
      f.addEventListener('input', function() { cur = 0; paint(); });
      f.addEventListener('keydown', function(e) {
        if (e.key === 'ArrowDown') { cur = Math.min(cur + 1, shown.length - 1); paint(); e.preventDefault(); }
        else if (e.key === 'ArrowUp') { cur = Math.max(cur - 1, 0); paint(); e.preventDefault(); }
        else if (e.key === 'Enter' && shown[cur]) { pickItem(side, shown[cur].i); e.preventDefault(); }
        else if (e.key === 'Escape') { pickerOpen[side] = null; renderPop(side); }
      });
      paint(); f.focus();
    }
  }
  function pickItem(side, value) {
    var s = scope[side], kind = pickerOpen[side];
    if (kind === 'metro') { s.metro = value; s.state = null; s.county = null; s.place = null; }
    else if (kind === 'state') { s.state = value; s.metro = null; s.county = null; s.place = null; }
    else if (kind === 'county') { s.county = parseInt(value, 10); s.place = null; }
    else { s.place = parseInt(value, 10); s.county = null; }
    s.on = true; pickerOpen[side] = null; if (side === 'primary') scope.manual = true;
    renderPop(side); rerender();
  }
  function onPopClick(side, e) {
    var s = scope[side];
    var item = e.target.closest('.scopeItem');
    if (item) { pickItem(side, item.dataset.i); return; }
    var b = e.target.closest('button[data-act]');
    if (!b || b.disabled) return;
    var act = b.dataset.act;
    if (side === 'primary') scope.manual = true;
    if (act === 'nation') { scope[side] = blank(true); pickerOpen[side] = null; }
    else if (act === 'metro') {
      if (s.metro) { scope[side] = blank(true); pickerOpen[side] = null; } else { pickerOpen[side] = 'metro'; }
    } else if (act === 'state') {
      if (s.state && s.on) { scope[side] = blank(true); pickerOpen[side] = null; }   // clicking an active state deactivates it
      else { pickerOpen[side] = 'state'; }
    } else if (act === 'county') {
      if (s.county != null) { s.county = null; pickerOpen[side] = null; } else { pickerOpen[side] = 'county'; }
    } else if (act === 'place') {
      if (s.place != null) { s.place = null; pickerOpen[side] = null; } else { pickerOpen[side] = 'place'; }
    }
    renderPop(side); rerender();
  }
  // Population and daily vehicle-km of a scope, from the index (vkm = transit vehicle-km per day inside the area).
  function totalsOf(s) {
    var lv = levelOf(s), st = s.state && byKey[s.state], e;
    if (lv === 'none') return null;
    if (lv === 'nation') { e = {pop: 0, vkm: 0}; INDEX.states.forEach(function(x) { e.pop += x.pop || 0; e.vkm += x.vkm || 0; }); }
    else if (lv === 'metro') e = byMetro[s.metro];
    else if (lv === 'state') e = st;
    else e = (lv === 'county' ? st.counties[s.county] : st.places[s.place]);
    return e;
  }
  function totalsLine(s) {
    var e = totalsOf(s);
    if (!e || !e.pop) return '';
    var f = function(v) { return v >= 1e6 ? (v / 1e6).toFixed(2) + 'M' : Math.round(v).toLocaleString('en-US'); };
    return '<div style="font:12px sans-serif;font-weight:normal;color:#666;margin-top:2px;white-space:normal;">Pop. ' + f(e.pop) +
      ' &middot; ' + f(e.vkm || 0) + ' veh-km/day &middot; ' + f((e.vkm || 0) / e.pop * 1000) + ' veh-km per 1,000 pop</div>';
  }
  function renderButtons() {
    if (window.__fillAreaSelect) window.__fillAreaSelect();
    document.querySelector('.scopeSide[data-side="primary"] .scopeMainBtn').innerHTML = 'Area: <b>' + labelOf(scope.primary) + '</b> &#9662;';
    document.querySelector('.scopeSide[data-side="compare"] .scopeMainBtn').innerHTML = scope.compare.on && labelOf(scope.compare) !== labelOf(scope.primary)
      ? 'Compare with: <b>' + labelOf(scope.compare) + '</b> &#9662;'
      : 'Compare with &#9662;';   // nothing selected until the user opts in
  }

  // ---- which state(s) are on screen ----------------------------------------------------------------------------
  function inRing(x, y, ring) {
    var inside = false;
    for (var i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      var xi = ring[i][0], yi = ring[i][1], xj = ring[j][0], yj = ring[j][1];
      if (((yi > y) !== (yj > y)) && (x < (xj - xi) * (y - yi) / (yj - yi) + xi)) inside = !inside;
    }
    return inside;
  }
  function stateAt(x, y) {
    for (var k = 0; k < INDEX.states.length; k++) {
      var st = INDEX.states[k], b = st.bbox;
      if (x < b[0] || x > b[2] || y < b[1] || y > b[3]) continue;
      for (var r = 0; r < st.rings.length; r++) if (inRing(x, y, st.rings[r])) return st.key;
    }
    return null;
  }
  // Samples a 7x7 grid over the view: the state holding most samples is "the state on screen" when it holds at least
  // half of them (a z7 view of Wyoming also shows slivers of its neighbours); otherwise the view covers several states.
  function statesInView() {
    var b = map.getBounds(), w = b.getWest(), e = b.getEast(), s = b.getSouth(), n = b.getNorth(), count = {}, total = 0;
    for (var i = 0; i <= 6; i++) for (var j = 0; j <= 6; j++) {
      total++;
      var k = stateAt(w + (e - w) * (i + 0.5) / 7, s + (n - s) * (j + 0.5) / 7);
      if (k) count[k] = (count[k] || 0) + 1;
    }
    var best = null;
    Object.keys(count).forEach(function(k) { if (!best || count[k] > count[best]) best = k; });
    return {dominant: best, share: best ? count[best] / total : 0};
  }
  // Edit mode (draw lines / With edits) only exists when the view is inside one state, never at nation level.
  var editOk = true;
  function setEditAllowed(ok) {
    editOk = ok;
    var btn = document.getElementById('routeEditToggleBtn'), tb = document.getElementById('route-toolbar');
    if (!ok && tb && tb.classList.contains('rt-open') && btn) btn.click();   // leave edit mode (stops map clicks adding stops)
    if (btn) btn.style.display = ok ? '' : 'none';
    if (tb) tb.style.display = ok ? '' : 'none';
    var top = document.getElementById('topBarScenarioSelect');
    if (!ok && top && top.value !== '') { top.value = ''; top.dispatchEvent(new Event('change', {bubbles: true})); }
    syncScenario();
  }
  var lastClass = null;
  var EDIT_MIN_ZOOM = 7;   // lines can only be drawn once zoomed into a state (stops / population cells of the state are loaded)
  function editLevelOk() { return !!(pinned || (lastClass && lastClass.indexOf('single') === 0)) && map.getZoom() >= EDIT_MIN_ZOOM; }
  map.on('zoom', function() { var ok = editLevelOk(); if (INDEX && ok !== editOk) setEditAllowed(ok); });
  var pinned = null;   // state opened by a deep link: kept until the user first moves the map
  function onView() {
    if (!INDEX) return;
    if (pinned) { lastClass = 'single:' + pinned; setEditAllowed(editLevelOk()); ['primary', 'compare'].forEach(renderPop); rerender(); return; }
    if (CFG.outlines) return follow();
    var z = map.getZoom(), v = statesInView();
    if (z >= CFG.min_zoom + 1) { var c0 = map.getCenter(), cs = stateAt(c0.lng, c0.lat); if (cs) v = {dominant: cs, share: 1}; }   // zoomed in: the state under the map centre, not the one covering most of the view
    var single = z >= CFG.min_zoom && v.dominant && (v.share >= 0.5 || z >= CFG.min_zoom + 1);   // one zoom level in, the state under most of the view is chosen even if shared
    var cls = single ? 'single:' + v.dominant : 'multi';
    if (cls === lastClass) return;
    var wasSingle = lastClass && lastClass.indexOf('single') === 0;
    lastClass = cls;
    if (!single) {                       // low zoom / several states: nation, no comparison
      scope.primary = blank(true); if (!scope.compare.on) scope.compare = blank(false); scope.manual = false;
      pickerOpen = {primary: null, compare: null};
    } else if (!scope.manual || !wasSingle) {
      scope.primary = blank(true); scope.primary.state = v.dominant; scope.manual = false;
    }
    setEditAllowed(editLevelOk());
    ['primary', 'compare'].forEach(renderPop);
    rerender();
  }

__AREA_JS__
  // ---- scenario: every tab has its own Scenario selectors; "With edits" does not exist at nation level ----
  var SCEN_IDS = ['dist', 'reg', 'anova'].reduce(function(a, p) { return a.concat([p + 'ScenarioSelect', p + 'SecondaryScenarioSelect']); }, []);
  function syncScenario() {
    SCEN_IDS.forEach(function(id) {
      var el = document.getElementById(id);
      if (!el) return;
      [].forEach.call(el.options, function(o) { o.disabled = !editOk && o.value !== ''; });
      if (!editOk && el.value !== '') el.value = '';
    });
  }
  // the compare checkbox is one switch for the three tabs
  function mirrorCompare(source) {
    ['dist', 'reg', 'anova'].forEach(function(p) { var c = document.getElementById(p + 'CompareEnable'); if (c && c !== source) c.checked = source.checked; });
  }

  var COMPARED = {distribution: 1, correlation: 1}, NO_AREA = {discretization: 1, metadata: 1};   // the tabs that draw two areas side by side, and those about no area
  function dressTabs() {
    var bar = document.getElementById('scopeBar'), tab = window.__statsTab || (document.querySelector('.statsTabBtn.active') || {dataset: {}}).dataset.tab, cmp = document.querySelector('.scopeSide[data-side="compare"]');
    if (!bar) return;
    bar.style.display = NO_AREA[tab] ? 'none' : 'block'; if (cmp) cmp.style.display = COMPARED[tab] ? '' : 'none';
  }

  function init() {
    var bar = document.getElementById('scopeBar');
    if (!bar) return;
    document.querySelectorAll('.scopeSide').forEach(function(sideEl) {
      var side = sideEl.dataset.side, pop = sideEl.querySelector('.scopePop');
      sideEl.querySelector('.scopeMainBtn').addEventListener('click', function() {
        var open = pop.style.display !== 'none';
        document.querySelectorAll('.scopePop').forEach(function(p) { p.style.display = 'none'; });
        if (!open) { pop.style.display = 'block'; renderPop(side); }
      });
      pop.addEventListener('click', function(e) { onPopClick(side, e); });
      pop.addEventListener('change', function(e) {
        if (!e.target || e.target.getAttribute('data-act') !== 'cmpToggle') return;
        var m = scope.primary, st = m.state && byKey[m.state], lv = levelOf(m); scope.compare = blank(e.target.checked); pickerOpen.compare = null;   // on: the area around the one on show (the nation has none: a state is picked); off: nothing
        if (e.target.checked && lv === 'place') { scope.compare.state = m.state; if (st.counties.length > 1) scope.compare.county = st.places[m.place].c; }
        else if (e.target.checked && lv === 'county' && st.counties.length > 1) scope.compare.state = m.state;
        else if (e.target.checked && lv === 'nation') pickerOpen.compare = 'state';
        renderPop('compare'); rerender();
      });
    });
    // The comparison of the nationwide map is driven by the "Compare with" button above (checkbox + level), so the per-tab
    // Compare-with control of the city maps (checkbox + popover) does not exist here.
    ['dist', 'reg', 'anova'].forEach(function(p) {
      var c = document.getElementById(p + 'CompareEnable');
      var w = c && (c.closest('.compareWithWrap') || c.parentElement);
      if (w) w.style.display = 'none';
      var btn = document.querySelector('.compareWithBtn[data-target="' + p + 'ComparePopover"]');
      if (btn) { var bw = btn.closest('.compareWithWrap') || btn.parentElement; if (bw) bw.style.display = 'none'; }
    });
    document.querySelectorAll('.statsTabBtn').forEach(function(b) { b.addEventListener('click', function() { setTimeout(dressTabs, 0); }); });
    var opener = document.getElementById('statsButton'); if (opener) opener.addEventListener('click', function() { setTimeout(dressTabs, 0); });   // the first tab opens without a click on it
    // Per-tab controls of the nationwide map: the Area (metro / core) and Place selectors do not apply (the scope bar picks
    // nation / state / county / place); the main Scenario, the Compare-with checkbox, Column and Scenario stay.
    ['dist', 'pot', 'cor'].forEach(function(p) {
      var aw = document.getElementById(p + 'AreaWrap'); if (aw) aw.style.display = 'none';
      ['CompareAreaSelect', 'ComparePlaceSelect'].forEach(function(n) { var el = document.getElementById(p + n); if (el) el.parentElement.style.display = 'none'; });
    });
    var oldRow = document.getElementById('statsAreaBtnRow');
    if (oldRow) oldRow.style.display = 'none';
    renderButtons(); syncScenario(); dressTabs();
  }

  // ---- popup data: the res-8 cell under a point, with percentiles among the cells of its county, its state and the nation --------
  var nationQ = null, nationQTried = false, cellIdx = {};
  var nationQPromise = null;
  function loadNationQ() {
    if (nationQTried) return nationQPromise; nationQTried = true;
    nationQPromise = fetch(CFG.dir + '/nation_quantiles.json').then(function(r) { return r.ok ? r.json() : null; }).then(function(j) { nationQ = j; }).catch(function() {});
    return nationQPromise;
  }
  function whenState(key) {
    return new Promise(function(resolve) {
      fetchState(key);
      var t0 = Date.now();
      (function poll() { if (stateData[key]) return resolve(stateData[key]); if (Date.now() - t0 > 30000) return resolve(null); setTimeout(poll, 120); })();
    });
  }
  function areaFirst(scopes) {   // percentiles against the level of the area on show
    var lv = window.__scopeLevel ? window.__scopeLevel() : null;
    return scopes.sort(function(a, b) { return (b.lv === lv) - (a.lv === lv); });
  }
  function res9(lng, lat) {   // the res-9 popup files (transitlos.map.popup_cells): county / province, state / community and nation tables
    if (!window.__popup9 || typeof h3 === 'undefined') return Promise.resolve(null);
    var P = window.__popup9(CFG.dir + '/popup9/');
    return P.row(lng, lat).then(function(o) {
      if (!o) return null;
      var sk = o.ids.state, st = sk ? byKey[sk] : null, list = [];
      if (o.ids.county) {
        var cn = null; if (st) (st.counties || []).forEach(function(c) { if (String(c.id) === String(o.ids.county)) cn = c.name; });
        list.push([cn || (CFG.labels && CFG.labels.county) || 'County', 'county_' + o.ids.county, 'county']);
      }
      if (sk) list.push([st ? st.name : sk, 'state_' + sk, 'state']);
      list.push([CFG.nation_name || 'Nation', 'nation', 'nation']);
      return Promise.all(list.map(function(x) { return P.q(x[1]); })).then(function(tabs) {
        var scopes = [];
        list.forEach(function(x, i) { var t = tabs[i]; if (t) scopes.push({lv: x[2], name: x[0], pct: function(k, v) { return t[k] ? window.__pctInQuantiles(t[k], v) : null; }}); });
        return {cell: o.cell, row: o.row, scopes: areaFirst(scopes)};
      });
    }).catch(function() { return null; });
  }
  function installCellProvider() {
    window.__cellPopupProvider = function(lng, lat) {
      return res9(lng, lat).then(function(r) { return r || res8(lng, lat); });
    };
  }
  function res8(lng, lat) {
    {
      var qp = loadNationQ();
      var key = stateAt(lng, lat);
      if (!key || typeof h3 === 'undefined') return Promise.resolve(null);
      return Promise.all([whenState(key), qp]).then(function(res) {
        var d = res[0];
        if (!d) return null;
        var cell = h3.latLngToCell(lat, lng, 8);
        var m = cellIdx[key];
        if (!m) { m = cellIdx[key] = {}; d.h3_cell.forEach(function(c, i) { m[c] = i; }); }
        var i = m[cell];
        if (i === undefined) {   // a click on a coarser circle can land on an unpopulated cell: nearest populated neighbour (<= 2 rings)
          var best = null, bd = 1e9, kc = Math.cos(lat * Math.PI / 180);
          h3.gridDisk(cell, 2).forEach(function(c) {
            if (m[c] === undefined) return;
            var ll = h3.cellToLatLng(c), dd = (ll[0] - lat) * (ll[0] - lat) + (ll[1] - lng) * (ll[1] - lng) * kc * kc;
            if (dd < bd) { bd = dd; best = c; }
          });
          if (best) { cell = best; i = m[best]; }
        }
        if (i === undefined) return null;
        var row = {};
        Object.keys(d).forEach(function(k) { if (k !== 'h3_cell' && k !== 'county' && k !== 'place' && Array.isArray(d[k])) row[k] = d[k][i]; });
        var st = byKey[key], scopes = [], ci = d.county ? d.county[i] : -1;
        if (ci >= 0 && !CFG.split) {
          var sub = subset(key, 'county', ci);
          scopes.push({lv: 'county', name: st.counties[ci].name, pct: function(k, v) { return sub[k] ? window.__pctInArray(sub[k], v) : null; }});
        }
        scopes.push({lv: 'state', name: st.name, pct: function(k, v) { return d[k] ? window.__pctInArray(d[k], v) : null; }});
        scopes.push({lv: 'nation', name: 'Nation', pct: function(k, v) { return nationQ && nationQ[k] ? window.__pctInQuantiles(nationQ[k], v) : null; }});
        return {cell: cell, row: row, scopes: areaFirst(scopes)};
      });
    }
  }

  // ---- layout: keep floating panels from covering each other ----------------------------------------------------
  // The line editor toolbar (left) and the stats panel (left) would overlap: the stats panel moves to the right of the
  // toolbar while the editor is open. The address box drops below the top bar on narrow windows.
  function layout() {
    var tb = document.getElementById('route-toolbar'), sp = document.getElementById('statsPanel'), ad = document.getElementById('addressSearch');
    if (tb && sp) {
      var open = tb.classList.contains('rt-open') && getComputedStyle(tb).display !== 'none';
      var left = open ? (Math.round(tb.getBoundingClientRect().right) + 10) + 'px' : '10px';
      sp.style.left = parseFloat(left) / (sp.currentCSSZoom || 1) + 'px';
      var sb = document.getElementById('statsButton');   // the round stats button sits under the toolbar on short windows
      if (sb) sb.style.left = left;
      document.documentElement.style.setProperty('--corner-left', left);   // the button bar follows
    }
    if (ad) { var narrow = window.innerWidth < 900; ad.style.top = narrow ? '56px' : '10px'; ad.style.left = narrow ? '10px' : 'calc(var(--tl-left, 0px) + 156px)'; }
  }
  setInterval(layout, 300);
  window.addEventListener('resize', layout);
  // Development overlay: flagged-cell borders only read at cell scale (nationwide they merge into a solid wash and are costly to draw).
  if (CFG.dev_min_zoom) {
    var applyDevZoom = function() {
      map.getStyle().layers.forEach(function(l) { if (/development/.test(l.id)) map.setLayerZoomRange(l.id, Math.max(CFG.dev_min_zoom, window.__devMinZoom || 0), 24); });
    };
    if (map.isStyleLoaded()) applyDevZoom(); else map.once('load', applyDevZoom);
  }
  fetch(CFG.dir + '/index.json').then(function(r) { return r.json(); }).then(function(idx) {
    INDEX = idx; idx.states.forEach(function(s) { byKey[s.key] = s; ['county', 'place'].forEach(function(k) { s[k === 'county' ? 'counties' : 'places'].forEach(function(u, i) { at[k][u.id] = [s.key, i]; }); }); }); (idx.metros || []).forEach(function(m) { byMetro[m.key] = m; });
    init();
    installCellProvider();
    // Deep link: /<...>/Massachusetts, /<...>/new_york or ?state=Texas opens the map on that state.
    var wanted = (new URLSearchParams(location.search).get('state') || decodeURIComponent(location.pathname.split('/').filter(Boolean).pop() || ''))
      .toLowerCase().replace(/[^a-z]/g, '');
    var hit = wanted && idx.states.find(function(x) { return x.key.toLowerCase().replace(/[^a-z]/g, '') === wanted || x.name.toLowerCase().replace(/[^a-z]/g, '') === wanted; });
    if (hit) {
      scope.primary = blank(true); scope.primary.state = hit.key; scope.manual = true;
      map.fitBounds([[hit.bbox[0], hit.bbox[1]], [hit.bbox[2], hit.bbox[3]]], {padding: 40, duration: 0});
      pinned = hit.key;
      ['mousedown', 'wheel', 'touchstart'].forEach(function(ev) {
        map.getCanvas().addEventListener(ev, function() { pinned = null; }, {once: true, passive: true});
      });
    }
    map.on('moveend', onView);
    onView();
  }).catch(function(e) { console.warn('stats scope index failed', e); });
})();
"""


ADDRESS_HTML = """
<form id="addressSearch" autocomplete="off" style="position:absolute;top:10px;left:150px;z-index:7;display:flex;gap:4px;
  background:white;padding:4px 6px;border-radius:20px;box-shadow:0 1px 6px rgba(0,0,0,.25);font:12px sans-serif;align-items:center;">
  <input id="addressInput" type="search" placeholder="Search an address or place..." style="border:none;outline:none;width:230px;font:12px sans-serif;padding:3px 6px;">
  <button type="submit" style="border:none;background:#2b6cb0;color:#fff;border-radius:14px;padding:4px 10px;cursor:pointer;font:12px sans-serif;">Go</button>
  <span id="addressMsg" style="color:#b00;max-width:160px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"></span>
</form>
"""

ADDRESS_JS = r"""
(function() {
  var DEF_ZOOM = __ZOOM__, DEF_COUNTRY = '__COUNTRY__', DEF_BBOX = __BBOX__, map = window.__mainMap, marker = null, timer = null, seq = 0;
  var form = document.getElementById('__FORM__'), input = document.getElementById('__INPUT__'), msg = document.getElementById('__MSG__');
  if (!form || !input || !map) return;
  // a page can override the defaults at any time (the US map: zoom 6, US results only)
  function zoom() { return window.__addressZoom || DEF_ZOOM; }
  function country() { return window.__addressCountry !== undefined ? window.__addressCountry : DEF_COUNTRY; }
  // Addresses are looked up in the area of the study ([west, south, east, north], the study area with a margin) and, failing that, in its country: never elsewhere.
  function bbox() { return window.__addressBbox !== undefined ? window.__addressBbox : DEF_BBOX; }
  function inBox(lng, lat) { var b = bbox(); return !b || (lng >= b[0] && lng <= b[2] && lat >= b[1] && lat <= b[3]); }
  var list = document.createElement('div');
  list.style.cssText = 'display:none;position:absolute;left:0;right:0;top:100%;margin-top:4px;background:#fff;border-radius:10px;box-shadow:0 2px 10px rgba(0,0,0,.3);z-index:20;max-height:240px;overflow-y:auto;font:12px sans-serif;min-width:260px;';
  if (getComputedStyle(form).position === 'static') form.style.position = 'relative';
  form.appendChild(list);
  function hide() { list.style.display = 'none'; list.innerHTML = ''; }
  function clearMarker() { if (marker) { marker.remove(); marker = null; } }
  function goTo(lng, lat, label, title, least) {
    msg.textContent = ''; hide(); clearMarker();
    marker = new maplibregl.Marker({color: '#d62728'}).setLngLat([lng, lat]).setPopup(new maplibregl.Popup({offset: 24}).setText(label || '')).addTo(map);
    map.flyTo({center: [lng, lat], zoom: Math.max(zoom(), least || 0), duration: 1200});
    if (window.__openCellPopup) {   // then open the popup (all stats shown) of the res-8 hexagon the address is on
      var fired = false, show = function() { if (fired) return; fired = true; window.__openCellPopup(lng, lat, {expanded: true, title: title || (label ? 'Address: ' + label : null)}); };
      map.once('moveend', show); setTimeout(show, 1800);
    }
  }
  window.__goToPlace = function(lng, lat, name) { goTo(lng, lat, name, name, 14); };   // the same from elsewhere on the page (web/frontend/dotcard.js)
  function labelOf(f) {
    var p = f.properties || {}, street = [p.street, p.housenumber].filter(Boolean).join(' ');
    var parts = [p.name, street && street !== p.name ? street : null, p.city || p.district, p.state, p.country].filter(Boolean);
    return parts.filter(function(x, i) { return parts.indexOf(x) === i; }).join(', ');
  }
  function suggest(q) {
    var id = ++seq;
    var b = bbox(), url = 'https://photon.komoot.io/api/?limit=8&q=' + encodeURIComponent(q) + (b ? '&bbox=' + b.join(',') : country() === 'us' ? '&bbox=-180,15,-60,72' : '');
    fetch(url).then(function(r) { return r.json(); }).then(function(res) {
      if (id !== seq || !input.value.trim()) return;
      var feats = (res.features || []).filter(function(f) {
        var c = f.geometry && f.geometry.coordinates; if (c && !inBox(c[0], c[1])) return false;
        return country() !== 'us' || !f.properties || f.properties.countrycode === 'US';
      }).slice(0, 6);
      if (!feats.length) { hide(); return; }
      list.innerHTML = '';
      feats.forEach(function(f) {
        var d = document.createElement('div'), t = labelOf(f);
        d.textContent = t; d.style.cssText = 'padding:6px 10px;cursor:pointer;border-bottom:1px solid #eee;white-space:normal;color:#222;';
        d.addEventListener('mouseenter', function() { d.style.background = '#e6effa'; });
        d.addEventListener('mouseleave', function() { d.style.background = ''; });
        d.addEventListener('mousedown', function(e) { e.preventDefault(); input.value = t; goTo(f.geometry.coordinates[0], f.geometry.coordinates[1], t); });
        list.appendChild(d);
      });
      list.style.display = 'block';
    }).catch(function() { hide(); });
  }
  input.addEventListener('input', function() {
    var q = input.value.trim();
    clearTimeout(timer);
    if (!q) { seq++; hide(); clearMarker(); msg.textContent = ''; return; }   // cleared box: marker goes away
    if (q.length < 3) { hide(); return; }
    timer = setTimeout(function() { suggest(q); }, 250);
  });
  if (map) map.on('click', function() { if (marker) { clearMarker(); input.value = ''; msg.textContent = ''; } });   // any click on the map ends the address search
  input.addEventListener('keydown', function(e) { if (e.key === 'Escape') hide(); });
  input.addEventListener('blur', function() { setTimeout(hide, 150); });
  form.addEventListener('submit', function(e) {
    e.preventDefault(); hide();
    var q = input.value.trim();
    if (!q) { clearMarker(); msg.textContent = ''; return; }
    msg.style.color = '#666'; msg.textContent = '...';
    var base = 'https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&q=' + encodeURIComponent(q), b = bbox();
    var ask = function(url) { return fetch(url, {headers: {'Accept': 'application/json'}}).then(function(r) { return r.json(); }); };
    // first inside the study area (bounded), else anywhere in the country; a result outside the area is only taken if it is in the country
    (b ? ask(base + '&viewbox=' + [b[0], b[3], b[2], b[1]].join(',') + '&bounded=1') : Promise.resolve([]))
      .then(function(res) { return res.length ? res : ask(base + (country() ? '&countrycodes=' + country() : '')); })
      .then(function(res) {
        if (!res.length) { msg.style.color = '#b00'; msg.textContent = 'Not found'; return; }
        var inside = res.filter(function(r) { return inBox(parseFloat(r.lon), parseFloat(r.lat)); })[0] || res[0];
        goTo(parseFloat(inside.lon), parseFloat(inside.lat), inside.display_name);
      })
      .catch(function() { msg.style.color = '#b00'; msg.textContent = 'Search failed'; });
  });
})();
"""


def address_js(zoom: float, form: str="addressSearch", inp: str="addressInput", msg: str="addressMsg", country: str="us", bbox: Optional[Sequence[float]] = None) -> str:
    """The address search script (suggestions as you type via Photon, OSM Nominatim on Go, marker cleared with the box).

    Args:
        zoom: Zoom after a search.
        form: Form element id.
        inp: Input element id.
        msg: Message element id.
        country: Two-letter country code (lower case) the search falls back to when nothing is found in the study area.
        bbox: ``[west, south, east, north]`` of the study area (with a margin): suggestions and the search look there first; None = the country only.
    """
    return (ADDRESS_JS.replace("__ZOOM__", str(zoom)).replace("__COUNTRY__", country).replace("__BBOX__", json.dumps(bbox))
            .replace("__FORM__", form).replace("__INPUT__", inp).replace("__MSG__", msg))


def replace_scope_js_in_saved_html(path: str, cfg: dict) -> None:
    """Development helper: swap the scope + address scripts of an already built page for the current ones (no rebuild).

    Args:
        path: Built page.
        cfg: Scope configuration.

    Raises:
        ValueError: If the page has no scope script.
    """
    import re

    with open(path, "r", encoding="utf-8") as f:
        html = f.read()
    new = SCOPE_JS.replace("__AREA_JS__", AREA_JS).replace("__CFG__", json.dumps(cfg))
    html, n = re.subn(r"\n\(function\(\) \{\n  var CFG = \{.*?\n\}\)\(\);\n", lambda m: new, html, count=1, flags=re.S)
    if n != 1:
        raise ValueError("scope script not found")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)


def inject_scope_into_saved_html(path: str, cfg: dict) -> str:
    """Replace the Metro/City-core buttons and per-tab compare logic of the saved page's stats panel with the scope bar.

    Args:
        path: Built page.
        cfg: Scope configuration: ``dir`` (the stats chunk folder next to the page), ``country`` (key, name or ISO code; needed) and optionally ``nation_name``, ``labels`` and ``codes``
            (see :func:`transitlos.map.country_view.country_view`).

    Returns:
        The path.

    Raises:
        ValueError: If the page has no stats panel.
    """
    with open(path, "r", encoding="utf-8") as f:
        html = f.read()
    marker_row = '<div id="statsAreaBtnRow"'
    if marker_row not in html:
        raise ValueError(f"{path}: stats panel not found (inject it first)")
    html = html.replace(marker_row, SCOPE_BAR_HTML + marker_row, 1)
    body_marker = "</body>"
    import os as _os0

    from .country_view import country_view
    from .ranking_us import LABELS as US_LABELS

    with open(_os0.path.join(_os0.path.dirname(_os0.path.abspath(path)), cfg["dir"], "index.json"), encoding="utf-8") as f:
        first_level = [st["name"] for st in json.load(f)["states"]]
    own = cfg.get("labels") or (US_LABELS if country_view(cfg["country"])["country"] == "us" else None)
    view = country_view(cfg["country"], first_level, own, cfg.get("codes"))   # the names of the country's levels, from pyCensus
    cfg = {**{k: v for k, v in cfg.items() if k != "codes"}, "country": view["country"], "labels": view["labels"], "nation_name": cfg.get("nation_name") or view["nation_name"]}
    view["nation_name"] = cfg["nation_name"]
    block = "<script>\n" + SCOPE_JS.replace("__AREA_JS__", AREA_JS).replace("__CFG__", json.dumps(cfg)) + "\n</script>\n"
    try:   # Ranking tab (state / county / place units); the table is computed once from the stats chunks next to the page
        import os as _os
        from .ranking_tab import ranking_script

        chunk_dir = _os.path.join(_os.path.dirname(_os.path.abspath(path)), cfg["dir"])
        block += ranking_script(chunk_dir, cfg["dir"], view)
    except Exception as exc:  # noqa: BLE001
        print(f"[scope_panel] ranking tab skipped: {exc!r}")
    try:   # the res-9 popup files, from the per-state sources the stats-chunk step wrote (transitlos.map.popup_cells)
        import os as _os3

        from .popup_cells import build_popup_from_sources

        _cd = _os3.path.join(_os3.path.dirname(_os3.path.abspath(path)), cfg["dir"])
        if _os3.path.isdir(_os3.path.join(_cd, "popup_src")):
            print(f"[scope_panel] popup9: {build_popup_from_sources(_cd)}")
    except Exception as exc:  # noqa: BLE001
        print(f"[scope_panel] popup9 skipped: {exc!r}")
    try:   # dotted metropolitan-area boundaries (own checkbox), when the study wrote `metro_lines.geojson` next to the page
        import os as _os2

        if _os2.path.isfile(_os2.path.join(_os2.path.dirname(_os2.path.abspath(path)), "metro_lines.geojson")):
            from .metro_areas import metro_lines_script

            block += metro_lines_script("metro_lines.geojson")
    except Exception as exc:  # noqa: BLE001
        print(f"[scope_panel] metro lines skipped: {exc!r}")
    html = html.replace(body_marker, block + body_marker, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path
