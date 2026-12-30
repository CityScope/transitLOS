/* What the transit share is, told by a picture: of the trips by transit or motorized, the part by transit. A bus and a car at the ends of one bar that is full with the two of them; walking is not in it and has its
 * own thin bar, a part of all trips.
 *
 *   __modeSplit.icon                       the small bus | car that goes beside every "Transit share"
 *   __modeSplit.bar(share, walk)           the bar of a transit share (walk: the thin one under it, or nothing)
 *   __modeSplit.of(name)                   the icon that belongs to a column or a choice of a menu: transit share, walking, walking and cycling; '' for another
 *   __shareName(name)                      what a menu calls a transit share: observed (with the year of the survey) and predicted; under a scenario the base, the scenario and their difference
 * The menus that choose a column get the icon in their heading while a mode share is chosen. */
(function () {
  'use strict';
  if (window.__modeSplit) return;
  const BLUE = '#2b6cb0', GREY = '#a9b4c2', GREEN = '#3c9a5f';
  const svg = (w, d, h) => '<svg viewBox="0 0 ' + w + ' 16" width="' + w * (h || 12) / 16 + '" height="' + (h || 12) + '" aria-hidden="true" style="display:inline-block;vertical-align:-2px;flex:none">' + d + '</svg>';
  const BUS = (x) => '<path transform="translate(' + x + ' 0)" fill="' + BLUE + '" d="M3 1h8a2 2 0 0 1 2 2v9a1 1 0 0 1-1 1v1.5a.5.5 0 0 1-.5.5h-1a.5.5 0 0 1-.5-.5V13H4v1.5a.5.5 0 0 1-.5.5h-1a.5.5 0 0 1-.5-.5V13a1 1 0 0 1-1-1V3a2 2 0 0 1 2-2zm-.5 3v4h9V4zM4 9.6a1 1 0 1 0 0 2 1 1 0 0 0 0-2zm6 0a1 1 0 1 0 0 2 1 1 0 0 0 0-2z" fill-rule="evenodd"/>';
  const CAR = (x) => '<path transform="translate(' + x + ' 0)" fill="#7a8696" d="M4 4h8a1.5 1.5 0 0 1 1.4 1l1 2.6A2 2 0 0 1 15.5 9.4V13a.5.5 0 0 1-.5.5h-1.5a.5.5 0 0 1-.5-.5v-1H3v1a.5.5 0 0 1-.5.5H1a.5.5 0 0 1-.5-.5V9.4A2 2 0 0 1 1.6 7.6l1-2.6A1.5 1.5 0 0 1 4 4zm.2 1.3-.9 2.2h9.4l-.9-2.2zM3.5 8.8a1 1 0 1 0 0 2 1 1 0 0 0 0-2zm9 0a1 1 0 1 0 0 2 1 1 0 0 0 0-2z" fill-rule="evenodd"/>';
  const WALK = (x) => '<g transform="translate(' + x + ' 0)" fill="none" stroke="' + GREEN + '" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="2" r="1.2" fill="' + GREEN + '" stroke="none"/><path d="M5.8 5.2 5 9.3l2.4 2 .8 3.5M5 9.3l-.8 2.4L2.2 14.5M2.4 8l1-2.2 2.4-.6 1.7 2.2 1.9.6"/></g>';
  const BIKE = (x) => '<g transform="translate(' + x + ' 0)" fill="none" stroke="' + GREEN + '" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="4" cy="11" r="3"/><circle cx="14" cy="11" r="3"/><path d="M4 11l3-5h5l2 5M7 6l3 5 2-5M6 6h2M11.5 3.5h2L12 6"/></g>';
  const SPLIT = '<path d="M16 1v14" stroke="currentColor" stroke-opacity=".35" stroke-width="1"/>';
  const icon = svg(34, BUS(0) + SPLIT + CAR(18)), walk = svg(11, WALK(0)), active = svg(30, WALK(0) + BIKE(12));
  const style = () => { if (document.getElementById('msCss')) return; const s = document.createElement('style'); s.id = 'msCss';
    s.textContent = '.msb{display:block;height:7px;border-radius:3.5px;background:' + GREY + ';overflow:hidden;position:relative}.msb u{display:block;height:100%;width:var(--w);background:' + BLUE + ';box-shadow:1.5px 0 0 #fff}.msw{display:block;height:4px;border-radius:2px;background:rgba(110,125,145,.18);overflow:hidden}.msw u{display:block;height:100%;width:var(--w);background:' + GREEN + '}.msi{display:inline-block;margin-left:5px;white-space:nowrap}'; document.head.appendChild(s); };
  const part = (v) => Math.max(0, Math.min(100, 100 * v)).toFixed(1) + '%', known = (v) => v != null && isFinite(v);
  const thin = (v) => '<span class="msw"><u style="--w:' + part(v) + '"></u></span>';
  const bar = (v, w) => '<span class="msb"><u style="--w:' + part(v) + '"></u></span>' + (known(w) ? '<span style="display:block;height:2px"></span>' + thin(w) : '');
  const of = (k) => (/^(transit_share|transit|pred|predicted_transit_share|base_share|est_share|diff_share|share)$/.test(k) ? icon : /^walk_share$|walk_commute_share$/.test(k) ? walk : /^active_share$/.test(k) ? active : '');
  window.__modeSplit = { icon, walk, active, bus: svg(14, BUS(0), 13), car: svg(16, CAR(0), 13), bar, thin, of, style, axis: (x, y) => '<g transform="translate(' + x + ' ' + y + ') scale(.75)" color="#5c6875">' + BUS(0) + SPLIT + CAR(18) + '</g>' };
  /* the headings of the menus: "Color by", "Opacity by", "Circle size by", "Rank by" ... */
  const MENUS = ['colorBySelect', 'opacitySelect', 'circleFieldSelect', 'rkBy', 'nsShow', 'distBySelect', 'corrFieldSelect'];
  function heading(sel) {
    const b = sel.closest('.pnl-b'), t = b && b.querySelector('.pnl-t'); if (t) return { in: t, before: t.children[1] || null };     // the map's panel
    if (sel.parentNode && sel.parentNode.tagName === 'LABEL') return { in: sel.parentNode, before: sel };
    const ref = sel.closest('.__csel-wrap') || sel; if (ref.parentNode && ref.parentNode.tagName === 'LABEL') return { in: ref.parentNode, before: ref };
    let p = ref.previousElementSibling; while (p && !p.textContent.trim()) p = p.previousElementSibling; return p && !p.querySelector('select,input') ? { in: p, before: null } : null;
  }
  function mark() {
    MENUS.forEach((id) => { const sel = document.getElementById(id); if (!sel || !sel.offsetParent && !(sel.closest('.__csel-wrap') || {}).offsetParent) return; let k = sel.value; if (/^col:/.test(k) && window.__rkColumnName) k = window.__rkColumnName(+k.slice(4)) || k;
      const html = of(k), h = heading(sel); if (!h) return; const at = [...h.in.children].find((c) => c.classList.contains('msi'));
      if (!html) { if (at) at.remove(); return; } if (at) { if (at.dataset.k !== k) { at.dataset.k = k; at.innerHTML = html; } return; }
      style(); const e = document.createElement('span'); e.className = 'msi'; e.dataset.k = k; e.innerHTML = html; h.in.insertBefore(e, h.before); });
  }
  window.__shareName = (k) => {
    const s = window.__scenarioShown ? window.__scenarioShown() : null, y = (window.SCORE_CFG || window.NATION_CFG || {}).shareYear;
    if (k === 'transit_share') return 'Observed transit share' + (y ? ' (' + y + ')' : ''); if (k === 'base_share') return 'Base transit share'; if (k === 'diff_share') return 'Transit share difference';
    return !s ? 'Predicted transit share' : s.name ? s.name + ' scenario transit share' : 'Scenario transit share';
  };
  const name = () => ['opacitySelect', 'circleFieldSelect', 'overlaySelect', 'distBySelect', 'corrFieldSelect'].forEach((id) => { const o = (document.getElementById(id) || { querySelector: () => null }).querySelector('option[value="transit_share"]'), t = window.__shareName('transit_share'); if (o && o.dataset.src !== t) { o.dataset.src = t; o.textContent = t; const l = o.closest('select'); l.value = l.value; } });
  document.addEventListener('change', () => setTimeout(mark, 0), true); setInterval(() => { name(); mark(); }, 900);
})();
