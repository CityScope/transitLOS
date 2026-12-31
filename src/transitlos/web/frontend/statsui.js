/* The look of the statistics panel, the button bar, the top bar and the address search, the same as the control panel (panel.js) and the cards (mapcards.js).
 *
 * The statistics panel keeps its elements and listeners; they are dressed, and the settings that are changed rarely (weights, aggregation, comparison...) go behind the sliders button of the header, so a tab
 * starts with its two or three main choices and then its result. A dot on the button says that one of the settings behind it is not the usual one.
 */
(function () {
  'use strict';
  const I = (d, w) => '<svg viewBox="0 0 20 20" width="' + (w || 18) + '" height="' + (w || 18) + '" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">' + d + '</svg>';
  const ICON = { sliders: I('<path d="M3 6h7M14 6h3M3 14h3M10 14h7"/><circle cx="12" cy="6" r="2"/><circle cx="8" cy="14" r="2"/>'), close: I('<path d="M5 5l10 10M15 5L5 15"/>', 16), chart: I('<path d="M3 17h14M5.5 17v-6M10 17V4M14.5 17V8"/>', 20) };
  const KEEP = ['rkBy', 'corTargetSelect', 'corMeasureSelect', 'nsShow', 'nsScen', 'distBySelect', 'distMainSelect', 'regFieldSelect', 'scorePreset', 'scoreFnSel'];   // what the plot shows: stays when the settings are folded
  const C = 'rgba(110,125,145,', P = '#statsPanel#statsPanel';
  const CSS = `
${P}{font:13px/1.4 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif !important;color:#1f2933;border-radius:14px !important;box-shadow:0 4px 22px rgba(20,30,45,.26) !important;padding:0 14px 12px !important;box-sizing:border-box}
${P} *{font-family:inherit !important}
${P} #suHead{display:flex;align-items:center;gap:4px;margin:0 -8px 0 0;padding:8px 0 2px}${P} #suHead b{flex:1;font-size:15px;font-weight:650}
${P} #suHead button{width:32px;height:32px;border:0;border-radius:8px;background:none;color:inherit;display:grid;place-items:center;cursor:pointer;position:relative;opacity:.75}${P} #suHead button:hover{background:${C}.16);opacity:1}
${P} #suSet[aria-expanded=true]{background:rgba(43,108,176,.15);color:#1f5fa8;opacity:1}${P} #suSet[hidden]{display:none}${P} #suSet.dot::after{content:"";position:absolute;right:5px;top:5px;width:7px;height:7px;border-radius:50%;background:#d9730d}
${P} #statsTabRow{display:flex !important;flex-wrap:nowrap !important;gap:0 !important;overflow-x:auto !important;margin:0 -14px 10px !important;padding:0 8px;border-bottom:1px solid ${C}.25);scrollbar-width:none;flex:none}
${P} #statsTabRow::-webkit-scrollbar{display:none}
${P} #statsTabRow .statsTabBtn{flex:0 0 auto !important;border:0 !important;border-radius:0 !important;background:none !important;box-shadow:none !important;color:inherit !important;opacity:.7;font-size:13px !important;font-weight:500 !important;padding:8px 9px 9px !important;white-space:nowrap !important;position:relative;cursor:pointer}
${P} #statsTabRow .statsTabBtn:hover{opacity:1}${P} #statsTabRow .statsTabBtn.active{color:#1f5fa8 !important;opacity:1;font-weight:650 !important}${P} #statsTabRow .statsTabBtn.active::after{content:"";position:absolute;left:8px;right:8px;bottom:0;height:3px;border-radius:3px 3px 0 0;background:#2b6cb0}
${P} .su-f>label,${P} label.su-f{font-size:12px !important;color:inherit}${P} .su-f .__csel-wrap{margin-top:1px}
${P}.su-closed div.compareWithWrap.su-more:not([style*=none]),${P}.su-closed .su-more,${P}.su-closed .su-row0{display:none !important}${P} div.compareWithWrap:not([style*=none]){display:flex !important}${P} .su-pair{display:flex;gap:8px;align-items:flex-end}${P} .su-pair>*{flex:1 1 0;min-width:0;margin:0 !important}${P} .statsTabPanel>div:has(>.su-f),${P} .statsTabPanel>div:has(>label.su-f){gap:6px !important;margin-bottom:5px !important}
${P} .__csel-btn{min-height:28px !important;border:1px solid ${C}.45) !important;border-radius:8px !important;font-size:12.5px !important;padding:5px 24px 4px 9px !important;box-sizing:border-box;line-height:1.3;background-color:transparent}
${P} .__csel-btn:hover{border-color:${C}.8) !important}
${P} button:not(.statsTabBtn):not(#suHead button):not(.colInfoBtn):not([role=radio]){border-radius:8px !important}
${P} #rkScnBox button,${P} #scoreScnCfg button,${P} #statsTab button:not(.__csel-btn){border:1px solid ${C}.45);background:none;color:inherit;min-height:30px;padding:3px 12px;font-size:12.5px;cursor:pointer}${P} #rkScnBox button:hover,${P} #scoreScnCfg button:hover,${P} #statsTab button:hover{background:${C}.13)}
${P} #rkScnBox table{font-size:13px !important}${P} #rkScnBox td{padding:3px 4px 3px 0 !important}${P} #rkScnBox .scnBlk{padding:12px 0 !important}
${P} input[type=number],${P} input[type=search],${P} input[type=text]{border:1px solid ${C}.45);border-radius:8px;min-height:32px;padding:4px 10px;font-size:13px !important;background:transparent;color:inherit;box-sizing:border-box}${P} input:disabled{opacity:.6}
${P} input[type=number]{width:70px !important;text-align:right}${P} input[type=range],${P} input[type=checkbox]{accent-color:#2b6cb0}
${P} .compareWithBtn{min-height:32px;background:${C}.1) !important;border:0 !important;font-size:12.5px !important}
${P} #rkList{border:0 !important}${P}:has(#citMoney) label:has(#rkMoney,#rkMoneyScore){display:none !important}${P} #rkSpacer>[data-i]>div:first-child{font-size:12.5px !important;color:inherit !important}
${P} th{font-weight:600}${P} button:focus-visible,${P} input:focus-visible,${P} .__csel-btn:focus-visible{outline:2px solid #2b6cb0;outline-offset:1px}
#statsButton#statsButton{width:42px !important;height:42px !important;border-radius:12px !important;color:#1f5fa8;box-shadow:0 2px 10px rgba(20,30,45,.25) !important}#statsButton:hover{background:#eef4fb !important}
#top-center-bar#top-center-bar{border-radius:12px !important;box-shadow:0 2px 14px rgba(20,30,45,.2) !important;font:13px/1.35 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif !important;color:#1f2933}#top-center-bar .__csel-btn,#top-center-bar #topBarResults{font-family:inherit !important;font-size:13px !important}
#topBarAddressForm#topBarAddressForm{border-radius:12px !important;box-shadow:0 2px 14px rgba(20,30,45,.2) !important;padding:4px !important}#topBarAddressForm input,#topBarAddressForm button{font:13px system-ui,-apple-system,"Segoe UI",Roboto,sans-serif !important;min-height:30px;border-radius:9px !important}
#topBarAddressForm input{background:transparent !important;padding:3px 10px !important}#topBarAddressForm button[type=submit]{padding:3px 13px !important}#topBarAddressForm>div{border-radius:12px !important;top:auto !important;bottom:100%;margin:0 0 6px !important}
.maplibregl-ctrl-top-left .maplibregl-ctrl-group{border-radius:12px !important;overflow:hidden;box-shadow:0 2px 14px rgba(20,30,45,.2) !important}
.ptlos-mobile ${P}{padding:0 14px calc(12px + env(safe-area-inset-bottom)) !important;border-radius:18px 18px 0 0 !important}.ptlos-mobile ${P} #sheetHandle{margin:0 !important;top:0 !important;background:transparent !important;position:relative !important}
.ptlos-mobile ${P} #suHead{padding-top:0}.ptlos-mobile ${P} #suHead button{width:44px;height:40px}.ptlos-mobile ${P} #statsTabRow .statsTabBtn{min-height:44px;font-size:15px !important;padding:8px 12px !important}
.ptlos-mobile ${P} .__csel-btn{min-height:42px !important;font-size:15px !important;padding-top:11px !important}.ptlos-mobile ${P} #rkScnBox button{min-height:42px}.ptlos-mobile ${P} input[type=number]{min-height:42px;width:78px !important}
.ptlos-mobile ${P} .__csel-btn{white-space:nowrap !important;overflow:hidden !important;text-overflow:ellipsis !important;min-height:38px !important;padding:9px 24px 8px 10px !important}.ptlos-mobile ${P} label:has(.__csel-wrap),.ptlos-mobile ${P} .__csel-wrap{min-width:0}
.ptlos-mobile ${P} .statsTabPanel{max-height:calc(56vh - 116px - env(safe-area-inset-bottom)) !important;max-height:calc(56dvh - 116px - env(safe-area-inset-bottom)) !important}.ptlos-mobile ${P}.ptlos-tall .statsTabPanel{max-height:calc(90vh - 116px - env(safe-area-inset-bottom)) !important;max-height:calc(90dvh - 116px - env(safe-area-inset-bottom)) !important}.ptlos-mobile ${P} .statsTabPanel svg[viewBox]{max-height:32vh}
.ptlos-mobile ${P} #statsTabRow{margin-bottom:6px !important}.ptlos-mobile ${P} #statsTabRow .statsTabBtn{min-height:38px;font-size:14px !important;padding:6px 10px !important}.ptlos-mobile ${P} #corFilter{min-height:36px;margin:2px 0 !important}.ptlos-mobile ${P} td{white-space:nowrap}.ptlos-mobile ${P} td:first-child{white-space:normal;overflow-wrap:normal !important}
.ptlos-mobile #top-center-bar#top-center-bar,.ptlos-mobile #top-center-bar #topBarResults{font-size:12px !important}.ptlos-mobile #topBarAddressForm input{font-size:16px !important}
html.mapdark #topBarAddressForm,html.mapdark #layersTiny{filter:invert(.92) hue-rotate(180deg)}`;
  const el = (tag, id, html) => { const e = document.createElement(tag); e.id = id; if (html) e.innerHTML = html; return e; };
  const fieldOf = (sel) => sel.closest('label') || (sel.closest('.__csel-wrap') || sel).parentElement;
  let set, panel;
  const main = new WeakMap();   // setting -> its usual value: the one it had when the panel first showed it
  function dress() {
    const tab = [...panel.querySelectorAll('.statsTabPanel')].find((t) => t.offsetParent !== null || t.style.display === 'block'), extra = [];
    if (!tab) return;
    const lv = tab.querySelector('#rkLevel'), sc = tab.querySelector('#rkScen');   // ranking: the scenario next to the level, as in the other tabs
    if (lv && sc && sc.closest('label') && lv.closest('label') && sc.closest('label').parentElement !== lv.closest('label').parentElement) { const f = sc.closest('label'); f.style.flex = '2'; f.style.marginBottom = '0'; lv.closest('label').after(f); }
    const [ct, cm] = ['#corTargetSelect', '#corMeasureSelect'].map((q) => tab.querySelector(q));   // two in a row
    if (ct && cm && !tab.querySelector('.su-pair')) { const a = fieldOf(ct), b = fieldOf(cm); if (a !== b && a.parentElement === tab && b.parentElement === tab) { const r = el('div', 'suPair'); r.className = 'su-pair'; a.before(r); r.append(a, b); } }
    tab.querySelectorAll('select').forEach((s) => {
      const w = s.closest('.__csel-wrap'); if (!w) return; const f = fieldOf(s), h = f && f !== tab && !f.querySelector('table,svg,h4') ? f : w; if (h === f) f.classList.add('su-f');
      if (KEEP.includes(s.id) || s.dataset.by !== undefined || h.closest('.compareWithWrap,.scb') || (h !== w && h.querySelectorAll('select').length > 1)) return;
      h.classList.add('su-more'); extra.push(s); if (!main.has(s)) main.set(s, s.value);
    });
    tab.querySelectorAll('.compareWithWrap').forEach((c) => { c.classList.add('su-more'); extra.push(c.querySelector('input')); });
    tab.querySelectorAll('.su-more').forEach((m) => { const r = m.parentElement; if (r !== tab) r.classList.toggle('su-row0', [...r.children].every((c) => c.classList.contains('su-more'))); });
    set.hidden = !extra.length; set.classList.toggle('dot', panel.classList.contains('su-closed') && extra.some((s) => s && (s.type === 'checkbox' ? s.checked : main.get(s) !== undefined && s.value !== main.get(s))));
  }
  function build() {
    panel = document.getElementById('statsPanel'); const row = document.getElementById('statsTabRow'), btn = document.getElementById('statsButton'); if (!panel || !row || !btn) return false;
    const st = document.createElement('style'); st.textContent = CSS; document.head.appendChild(st);
    const head = el('div', 'suHead'), t = document.createElement('b'), x = el('button', 'suClose', ICON.close); t.textContent = 'Statistics'; set = el('button', 'suSet', ICON.sliders);
    [[set, 'Settings'], [x, 'Close']].forEach(([b, n]) => { b.type = 'button'; b.title = n; b.setAttribute('aria-label', n); }); 
    head.append(t, set, x); row.before(head); btn.innerHTML = ICON.chart;
    const fold = (shut) => { panel.classList.toggle('su-closed', shut); set.setAttribute('aria-expanded', String(!shut)); }, STORE = 'ptlos_stats_folded'; let was = null; try { was = localStorage.getItem(STORE); } catch (e) { /* no storage */ }
    fold(was === null ? document.documentElement.classList.contains('ptlos-mobile') : was === '1');
    set.addEventListener('click', () => { const shut = !panel.classList.contains('su-closed'); fold(shut); try { localStorage.setItem(STORE, shut ? '1' : '0'); } catch (e) { /* no storage */ } window.dispatchEvent(new Event('resize')); });
    x.addEventListener('click', () => btn.click());
    row.addEventListener('click', (e) => { const b = e.target.closest('.statsTabBtn'); if (b) b.scrollIntoView({ block: 'nearest', inline: 'center', behavior: 'smooth' }); });
    let q = 0; const soon = () => { if (!q) q = requestAnimationFrame(() => { q = 0; dress(); }); };
    new MutationObserver(soon).observe(panel, { childList: true, subtree: true, attributes: true, attributeFilter: ['style'] }); panel.addEventListener('change', soon, true); dress();
    return true;
  }
  setInterval(() => {   // a phone loads the statistics at the first use (map.buildstamp): whatever opened the panel, they are fetched and the tab is drawn again
    if (!window.__loadStats || window.__statsData || !panel || !panel.offsetHeight) return;
    window.__loadStats(() => { window.dispatchEvent(new Event('statsarealoaded')); if (typeof window.__renderActiveTab === 'function') window.__renderActiveTab(); });
  }, 500);
  let n = 0; const t = setInterval(() => { if (build() || ++n > 200) clearInterval(t); }, 150);
})();
