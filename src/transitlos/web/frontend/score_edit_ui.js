/* The look and the small parts of the map editor (score_edit.js): its style, the card that shows a line or a stop inside the panel, the number fields with − and + and the search of a line. */
(function () {
  'use strict';
  const I = (d) => '<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">' + d + '</svg>';
  const ICON = {
    select: I('<path d="M5 3l10 7-4.6.9L13 16l-2.2 1-2.5-5L5 15z"/>'), draw: I('<circle cx="4" cy="15" r="2"/><circle cx="16" cy="5" r="2"/><path d="M5.5 13.6C8 11 8 9 10 9s2 1 4.4-2.6"/>'), stops: I('<path d="M3 10h14"/><circle cx="6" cy="10" r="2.2" fill="#fff"/><circle cx="14" cy="10" r="2.2" fill="#fff"/>'),
    undo: I('<path d="M7 5L3.5 8.5 7 12M4 8.5h8a4 4 0 010 8H9"/>'), save: I('<path d="M10 3v9M6.5 8.5L10 12l3.5-3.5M4 16h12"/>'), load: I('<path d="M10 12V3M6.5 6.5L10 3l3.5 3.5M4 16h12"/>'), back: I('<path d="M12 4l-6 6 6 6"/>'), close: I('<path d="M5 5l10 10M15 5L5 15"/>'),
    bin: I('<path d="M4 6h12M8 6V4h4v2M6 6l1 10h6l1-10"/>'), again: I('<path d="M15.5 10a5.5 5.5 0 11-2-4.3M14 3v3.4h-3.4"/>'),
  };
  const P = '#scoreEditPanel';
  const CSS = `
${P}{position:absolute;z-index:1001;left:10px;top:52px;width:320px;max-width:calc(100vw - 20px);box-sizing:border-box;max-height:calc(100vh - 70px);display:flex;flex-direction:column;background:#fff;border-radius:12px;box-shadow:0 2px 14px rgba(20,30,45,.24);font:13px/1.35 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:#1f2933;overflow:hidden}
${P} *{box-sizing:border-box}
${P} .fe-h{display:flex;align-items:center;gap:6px;padding:8px 8px 6px 14px;font-weight:700;font-size:14px;min-height:44px}${P} .fe-h>span{flex:1;min-width:0}
${P} #feBody,${P} #feDetail{overflow:auto;padding:0 12px 10px;overscroll-behavior:contain}${P} #feDetail:empty{display:none}
${P} button{font:inherit;color:inherit;border:1px solid rgba(110,125,145,.45);background:transparent;border-radius:8px;min-height:32px;padding:4px 10px;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:6px}
${P} button:hover:not(:disabled){background:rgba(110,125,145,.14)}${P} button:disabled{opacity:.4;cursor:default}
${P} button:focus-visible,${P} input:focus-visible,${P} select:focus-visible{outline:2px solid #2b6cb0;outline-offset:1px}
${P} button.fe-i{border:0;width:34px;min-width:34px;padding:0}${P} button.fe-main{background:#2b6cb0;border-color:#2b6cb0;color:#fff;font-weight:600}${P} button.fe-main:hover:not(:disabled){background:#24598f}
${P} .fe-seg{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:3px;padding:3px;border-radius:10px;background:rgba(110,125,145,.16);margin:0 0 8px}
${P} .fe-seg button{border:0;border-radius:8px;min-height:32px;padding:4px 6px;font-size:12.5px;font-weight:500}${P} .fe-seg.big button{flex-direction:column;gap:1px;min-height:48px}
${P} .fe-seg button.on{background:#fff !important;color:#1f5fa8;box-shadow:0 1px 3px rgba(20,30,45,.25)}
${P} .fe-row{display:flex;gap:6px;margin:8px 0;align-items:center}${P} .fe-row>button{flex:1}${P} .fe-row>button.fe-i{flex:none}
${P} .fe-f{display:grid;grid-template-columns:1fr auto;align-items:center;gap:8px;margin:6px 0}
${P} input[type=text],${P} input[type=search],${P} select{font:inherit;color:inherit;height:32px;border:1px solid rgba(110,125,145,.5);border-radius:8px;background:transparent;padding:0 9px;min-width:0}
${P} input[type=color]{width:40px;height:32px;border:0;background:none;padding:0}
${P} .fe-step{display:inline-grid;grid-template-columns:32px 52px 32px;border:1px solid rgba(110,125,145,.5);border-radius:8px;overflow:hidden}${P} .fe-step button{border:0;border-radius:0;min-height:30px;padding:0;font-size:17px}
${P} .fe-step input{border:0;width:52px;text-align:center;font:inherit;color:inherit;background:transparent;-moz-appearance:textfield}${P} .fe-step input::-webkit-inner-spin-button{display:none}
${P} .fe-find{position:relative;margin:0 0 6px}${P} .fe-find input{width:100%}${P} .fe-find .fe-res{max-height:190px;overflow:auto}
.fe-b{display:inline-block;padding:1px 7px;border-radius:6px;color:#fff;font-weight:700;font-size:12px;cursor:pointer;white-space:nowrap;max-width:150px;overflow:hidden;text-overflow:ellipsis;vertical-align:middle}
${P} .fe-list>div,${P} .fe-res>div,${P} .fe-pick>div{display:flex;align-items:center;gap:8px;min-height:36px;padding:3px 4px;border-top:1px solid rgba(110,125,145,.2);cursor:pointer}${P} .fe-list>div>span,${P} .fe-pick span.fe-t{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis}
${P} .fe-list>div:hover,${P} .fe-res>div:hover,${P} .fe-pick>div:hover{background:rgba(110,125,145,.12)}
${P} table{border-collapse:collapse;width:100%;margin:4px 0}${P} th{font-weight:500;font-size:11px;opacity:.75;text-align:center;padding:2px}${P} td{padding:3px 2px;border-top:1px solid rgba(110,125,145,.2);text-align:center}${P} td:first-child{text-align:left;max-width:92px}
${P} td input[type=number]{width:50px;height:30px;text-align:center;font:inherit;color:inherit;border:1px solid rgba(110,125,145,.5);border-radius:7px;background:transparent;-moz-appearance:textfield}${P} td input::-webkit-inner-spin-button{display:none}${P} td select{width:62px;height:30px;padding:0 2px}
${P} .fe-off td{opacity:.5;text-decoration:line-through}${P} .fe-off td:last-child{opacity:1}${P} .fe-ed td:first-child{box-shadow:inset 3px 0 #e0a100;padding-left:7px}${P} .fe-all td{background:rgba(43,108,176,.09)}
${P} .fe-foot{display:flex;gap:4px;padding:6px 8px;border-top:1px solid rgba(110,125,145,.22)}${P} .fe-foot button{border:0;flex:1;font-size:12px;padding:4px}
#scoreEditTip{position:absolute;z-index:1002;pointer-events:none;background:rgba(255,255,255,.96);border-radius:7px;box-shadow:0 1px 5px rgba(20,30,45,.3);padding:3px 7px;font:12px system-ui,sans-serif;color:#1f2933;max-width:260px}
body.scoreEditing #statsPanel{display:none !important}
html.mapdark ${P},html.mapdark #scoreEditTip{filter:invert(.92) hue-rotate(180deg)}
.ptlos-mobile.ptlos-editing ${P}${P}{top:auto !important;bottom:0 !important;left:0 !important;right:0 !important;width:100vw !important;max-width:100vw !important;max-height:46vh !important;border-radius:16px 16px 0 0 !important;overflow:hidden !important;padding-bottom:env(safe-area-inset-bottom) !important}
.ptlos-mobile ${P} button{min-height:42px;font-size:15px}.ptlos-mobile ${P} .fe-seg.big button{min-height:50px;font-size:13px}.ptlos-mobile ${P} button.fe-i{width:44px;min-width:44px}.ptlos-mobile ${P} .fe-foot button{font-size:13px}
.ptlos-mobile ${P} input,.ptlos-mobile ${P} select{font-size:16px !important;height:42px !important}.ptlos-mobile ${P} .fe-step{grid-template-columns:46px 60px 46px}.ptlos-mobile ${P} .fe-step input{width:60px}.ptlos-mobile ${P} td input[type=number]{width:62px}.ptlos-mobile ${P} td select{width:86px}.ptlos-mobile ${P} td:first-child{max-width:110px}`;
  function style() { if (document.getElementById('scoreEditStyle')) return; const st = document.createElement('style'); st.id = 'scoreEditStyle'; st.textContent = CSS; document.head.appendChild(st); }
  /* what a line or a stop shows: a part of the panel with the calls of a map popup, so the same code fills it */
  function Card() { this.f = []; this.at = null; this.box = document.getElementById('feDetail'); }
  Card.prototype = {
    setLngLat(p) { this.at = p; return this; }, getLngLat() { return this.at; }, addTo() { Card.open = this; this.show(true); return this; },
    setHTML(h) { this.box = document.getElementById('feDetail'); if (this.box) { const t = this.box.scrollTop; this.box.innerHTML = '<div class="fe-row" style="margin:0 0 4px"><button class="fe-i" data-close title="Back">' + ICON.back + '</button><div class="fe-cap" style="flex:1;min-width:0"></div></div>' + h;
      const hd = this.box.querySelector('.fe-head'); if (hd) this.box.querySelector('.fe-cap').appendChild(hd); this.box.querySelector('[data-close]').addEventListener('click', (e) => { e.stopPropagation(); this.remove(); }); this.box.scrollTop = t; } return this; },
    getElement() { return this.box; }, on(e, fn) { if (e === 'close') this.f.push(fn); return this; },
    show(v) { const b = document.getElementById('feBody'); if (b) b.style.display = v ? 'none' : ''; },
    remove() { if (Card.open !== this) return; Card.open = null; if (this.box) this.box.innerHTML = ''; this.show(false); this.f.forEach((fn) => fn()); },
  };
  const step = (attrs, val, by, min) => '<span class="fe-step"><button type="button" data-by="-' + by + '" aria-label="−">−</button><input type="number" inputmode="decimal" min="' + min + '" step="' + by + '" ' + attrs + ' value="' + val + '"><button type="button" data-by="' + by + '" aria-label="+">+</button></span>';
  function bindSteps(el) {
    el.querySelectorAll('.fe-step button').forEach((b) => b.addEventListener('click', (e) => { e.stopPropagation(); const i = b.parentNode.querySelector('input'), v = Math.max(+i.min, Math.round(((+i.value || 0) + (+b.dataset.by)) * 10) / 10); if (v === +i.value) return; i.value = v; i.dispatchEvent(new Event('change', { bubbles: true })); }));
  }
  const seg = (items, cur, attr, cls) => '<div class="fe-seg ' + (cls || '') + '" role="group">' + items.map(([v, t, ic]) => '<button type="button" ' + attr + '="' + v + '" class="' + (String(v) === String(cur) ? 'on' : '') + '" aria-pressed="' + (String(v) === String(cur)) + '">' + (ic || '') + '<span>' + t + '</span></button>').join('') + '</div>';
  window.__scoreEditUI = { style, Card, ICON, step, bindSteps, seg };
})();
