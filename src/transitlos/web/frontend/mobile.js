/* Phone layout: loaded by every map, active only on a small touch screen (a phone), so a computer gets the same page as before.
 * The controls start collapsed (the legend stays), the top bar sits under the map buttons, the statistics open as a bottom sheet over the lower half of the map
 * and every control is big enough to touch.
 */
(function () {
  if (window.__ptlosMobile) return; window.__ptlosMobile = true;   // the page baked with the map and the scoring page both load this file
  const small = () => (window.matchMedia && matchMedia('(max-width: 760px)').matches) || (('ontouchstart' in window || navigator.maxTouchPoints > 0) && Math.min(screen.width, screen.height) < 820 && /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || ''));
  // a computer: the download button joins the button bar next to the 3D and language buttons (the panel opens beside the bar)
  const desktopBar = () => {
    const st = document.createElement('style');
    st.textContent = '#downloadButton{display:none !important;}#downloadPanel#downloadPanel{top:52px !important;left:10px !important;bottom:auto !important;height:fit-content !important;max-height:calc(100vh - 64px);overflow:auto;}';
    document.head.appendChild(st);
    let n = 0; const t = setInterval(() => {
      const grp = document.querySelector('.maplibregl-ctrl-top-left .maplibregl-ctrl-group'), orig = document.getElementById('downloadButton'), d3 = document.getElementById('score3dButton');
      if (++n > 160) { clearInterval(t); return; }
      if (!grp || !orig || !d3 || d3.parentNode !== grp) return;
      let b = document.getElementById('downloadBarButton');
      if (!b) {
        b = document.createElement('button'); b.id = 'downloadBarButton'; b.type = 'button'; b.textContent = '\u2B07'; b.title = orig.title || 'Download data';
        b.style.cssText = 'display:block;border:0;border-top:1px solid #ddd;border-radius:0;background:transparent;color:#222;cursor:pointer;font:15px sans-serif;width:29px;height:29px;padding:0;margin:0;';
        b.onclick = (e) => { e.stopPropagation(); orig.click(); };
      }
      const lang = document.getElementById('langButton'), after = lang && lang.parentNode === grp ? lang : d3;   // right after the 3D and language buttons (the language button arrives later)
      if (b.previousSibling !== after) grp.insertBefore(b, after.nextSibling);
    }, 500);
  };
  const fit = document.createElement('style');   // long texts of any language wrap instead of being cut, on every screen
  fit.textContent = [
    '#statsPanel .__csel-btn,#statsPanel .statsAreaBtn,#statsPanel .statsParamBtn,#statsPanel .mc-src,#statsPanel .mc-name,#statsPanel .mc-val,#statsPanel label,#statsPanel .cmpSel,#statsPanel #cmpSel{white-space:normal !important;overflow:visible !important;text-overflow:clip !important;overflow-wrap:anywhere;height:auto !important;min-height:28px;line-height:1.2;max-width:100%;box-sizing:border-box;}',
    '#statsPanel .__csel-btn{max-width:100% !important;}',
    '#statsPanel #statsTabRow{flex-wrap:wrap !important;}',
    '#statsPanel #statsTabRow .statsTabBtn{white-space:normal !important;line-height:1.15;}',
    '#statsPanel td,#statsPanel th{overflow-wrap:anywhere;}',
  ].join('\n');
  document.head.appendChild(fit);
  if (!small()) { desktopBar(); return; }
  document.documentElement.classList.add('ptlos-mobile');
  const st = document.createElement('style');
  st.textContent = [
    '.ptlos-mobile .top-center-bar,.ptlos-mobile #top-center-bar{top:46px !important;left:8px !important;right:8px !important;width:auto !important;transform:none !important;max-width:none !important;font-size:12px !important;}',
    '.ptlos-mobile #statsPanel{left:0 !important;right:0 !important;bottom:0 !important;top:auto !important;width:100vw !important;max-width:100vw !important;min-width:0 !important;height:56vh !important;max-height:56vh !important;height:56dvh !important;max-height:56dvh !important;resize:none !important;border-radius:14px 14px 0 0 !important;box-sizing:border-box;z-index:2000 !important;}',
    '.ptlos-mobile #statsPanel select,.ptlos-mobile #statsPanel input{font-size:16px !important;min-height:30px;}',
    '.ptlos-mobile #statsTabRow{display:flex !important;flex-wrap:wrap !important;overflow:visible !important;gap:6px;}',
    '.ptlos-mobile #statsTabRow::-webkit-scrollbar{display:none;}',
    '.ptlos-mobile #statsTabRow .statsTabBtn{flex:1 1 auto !important;min-height:38px;padding:6px 10px !important;font-size:13px !important;}',
    '.ptlos-sheet-tall .top-center-bar,.ptlos-sheet-tall #top-center-bar,.ptlos-sheet-open.ptlos-sheet-tall .maplibregl-ctrl-top-left{display:none !important;}',
    '.ptlos-mobile #statsPanel.ptlos-tall{height:90vh !important;max-height:90vh !important;height:90dvh !important;max-height:90dvh !important;}',
    '#sheetHandle{position:sticky;top:-10px;z-index:3;margin:-10px -10px 4px;padding:6px 0 4px;background:#fff;text-align:center;cursor:pointer;touch-action:none;border-radius:14px 14px 0 0;}',
    '#sheetHandle i{display:block;width:44px;height:5px;margin:0 auto;border-radius:3px;background:#b9c0c8;}',
    '#layersTiny{position:fixed;left:8px;top:10px;z-index:99998;width:34px;height:34px;border-radius:6px;border:0;background:#fff;box-shadow:0 1px 5px rgba(0,0,0,.4);font-size:18px;line-height:34px;padding:0;color:#333;cursor:pointer;}',
    '.ptlos-mobile #layer-switcher{display:none !important;}',
    '.ptlos-mobile.ptlos-layers #layer-switcher{display:block !important;position:fixed !important;left:8px !important;top:96px !important;bottom:auto !important;right:auto !important;}',
    '.ptlos-editing #statsPanel#statsPanel{display:none !important;}',
    '.ptlos-editing .top-center-bar,.ptlos-editing #top-center-bar,.ptlos-editing #layersTiny,.ptlos-editing #layer-switcher,.ptlos-editing #statsButton,.ptlos-editing #downloadButton,.ptlos-editing #topBarAddressForm,.ptlos-editing .maplibregl-ctrl-bottom-right,.ptlos-editing .maplibregl-ctrl-bottom-left{display:none !important;}',
    '.ptlos-mobile .maplibregl-ctrl-top-left{left:44px !important;}',
    '.ptlos-sheet-open #statsButton,.ptlos-sheet-open #downloadButton,.ptlos-sheet-open #topBarAddressForm,.ptlos-sheet-open .maplibregl-ctrl-bottom-right,.ptlos-sheet-open .maplibregl-ctrl-bottom-left,.ptlos-dl-open #topBarAddressForm,.ptlos-dl-open #statsButton,.ptlos-dl-open #layersTiny{display:none !important;}',
    '.ptlos-editing #scoreEditPanel{top:56px !important;left:8px !important;right:8px !important;bottom:auto !important;width:auto !important;max-width:none !important;max-height:calc(100vh - 56px - 12px) !important;overflow:auto !important;z-index:99997 !important;}',
    '.ptlos-mobile #downloadButton{display:none !important;}',
    '.ptlos-sheet-open #routeEditToggleBtn,.ptlos-editing #routeEditToggleBtn,.ptlos-layers #routeEditToggleBtn,.ptlos-dl-open #routeEditToggleBtn{display:none !important;}',
    '.ptlos-mobile #top-center-bar>span:empty:not([id]){display:none !important;}',   // the divider: the numbers are on their own line
    '.ptlos-mobile{--tl-left:0px !important;}',   // the button bar keeps its place: the button of the own scenario is not beside it on a phone
    '.ptlos-mobile #routeEditToggleBtn{position:fixed !important;top:auto !important;left:10px !important;bottom:calc(66px + env(safe-area-inset-bottom)) !important;min-height:42px;border-radius:12px !important;font-size:13px !important;z-index:5 !important;}',
    '.ptlos-mobile #statsPanel .statsTabPanel,.ptlos-mobile #statsPanel .statsTabPanel div:has(> table){overflow-x:auto !important;-webkit-overflow-scrolling:touch;overscroll-behavior-x:contain;}',   // a wide table is moved sideways
    '.ptlos-mobile #statsPanel .wideTable td:first-child,.ptlos-mobile #statsPanel .wideTable th:first-child{position:sticky;left:0;background:#fff;padding-right:8px !important;}',

    '.ptlos-mobile #downloadPanel{position:fixed !important;left:8px !important;right:8px !important;bottom:8px !important;top:auto !important;width:auto !important;max-height:70vh;overflow:auto;z-index:99999 !important;}',
    '#layersDownload{display:block;width:100%;margin:0 0 6px;padding:8px 10px;border:0;border-radius:6px;background:#2b6cb0;color:#fff;font:600 14px sans-serif;text-align:left;cursor:pointer;}',
    '.ptlos-mobile .statsAreaBtn,.ptlos-mobile .statsParamBtn{min-height:38px;padding:6px 10px !important;font-size:13px !important;}',
    '.ptlos-mobile #statsButton,.ptlos-mobile #downloadButton{width:44px !important;height:44px !important;}',
    '.ptlos-mobile #layer-switcher,.ptlos-mobile .layer-switcher{max-height:55vh !important;overflow:auto !important;width:62vw !important;max-width:62vw !important;}',
    '.ptlos-mobile .maplibregl-ctrl-top-left .maplibregl-ctrl-group button{width:32px !important;height:34px !important;}',
    '.ptlos-mobile .maplibregl-ctrl-top-left .maplibregl-ctrl-group{display:flex !important;flex-wrap:wrap;max-width:calc(100vw - 52px) !important;}',
    '.ptlos-mobile #score3dButton{width:auto !important;min-width:32px;padding:0 4px !important;}',
    '.ptlos-mobile .maplibregl-ctrl-bottom-right,.ptlos-mobile .maplibregl-ctrl-attrib{font-size:10px !important;}',
  ].join('\n');
  document.head.appendChild(st);
  // the controls (and the legend) sit behind one small round button; the statistics sheet can grow to most of the page (drag the handle or tap it)
  document.querySelectorAll('#layersTiny').forEach((e) => e.remove());   // the button of an earlier copy baked into the page
  const btn = document.createElement('button'); btn.id = 'layersTiny'; btn.type = 'button'; btn.textContent = '\u2630'; btn.title = 'Layers'; btn.style.display = 'none';
  btn.onclick = () => document.documentElement.classList.toggle('ptlos-layers');
  document.body.appendChild(btn);
  let edGone = 9;
  setInterval(() => {
    const sp = document.getElementById('statsPanel'); if (!sp) return;
    const open = sp.style.display !== 'none' && sp.offsetHeight > 0;
    edGone = document.getElementById('scoreEditPanel') ? 0 : edGone + 1;   // the editor re-renders its panel: it counts as closed only after two checks without it
    const ed = edGone < 2;   // (the editor panel open: the statistics panel and the other controls hide so the map stays usable)
    document.documentElement.classList.toggle('ptlos-editing', ed);
    document.documentElement.classList.toggle('ptlos-sheet-open', open);
    const dl = document.getElementById('downloadPanel'); document.documentElement.classList.toggle('ptlos-dl-open', !!(dl && dl.offsetHeight > 0));
    const ls = document.getElementById('layer-switcher');   // the download button lives in the layers menu
    if (ls && !document.getElementById('layersDownload') && document.getElementById('downloadButton')) {
      const d = document.createElement('button'); d.id = 'layersDownload'; d.type = 'button'; d.textContent = '\u2B07  ' + (document.getElementById('downloadButton').title || 'Download data');
      d.onclick = () => { document.documentElement.classList.remove('ptlos-layers'); document.getElementById('downloadButton').click(); };
      ls.insertBefore(d, ls.firstChild);
    }
    btn.style.display = open || !document.getElementById('layer-switcher') ? 'none' : '';   // the overview of all cities has no layers
    if (open) document.documentElement.classList.remove('ptlos-layers');
    if (!document.getElementById('sheetHandle')) {
      const h = document.createElement('div'); h.id = 'sheetHandle'; h.innerHTML = '<i></i>'; h.title = '';
      const grow = (tall) => { const on = sp.classList.toggle('ptlos-tall', tall === undefined ? !sp.classList.contains('ptlos-tall') : tall); document.documentElement.classList.toggle('ptlos-sheet-tall', on); };
      let y0 = null; h.addEventListener('click', () => grow());
      h.addEventListener('touchstart', (e) => { y0 = e.touches[0].clientY; }, { passive: true });
      h.addEventListener('touchend', (e) => { if (y0 === null) return; const d = e.changedTouches[0].clientY - y0; y0 = null; if (d < -25) grow(true); else if (d > 25) grow(false); });
      sp.insertBefore(h, sp.firstChild);
    }
  }, 500);
})();
