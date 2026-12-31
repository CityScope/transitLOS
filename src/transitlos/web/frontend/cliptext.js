/* The complete text of whatever the page cuts short ("…"): shown at the pointer while it is over the text, and for a moment after a tap. Works for every text of the page, now and later: nothing to register. */
(function () {
  'use strict';
  let tip = null, on = null, timer = 0;
  function cut(e, tap) {   // the element, or the nearest one around it, whose text does not fit
    const own = e.closest && e.closest('[data-own-tip]'); if (own && (tap || own.querySelector(own.dataset.ownTip))) return null;   // a list whose rows open their own card on a tap
    for (let n = e, i = 0; n && n.nodeType === 1 && n !== document.body && i < 5; n = n.parentElement, i++) {
      if (n.id === 'clipText' || n.tagName === 'SELECT' && !n.selectedOptions[0]) return null;
      const s = getComputedStyle(n), over = n.tagName === 'SELECT' ? wide(n, s) : (s.textOverflow === 'ellipsis' && s.overflowX !== 'visible' && n.scrollWidth > n.clientWidth + 1) || (s.webkitLineClamp !== 'none' && n.scrollHeight > n.clientHeight + 2);
      if (over) return n;
    }
    return null;
  }
  let pen = null; function wide(n, s) { pen = pen || document.createElement('canvas').getContext('2d'); pen.font = s.fontWeight + ' ' + s.fontSize + ' ' + s.fontFamily; return pen.measureText(n.selectedOptions[0].textContent.trim()).width > n.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight); }
  const text = (n) => (n.tagName === 'SELECT' ? n.selectedOptions[0].textContent : n.innerText || n.textContent || '').trim().replace(/\s*\n\s*/g, ' ');
  function hide() { clearTimeout(timer); on = null; if (tip) tip.style.display = 'none'; }
  function show(n, x, y) {
    const t = text(n); if (!t) return;
    if (!tip) { tip = document.createElement('div'); tip.id = 'clipText'; tip.setAttribute('role', 'tooltip'); tip.style.cssText = 'position:fixed;z-index:200000;max-width:min(340px,calc(100vw - 16px));background:#1f2933;color:#fff;font:13px/1.35 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:5px 9px;border-radius:7px;box-shadow:0 2px 10px rgba(0,0,0,.3);pointer-events:none;overflow-wrap:anywhere'; document.body.appendChild(tip); }
    on = n; if (n.title && n.title.trim() === t) n.removeAttribute('title');   // not twice
    tip.textContent = t; tip.style.display = 'block'; const z = tip.currentCSSZoom || 1, w = tip.offsetWidth * z, h = tip.offsetHeight * z; tip.style.left = Math.max(8, Math.min(innerWidth - w - 8, x - w / 2)) / z + 'px'; tip.style.top = (y + 18 + h > innerHeight - 4 ? Math.max(4, y - h - 14) : y + 18) / z + 'px';
  }
  document.addEventListener('pointerover', (e) => { if (e.pointerType === 'touch' || !e.target.closest || e.target.tagName === 'CANVAS') { if (on && e.pointerType !== 'touch') hide(); return; } const n = cut(e.target); if (n === on) return; hide(); if (n) show(n, e.clientX, e.clientY); }, true);
  document.addEventListener('pointerout', (e) => { if (on && e.pointerType !== 'touch' && !on.contains(e.relatedTarget)) hide(); }, true);
  document.addEventListener('click', (e) => { if (!matchMedia('(hover: none)').matches) return hide(); hide(); const n = e.target.closest ? cut(e.target, true) : null; if (n) { show(n, e.clientX, e.clientY - 44); timer = setTimeout(hide, 2500); } }, true);
  document.addEventListener('scroll', hide, true);
})();
