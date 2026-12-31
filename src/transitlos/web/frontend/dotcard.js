/* The dots of the graphs that stand for a part of a map (the survey areas of "Transit share by level of service", the cells of the Potential tab): the pointer shows what the dot is and where it lies,
 * a click keeps the card open with a button that closes the statistics and moves the map there, as the address search does (window.__goToPlace, map/scope_panel.py).
 * window.__dotCard(svg, near): near(x, y) in units of the viewBox -> the dot there or null: {x, y, color, text, lon, lat, where: text | promise, city}; without a position there is nothing to go to.
 * window.__placeText(lon, lat): promise of "neighbourhood, municipality · 6 km N", from places.json (web/area_names.py) of the place on show. */
(function () {
  'use strict';
  const files = {}, KM = 111.195, WAY = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
  const urlOf = () => {
    if (window.__placesUrl) return window.__placesUrl(); if (window.NATION_CFG) return window.NATION_CFG.area + 'places.json';
    const s = (window.SCORE_CFG || {}).scoring; return s ? s.replace(/scoring\.json.*$/, 'places.json') : null;
  };
  const load = (url) => files[url] || (files[url] = fetch(url).then((r) => (r.ok ? r.json() : null)).catch(() => null));
  window.__placeText = async function (lon, lat, of) {   // of: the places.json of another place
    const url = of || urlOf(), F = url && await load(url); if (!F) return '';
    const c = Math.cos(lat * Math.PI / 180); let best = -1, bd = 25;   // the nearest place, up to 5 km away
    for (let i = 0; i < F.lon.length; i++) { const x = (F.lon[i] - lon) * c * KM, y = (F.lat[i] - lat) * KM, d = x * x + y * y; if (d < bd) { bd = d; best = i; } }
    const parts = best < 0 ? [] : [...new Set([F.name[best], F.town[best] >= 0 ? F.towns[F.town[best]] : ''])].filter(Boolean); let text = parts.join(', ');
    if (F.centre) { const x = (lon - F.centre[0]) * c * KM, y = (lat - F.centre[1]) * KM, km = Math.hypot(x, y); if (km >= 1) text += (text ? ' · ' : '') + Math.round(km) + ' km ' + WAY[(Math.round(Math.atan2(x, y) / Math.PI * 4) + 8) % 8]; }
    return text;
  };
  const mine = () => ((/([^/]+)\/scoring\.json/.exec((window.SCORE_CFG || {}).scoring || '') || [])[1]), KEEP = 'dotcard-go';
  function go(q, where) {
    if (window.__goToDot) return window.__goToDot(q.lon, q.lat, where, q.city);
    if (q.city && mine() && q.city !== mine()) {   // a dot of another city: in the map of that city
      let up = null; try { up = window.parent !== window && window.parent.__goToDot; } catch (e) { /* another site */ }
      if (up) return up(q.lon, q.lat, where, q.city);
      sessionStorage.setItem(KEEP, JSON.stringify([q.city, q.lon, q.lat, where])); location.href = '../' + q.city + '/map.html'; return;
    }
    close();
    if (window.__goToPlace) window.__goToPlace(q.lon, q.lat, where);
  }
  (function arrive(n) {   // opened from the dot of another city's page
    let a = null; try { a = JSON.parse(sessionStorage.getItem(KEEP)); } catch (e) { return; } if (!a || n > 400) return;
    if (mine() && window.__goToPlace && window.__mainMap && window.__mainMap.loaded()) { sessionStorage.removeItem(KEEP); if (a[0] === mine()) window.__goToPlace(a[1], a[2], a[3]); } else setTimeout(() => arrive(n + 1), 250);
  })(0);
  const close = () => { const p = document.getElementById('statsPanel'), b = document.getElementById('statsButton'); if (p && b && p.style.display !== 'none') b.click(); };
  /* A row of the ranking: the function that closes the statistics and moves the map there, or null. On a nation-wide map its place (scope_panel.py), on the maps of the cities the map of that city. */
  window.__goToRow = (level, row) => {
    if (row.id == null && level !== 'state') return null;
    if (window.__scopeGoTo) { const f = window.__scopeGoTo(level, level === 'state' ? row.state : row.id); return f ? () => { close(); f(); } : null; }
    const id = String(row.id); if (window.__goToCity) return () => { close(); window.__goToCity(id); };
    if (!mine()) return null;
    if (id !== mine()) return () => { let up = null; try { up = window.parent !== window && window.parent.__goToCity; } catch (e) { /* another site */ } if (up) up(id); else location.href = '../' + id + '/map.html'; };
    return () => {
      close(); const m = window.__mainMap, s = m.getStyle().sources, b = Object.keys(s).filter((k) => k.startsWith('hexagons:')).map((k) => s[k].bounds).filter(Boolean); if (!b.length) return;
      m.fitBounds([[Math.min(...b.map((x) => x[0])), Math.min(...b.map((x) => x[1]))], [Math.max(...b.map((x) => x[2])), Math.max(...b.map((x) => x[3]))]], { padding: 60, duration: 900 });
    };
  };
  window.__dotCard = function (svg, near) {
    const box = svg.parentNode, W = svg.viewBox.baseVal.width, NS = 'http://www.w3.org/2000/svg'; box.style.position = 'relative';
    const ring = document.createElementNS(NS, 'circle'); [['r', 4.5], ['fill', 'none'], ['stroke-width', 2], ['visibility', 'hidden'], ['pointer-events', 'none']].forEach(([k, v]) => ring.setAttribute(k, v)); svg.appendChild(ring);
    const tip = document.createElement('div'); tip.dataset.tip = ''; tip.setAttribute('translate', 'no');
    tip.style.cssText = 'display:none;position:absolute;pointer-events:none;background:rgba(25,32,42,.94);color:#fff;font:11.5px/1.35 system-ui,sans-serif;padding:5px 8px;border-radius:6px;z-index:3;width:max-content;max-width:230px'; box.appendChild(tip);
    let kept = false, turn = 0, shown = null;
    const hide = () => { kept = false; shown = null; turn++; tip.style.display = 'none'; tip.style.pointerEvents = 'none'; ring.setAttribute('visibility', 'hidden'); };
    const at = (ev) => { const r = svg.getBoundingClientRect(), k = W / r.width; return near((ev.clientX - r.left) * k, (ev.clientY - r.top) * k); };
    function show(q, keep) {
      const key = q.x + ' ' + q.y + ' ' + q.text; if (!keep && key === shown) return; shown = key; const me = ++turn, k = W / svg.getBoundingClientRect().width * (svg.currentCSSZoom || 1);   // units per CSS pixel of the box
      ring.setAttribute('cx', q.x); ring.setAttribute('cy', q.y); ring.setAttribute('stroke', q.color); ring.setAttribute('visibility', 'visible');
      tip.textContent = ''; const a = document.createElement('div'), w = document.createElement('div'); a.textContent = q.text; w.style.opacity = '.85'; tip.append(a, w); let where = '';
      const place = () => { const left = q.x > W / 2, y = q.y / k, h = tip.offsetHeight; tip.style.left = left ? '' : q.x / k + 10 + 'px'; tip.style.right = left ? (W - q.x) / k + 10 + 'px' : ''; tip.style.top = Math.max(0, y - h - 4) + 'px'; };
      kept = !!keep; tip.style.pointerEvents = keep ? 'auto' : 'none'; tip.style.display = 'block';
      if (keep && q.lon != null) {
        const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Go to'; b.setAttribute('translate', 'yes'); b.style.cssText = 'display:block;margin-top:5px;min-height:28px;padding:0 12px;border:0;border-radius:14px;background:#2b6cb0;color:#fff;font:600 12px system-ui,sans-serif;cursor:pointer';
        b.addEventListener('click', (e) => { e.stopPropagation(); hide(); go(q, where); }); tip.appendChild(b);
      }
      place(); Promise.resolve(typeof q.where === 'function' ? q.where() : q.where).then((t) => { if (me !== turn || !t) return; where = t; w.textContent = t; place(); });
    }
    svg.addEventListener('pointermove', (ev) => { if (kept) return; const q = at(ev); svg.style.cursor = q && q.lon != null ? 'pointer' : ''; if (q) show(q); else hide(); });
    svg.addEventListener('pointerleave', () => { if (!kept) hide(); });
    svg.addEventListener('click', (ev) => { const q = at(ev); if (q && q.lon != null) { ev.stopPropagation(); show(q, true); } else hide(); }, true);   // before the curves, which a click brings to the front
  };
})();
