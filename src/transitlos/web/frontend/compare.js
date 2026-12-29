/* "Compare with" another place (statistics tabs): ../<place>/results/compare_<area>.json (transitlos.web.page_data.compare_file), the rows of that place's own statistics with the columns it shares
 * with other places, the level of service under both baked scorings, its correlations and its density curve; read the first time the area is asked for. Under the Custom scoring the place is scored
 * here (customplace.js). */
(function () {
  'use strict';
  const files = {}, views = {};
  window.__scorePlacePack = async (place) => ({ place });   // nothing to read before an area is chosen
  function file(place, area) {
    const k = place + '|' + area; if (files[k] !== undefined) return files[k]; files[k] = null;
    fetch('../' + place + '/results/compare_' + area + '.json').then((r) => (r.ok ? r.json() : false)).catch(() => false).then((j) => { files[k] = j; if (window.__renderActiveTab) window.__renderActiveTab(); });
    return null;
  }
  /* what the names of its columns are worth: the places of its country, the columns whose names are not worldwide */
  window.__scorePlaceNames = (place, area) => file(place, area);
  /* the table of the other place as the tabs read one, null while it loads (or where the place has no such area) */
  window.__scorePlaceView = function (place, pack, area) {
    const f = file(place, area); if (!f) return null; const name = window.__scorePresetName ? window.__scorePresetName() : 'Fit';
    if (name === 'Custom') return (window.__scoreCustomView && window.__scoreCustomView(place, area, f.correlation, null)) || null;
    if (name !== 'Literature') return f; const k = place + '|' + area;
    return views[k] || (views[k] = Object.assign({}, f, { level_of_service: f.level_of_service_literature, correlation: f.correlation_literature || undefined, equity_curve: undefined }));
  };
})();
