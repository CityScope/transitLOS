/* The control panel of the map: every legend item sits under the control that sets it, so nothing is shown twice.
 *
 * The controls are those of the page (same elements, same ids, same listeners): they are moved into blocks, not rebuilt. A block is a title, its dropdown, its legend and, behind the small sliders
 * button, the settings that are changed rarely. What belongs to the look of the map (background, streets, extended census) is in a section that starts closed. On a phone the panel is a sheet
 * at the bottom of the screen, opened by the same button as before (mobile.js).
 */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id), I = (d, w) => '<svg viewBox="0 0 20 20" width="' + (w || 18) + '" height="' + (w || 18) + '" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">' + d + '</svg>';
  const ICON = {
    hexagons: I('<path d="M10 2.5 16.5 6.2v7.6L10 17.5 3.5 13.8V6.2z"/>'), circles: I('<circle cx="7" cy="11.5" r="4.5"/><circle cx="14.5" cy="6" r="2.5"/>'), census: I('<path d="M3 4.5 9 3l8 2-1 11-7 1-6-2z"/><path d="M9 3 8 17M3.5 10 16.5 10"/>'),
    buildings: I('<path d="M3 17V7l6-3v13M9 17V8h8v9M2 17h16M12 11h2M12 14h2M5.5 9.5v0M5.5 13v0"/>'), none: I('<circle cx="10" cy="10" r="6.5"/><path d="M5.5 14.5l9-9"/>'),
    sliders: I('<path d="M3 6h7M14 6h3M3 14h3M10 14h7"/><circle cx="12" cy="6" r="2"/><circle cx="8" cy="14" r="2"/>', 16), more: I('<path d="M5 8l5 5 5-5"/>', 14), close: I('<path d="M5 5l10 10M15 5L5 15"/>', 14),
  };
  const CSS = `
html:not(.ptlos-mobile):has(#layer-switcher.pnl:not([style*="display: none"])) #topBarAddressForm#topBarAddressForm{right:296px !important}
html:not(.ptlos-mobile) #topBarAddressForm{right:74px !important;bottom:22px !important}
.ptlos-mobile #topBarAddressForm{right:72px !important;bottom:calc(19px + env(safe-area-inset-bottom)) !important}
#layer-switcher.pnl{top:auto !important;bottom:20px !important;right:20px !important;width:264px !important;max-width:calc(100vw - 20px);box-sizing:border-box;padding:0 !important;border-radius:12px !important;box-shadow:0 2px 14px rgba(20,30,45,.22) !important;font:13px/1.35 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif !important;color:#1f2933;overflow:hidden auto !important;max-height:calc(100vh - 86px)}
.pnl #layer-switcher-head{display:flex !important;align-items:center;gap:6px;margin:0 !important;padding:8px 8px 8px 12px !important;position:sticky;top:0;background:inherit;z-index:3}
.pnl #layer-switcher-head>span{display:flex;gap:4px;margin-left:auto}
.pnl #layer-switcher-head button{width:28px !important;height:28px !important;border:0 !important;border-radius:7px !important;background:transparent !important;color:inherit !important;display:grid;place-items:center;cursor:pointer;padding:0 !important}
.pnl #layer-switcher-head button:hover,.pnl .pnl-set:hover{background:rgba(110,125,145,.18) !important}
.pnl .pnl-b{padding:9px 12px 11px;border-top:1px solid rgba(110,125,145,.22)}
.pnl .pnl-b[hidden]{display:none !important}
.pnl .pnl-t{display:flex;align-items:center;min-height:22px;font-weight:600;font-size:12px;margin-bottom:4px}
.pnl .pnl-t .pnl-set{margin-left:auto}
.pnl .pnl-set{width:28px;height:24px;border:0;border-radius:6px;background:transparent;color:inherit;opacity:.72;display:grid;place-items:center;cursor:pointer;padding:0}
.pnl .pnl-set[aria-expanded=true]{background:rgba(43,108,176,.16);color:#2b6cb0;opacity:1}
.pnl .pnl-x{display:none;padding-top:6px}.pnl .pnl-x.on{display:block}
.pnl .pnl-x label{display:block !important;margin:4px 0 !important;font-size:12px !important}
.pnl input[type=range]{width:100% !important;height:20px !important;margin:2px 0 !important;accent-color:#2b6cb0}
.pnl .pnl-seg{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:3px;padding:3px;border-radius:9px;background:rgba(110,125,145,.16)}
.pnl .pnl-seg button{border:0;border-radius:7px;background:transparent;color:inherit;cursor:pointer;padding:5px 1px 4px;font-family:inherit;font-weight:500;font-size:9.5px;letter-spacing:-.1px;line-height:1.15;display:flex;flex-direction:column;align-items:center;gap:2px;min-width:0}
.pnl .pnl-seg button[aria-pressed=true]{background:#fff;color:#1f5fa8;box-shadow:0 1px 3px rgba(20,30,45,.25)}
.pnl .pnl-seg button>:not(svg):not(.pnl-n){display:none !important}
.pnl .__csel-wrap.__csel-has-none{display:grid !important;grid-template-columns:18px minmax(0,1fr);align-items:center;column-gap:8px}.pnl .__csel-wrap.__csel-has-none select{grid-column:1;grid-row:1}.pnl .__csel-wrap.__csel-has-none .__csel-on{grid-column:1;grid-row:1}.pnl .__csel-wrap.__csel-has-none .__csel-btn{grid-column:2;grid-row:1;width:100% !important;margin:0 !important}.pnl .__csel-wrap.__csel-has-none .__csel-on{width:18px !important;height:18px !important;margin:0 !important;accent-color:#2b6cb0}
.pnl .pnl-chips label{text-transform:none}.pnl .pnl-chips label::first-letter{text-transform:uppercase}
.pnl .pnl-chips{display:flex;flex-wrap:wrap;gap:5px}
.pnl .pnl-chips label{display:inline-flex !important;align-items:center;margin:0 !important;padding:4px 10px !important;border-radius:14px !important;border:1px solid rgba(110,125,145,.45) !important;background:transparent !important;font-size:12px !important;cursor:pointer;min-height:18px;opacity:.75}
.pnl .pnl-chips label:has(input:checked){background:#2b6cb0 !important;border-color:#2b6cb0 !important;color:#fff !important;opacity:1}
.pnl .pnl-chips label input{position:absolute;opacity:0;width:1px !important;height:1px !important;pointer-events:none}
.pnl .pnl-chips label:has(input:focus-visible),.pnl button:focus-visible,.pnl summary:focus-visible{outline:2px solid #2b6cb0;outline-offset:2px}
.pnl .__csel-wrap{width:100% !important;display:block !important}.pnl .__csel-btn{min-height:28px !important;border-radius:7px !important;font-size:12.5px !important;padding:5px 24px 5px 9px !important;box-sizing:border-box}
.pnl .pnl-l{margin-top:7px;font-size:11px}
.pnl .pnl-l>div{width:auto !important}
.pnl .pnl-l .pnl-s{font-weight:400 !important;font-size:11px !important;opacity:.8}
.pnl #circleLegend,.pnl #opacityLegend{margin:0 !important}
.pnl #circleLegend>div:first-child,.pnl #opacityLegend>div:first-child{display:none !important}
.pnl .pnl-card{margin:0 8px 9px;border:1.5px solid rgba(43,108,176,.5);border-radius:10px;overflow:hidden;background:rgba(43,108,176,.045)}.pnl .pnl-card>.pnl-b{padding:8px 9px 10px}.pnl .pnl-card .pnl-b+.pnl-b{border-top-color:rgba(110,125,145,.16)}
.pnl .pnl-ch{display:flex !important;width:100%;box-sizing:border-box;align-items:center;justify-content:space-between;padding:7px 9px 0;font-weight:650;font-size:12.5px;cursor:pointer}
.pnl .pnl-ch input{appearance:none;-webkit-appearance:none;width:32px;height:18px;margin:0;border-radius:9px;background:rgba(110,125,145,.5);position:relative;cursor:pointer;transition:background .15s}.pnl .pnl-ch input::after{content:"";position:absolute;left:2px;top:2px;width:14px;height:14px;border-radius:50%;background:#fff;transition:left .15s}.pnl .pnl-ch input:checked{background:#2b6cb0}.pnl .pnl-ch input:checked::after{left:16px}.pnl .pnl-ch input:focus-visible{outline:2px solid #2b6cb0;outline-offset:2px}
.pnl .pnl-card+.pnl-b{border-top:0;padding-top:2px}
.pnl .pnl-b:has(.colTypeRow){position:relative}.pnl .colTypeRow>:first-child:not(:last-child){position:absolute;top:7px;right:9px;flex:none;width:86px !important}.pnl .pnl-b:has(>.pnl-t .pnl-set) .colTypeRow>:first-child:not(:last-child){right:41px}.pnl .colTypeRow>:first-child:not(:last-child) .__csel-btn{min-height:22px !important;padding:2px 20px 2px 7px !important;font-size:11.5px !important}
.ptlos-mobile .pnl .colTypeRow>:first-child:not(:last-child){width:112px !important}.ptlos-mobile .pnl .pnl-b:has(>.pnl-t .pnl-set) .colTypeRow>:first-child:not(:last-child){right:58px}.ptlos-mobile .pnl .colTypeRow>:first-child:not(:last-child) .__csel-btn{min-height:32px !important;padding:6px 22px 6px 8px !important;font-size:14px !important}.ptlos-mobile .pnl .pnl-b:has(.colTypeRow)>.pnl-t{min-height:36px}
.ptlos-mobile .pnl .pnl-ch{min-height:36px;font-size:15px}.ptlos-mobile .pnl .pnl-ch input{width:44px;height:26px;border-radius:13px}.ptlos-mobile .pnl .pnl-ch input::after{width:22px;height:22px}.ptlos-mobile .pnl .pnl-ch input:checked::after{left:20px}
.pnl details summary{list-style:none;cursor:pointer;display:flex;align-items:center;font-weight:600;font-size:12px;min-height:22px}.pnl details summary::-webkit-details-marker{display:none}
.pnl details summary svg{margin-left:auto;transition:transform .15s}.pnl details[open] summary svg{transform:rotate(180deg)}
.pnl details label{font-size:12px !important;margin:6px 0 !important}
.pnl #layer-switcher-body>hr,.pnl #layer-switcher-body>br,.pnl .pnl-x br{display:none}
@media (prefers-reduced-motion:reduce){.pnl *{transition:none !important}}
.ptlos-mobile.ptlos-layers #layer-switcher.pnl{left:0 !important;right:0 !important;top:auto !important;bottom:0 !important;width:100vw !important;max-width:100vw !important;max-height:62vh !important;border-radius:16px 16px 0 0 !important;padding-bottom:env(safe-area-inset-bottom) !important}
.ptlos-mobile .pnl #layer-switcher-head button{width:44px !important;height:40px !important}
.ptlos-mobile .pnl .pnl-seg button{min-height:46px;justify-content:center;font-size:11.5px}
.ptlos-mobile .pnl .pnl-chips label{padding:9px 15px !important;font-size:14px !important;border-radius:20px !important}
.ptlos-mobile .pnl .pnl-set{width:44px;height:38px}.ptlos-mobile .pnl .__csel-btn{min-height:42px !important;font-size:15px !important;padding-top:11px !important}
.ptlos-mobile .pnl input[type=range]{height:34px !important}.ptlos-mobile .pnl details summary{min-height:38px}
.ptlos-mobile.ptlos-layers #statsButton,.ptlos-mobile.ptlos-layers #topBarAddressForm,.ptlos-mobile.ptlos-layers .maplibregl-ctrl-bottom-right{display:none !important}
html.pnl-dark #layer-switcher.pnl{color:#e6ebf1}html.pnl-dark .pnl .pnl-seg button[aria-pressed=true]{background:#33475f;color:#cfe4ff}`;
  const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html) e.innerHTML = html; return e; };
  const wrapOf = (sel) => sel && (sel.closest('.__csel-wrap') || sel);
  const labelOf = (input) => input && input.closest('label');
  function block(title, settings) {
    const b = el('div', 'pnl-b'), t = el('div', 'pnl-t'), s = el('span'); s.textContent = title; t.appendChild(s); b.appendChild(t); b.main = el('div'); b.appendChild(b.main); b.legend = el('div', 'pnl-l'); b.appendChild(b.legend);
    if (settings) {
      const x = el('div', 'pnl-x'), q = el('button', 'pnl-set', ICON.sliders); q.type = 'button'; q.title = 'Settings'; q.setAttribute('aria-label', 'Settings'); q.setAttribute('aria-expanded', 'false');
      q.onclick = () => q.setAttribute('aria-expanded', String(x.classList.toggle('on'))); t.appendChild(q); b.appendChild(x); b.more = x;
    }
    return b;
  }
  const put = (to, ...els) => els.forEach((e) => { if (e) to.appendChild(e); });
  function build() {
    const box = $('layer-switcher'), body = $('layer-switcher-body'), geo = $('baseGroupSelect'), col = $('colorBySelect'), size = $('circleFieldSelect'), op = $('opacitySelect'), leg = $('mapLegend');
    if (window.SCORE_CFG && (!col || !size)) return false;   // these two arrive a moment later on a page with scorings; a page without them has no such choice
    if (!box || !body || !geo || !op || !leg || !wrapOf(op).querySelector('.__csel-btn')) return false;
    document.head.appendChild(el('style', '', CSS)); box.classList.add('pnl');
    const head = $('layer-switcher-head'), tog = $('layer-controls-toggle'), x = $('layer-switcher-toggle'); head.querySelector('strong').textContent = 'Map'; x.innerHTML = ICON.close; if (tog) tog.style.display = 'none';
    // geometry: one tap, no list
    const seg = el('div', 'pnl-seg'); seg.setAttribute('role', 'group');
    const keyOf = (o) => (o.value === 'building' ? 'buildings' : ICON[o.value] ? o.value : 'none');   // by value: the texts are in the language of the page
    const NAME = { hexagons: 'Hexagons', circles: 'Circles', census: 'Census', buildings: 'Buildings', none: 'None' };
    // the layer of the cells, buildings or census areas: one card with its own switch
    const card = el('div', 'pnl-card'), ch = el('label', 'pnl-ch', '<span>Main layer</span><input type="checkbox" role="switch" id="mainLayerSwitch">'), onOff = ch.querySelector('input'); let lastGeo = null;
    const setGeo = (v) => { geo.value = v; geo.dispatchEvent(new Event('change', { bubbles: true })); sync(); };
    onOff.addEventListener('change', (e) => { e.stopPropagation(); const O = [...geo.options], off = O.find((o) => keyOf(o) === 'none'), on = O.find((o) => o.value === lastGeo) || O.find((o) => keyOf(o) !== 'none' && !o.disabled && !o.hidden); const to = onOff.checked ? on : off; if (to) setGeo(to.value); });
    const sync = () => { [...seg.children].forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.v === geo.value))); const o = geo.options[geo.selectedIndex], k = o ? keyOf(o) : 'none'; if (k !== 'none') lastGeo = geo.value; onOff.checked = k !== 'none'; bSize.hidden = k !== 'circles' || !size; bCol.hidden = bOp.hidden = k === 'none'; };
    const draw = () => { seg.textContent = ''; [...geo.options].forEach((o) => { const k = keyOf(o); if (k === 'none' || o.disabled || o.hidden) return; const b = el('button', '', ICON[k]); b.type = 'button'; b.dataset.v = o.value; const s = el('span', 'pnl-n'); s.textContent = NAME[k]; b.appendChild(s); b.onclick = () => setGeo(o.value); seg.appendChild(b); }); };
    // the legends, taken apart: ramp of the level of service, ramp of the stops, circles, opacity, potential
    const parts = [...leg.children], ramps = parts.map((e, k) => (/gradient/.test(e.getAttribute('style') || '') ? k - 1 : -1)).filter((k) => k >= 0), los = ramps.length ? ramps[0] : -1, st = ramps.length > 1 ? ramps[1] : -1;   // title, ramp, ends
    const group = (i) => { const g = el('div'); if (i >= 0) put(g, ...parts.slice(i, i + 3)); return g; };
    const gLos = group(los), gStop = group(st); if (gLos.firstChild) gLos.firstChild.style.display = 'none'; if (gStop.firstChild) gStop.firstChild.className = 'pnl-s';
    const bGeo = el('div', 'pnl-b'), bCol = block('Color'), bSize = block('Size', true), bOp = block('Opacity', true), bTr = el('div', 'pnl-b'), bPot = el('div', 'pnl-b'), bMap = el('div', 'pnl-b'), body2 = el('div');
    bGeo.style.borderTop = '0'; bGeo.style.paddingTop = '2px'; put(bGeo, seg);
    if (col) put(bCol.main, wrapOf(col)); else { const w = el('div', '', ''); w.textContent = 'Level of service'; put(bCol.main, w); } put(bCol.legend, gLos, $('colorByLegend'));
    if (size) put(bSize.main, wrapOf(size)); put(bSize.legend, $('circleLegend')); put(bSize.more, labelOf($('circleScaleSlider')) || $('circleScaleRow'));
    put(bOp.main, wrapOf(op)); put(bOp.legend, $('opacityLegend')); put(bOp.more, labelOf($('opacityContrastSlider')), labelOf($('shapeOpacitySlider')));
    const chips = el('div', 'pnl-chips'), chips2 = el('div', 'pnl-chips'), ov = $('overlay-controls');
    [...ov.querySelectorAll('label')].forEach((l) => { const i = l.querySelector('input'); if (!i) return; (/StopNames|RouteBadges/.test(i.id) ? chips2 : chips).appendChild(l); });
    const TAGS = { RouteBadges: 'Route tags', StopNames: 'Stop names' }; [...chips2.children].forEach((l) => { const i = l.querySelector('input'), w = TAGS[(/RouteBadges|StopNames/.exec(i.id) || [])[0]], c = [...l.childNodes].filter((q) => q.nodeType === 3 && q.textContent.trim()).pop(); if (w && c) c.textContent = w; });
    chips2.style.marginTop = '5px'; put(bTr, gStop);   // the ramp of the stops; the switches of stops, lines and modes are among the extras
    const pin = $('developmentCheckbox') || body.querySelector('input[value="development"]'), pot = labelOf(pin), chips3 = el('div', 'pnl-chips'); if (pot && pot.style.display !== 'none') { [...pot.childNodes].forEach((q) => { if (q !== pin) q.remove(); }); pot.append('Potential'); put(chips3, pot); put(bPot, chips3, $('devLegend')); } else bPot.hidden = true;
    // the area is chosen in the statistics panel; its twin stays among the hidden controls
    const det = el('details'), sum = el('summary'), ss = el('span'); ss.textContent = 'Background and extras'; put(sum, ss); sum.insertAdjacentHTML('beforeend', ICON.more); det.appendChild(sum); bMap.appendChild(det); const tt = el('div', 'pnl-s'); tt.textContent = 'Transit'; put(det, tt, chips); if (chips2.children.length) put(det, chips2);
    const bg = wrapOf($('basemapSelect')); if (bg) bg.style.marginTop = '14px'; put(det, bg, labelOf($('basemapOpacitySlider')), labelOf($('symbolSizeSlider')), labelOf($('extCensusLegendCheck')));
    [...body.querySelectorAll('label')].forEach((l) => { const i = l.querySelector('input'); if (i && l.style.display !== 'none' && !/radio/.test(i.type) && l.offsetHeight) det.appendChild(l); });   // streets and whatever a map adds
    const dl = () => { const d = $('layersDownload'); if (d && d.parentNode !== det) det.appendChild(d); const c = labelOf($('extCensusLegendCheck')); if (c && !det.contains(c)) det.insertBefore(c, d && d.parentNode === det ? d : null); };   // both arrive later
    dl(); setInterval(dl, 700);
    const CHIP = { ovStopsCheckbox: 'Stops', ovShowRoutesCheckbox: 'Routes', ovRoute_bus_Checkbox: 'Bus', ovRoute_tram_Checkbox: 'Tram', ovRoute_rail_Checkbox: 'Rail' };
    [...chips.children].forEach((l) => { const i = l.querySelector('input'), w = CHIP[i.id], c = [...l.childNodes].filter((q) => q.nodeType === 3 && q.textContent.trim()).pop(); if (w && c) c.textContent = w; });
    const rest = el('div'); rest.style.display = 'none'; put(rest, ...body.childNodes, $('legend-slot'));   // hidden twins the page's code still writes to
    if (![...geo.options].some((o) => keyOf(o) === 'none')) onOff.style.display = 'none'; put(card, ch, bGeo, bCol, bSize, bOp); put(body2, card, bPot, bTr, bMap); put(body, body2, rest); body.style.display = '';
    draw(); sync(); geo.addEventListener('change', sync); new MutationObserver(() => { draw(); sync(); }).observe(geo, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled', 'hidden'] });
    const losOn = () => { const T = window.__transit && window.__transit.routes, rt = $('ovShowRoutesCheckbox'); if (T && T.none && rt && rt.closest('label')) rt.closest('label').style.display = 'none';   /* no line of the place has a shape to draw */
      const o = col && col.options[col.selectedIndex]; gLos.style.display = !o || /^(|level_of_service)$/.test(o.value) ? '' : 'none'; bTr.hidden = !gStop.firstChild || !!($('ovStopsCheckbox') && !$('ovStopsCheckbox').checked); }; losOn(); setInterval(losOn, 600);
    x.onclick = (e) => { e.preventDefault(); e.stopImmediatePropagation(); if (document.documentElement.classList.contains('ptlos-mobile')) document.documentElement.classList.remove('ptlos-layers'); else { box.style.display = 'none'; open.style.display = ''; } };
    const open = el('button', '', I('<path d="M3 6l7-3 7 3-7 3zM3 10l7 3 7-3M3 14l7 3 7-3"/>', 20)); open.type = 'button'; open.id = 'pnlOpen'; open.title = 'Layers'; open.style.cssText = 'position:fixed;right:20px;bottom:20px;z-index:1000;width:42px;height:42px;border:0;border-radius:9px;background:#fff;color:#1f2933;box-shadow:0 1px 6px rgba(20,30,45,.35);display:none;place-items:center;cursor:pointer'; open.onclick = () => { box.style.display = ''; open.style.display = 'none'; }; document.body.appendChild(open);
    const dark = () => { const c = getComputedStyle(box).backgroundColor.match(/\d+/g) || [255]; document.documentElement.classList.toggle('pnl-dark', +c[0] < 110); }; dark(); setInterval(dark, 900);
    window.dispatchEvent(new CustomEvent('panelready')); return true;
  }
  let n = 0; const t = setInterval(() => { if (build() || ++n > 750) clearInterval(t); }, 40);
})();
