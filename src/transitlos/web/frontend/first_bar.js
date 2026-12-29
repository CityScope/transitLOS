/* The top bar of the default view, shown the moment the page exists (the figures were taken from the finished page); the live bar replaces it once the area has loaded. Not used when the user has saved goals of their own. */
(function () {
  const C = window.SCORE_CFG && SCORE_CFG.firstBar; if (!C || /nofirst/.test(location.search)) return;
  try { if (localStorage.getItem('transitlos.scenarios.goals.v1')) return; } catch (e) {}
  let n = 0;
  const t = setInterval(() => {
    const out = document.getElementById('topBarResults'), sel = document.getElementById('topBarScenarioSelect');
    if (out && sel) {
      clearInterval(t);
      if (!out.innerHTML.trim()) { sel.innerHTML = '<option value="base" selected>' + C.name + '</option>'; out.innerHTML = C.html; }
    } else if (++n > 400) clearInterval(t);
  }, 10);
})();

/* Phone first view: the whole area inside the narrow screen (the saved centre and zoom are made for a wide window). */
(function () {
  if (window.innerWidth >= 700 || /[#&?]map=|[?&]nofit/.test(location.href)) return;
  let n = 0, moved = false, on = null;
  const t = setInterval(() => {
    const m = window.__mainMap; n++; if (m && m.on && on !== m) { on = m; m.on('movestart', (e) => { if (e.originalEvent) moved = true; }); }
    if (moved) return clearInterval(t);   // the reader has moved the map already
    if (n > 200) return clearInterval(t);
    if (!m || !m.getStyle) return;
    const s = m.getStyle(); if (!s || !s.sources) return;
    const src = Object.keys(s.sources).filter(k => k.indexOf('hexagons:') === 0).map(k => s.sources[k].bounds).filter(Boolean);
    if (!src.length) return;
    clearInterval(t);
    const b = src.reduce((a, c) => [Math.min(a[0], c[0]), Math.min(a[1], c[1]), Math.max(a[2], c[2]), Math.max(a[3], c[3])]);
    m.fitBounds([[b[0], b[1]], [b[2], b[3]]], {padding: {top: 90, bottom: 70, left: 10, right: 10}, duration: 0});
  }, 50);
})();
