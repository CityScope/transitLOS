/* "Correlate with" another column: the page used to read every census column of the area one after the other, and a column that is not loaded yet is fetched synchronously
   (lazy stats), so the page froze for as long as hundreds of files took. Here the columns that the list shows (the simplified census, or all with "Extended census") are fetched
   in parallel first, then the correlations are computed from loaded data. */
(function () {
  function init() {   // the map's own load handler (the correlation code lives in it) has run: this listener was added after it
  if (!window.__renderCorrelationBy || !window.__byColumns) return;
  const origBy = window.__renderCorrelationBy;
  const shown = (area) => window.__byColumns(area).filter((f) => window.__extendedCensus || !window.__colVisible || window.__colVisible(f));
  const lazyNames = (area, cols) => {
    const o = (window.__statsData || {})[area], L = (window.__statsLazy || {})[area];
    return L && o ? cols.filter((n) => L.map[n] && (Object.getOwnPropertyDescriptor(o, n) || {}).get) : [];
  };
  function ensure(area, cols) {
    const o = window.__statsData[area], L = window.__statsLazy[area], need = lazyNames(area, cols);
    let i = 0;
    const one = () => {
      if (i >= need.length) return Promise.resolve();
      const n = need[i++];
      return fetch(L.dir + L.map[n] + '?v=' + L.v).then((r) => (r.ok ? r.json() : null)).catch(() => null)
        .then((v) => { Object.defineProperty(o, n, { value: v, writable: true, configurable: true, enumerable: true }); return one(); });
    };
    return Promise.all([one(), one(), one(), one(), one(), one()]);
  }
  window.__corEnsure = ensure;
  window.__renderCorrelationBy = function (area, target) {
    const cols = shown(area).concat([target, 'population', 'population_per_km2_buffer_3km', 'population_density', 'pop_workplaces_density', 'workplaces_and_population_density']);
    if (!lazyNames(area, cols).length) { origBy(area, target); return; }
    const host = document.getElementById('corBars'), sum = document.getElementById('corSummary');
    if (sum) sum.innerHTML = ''; if (host) host.innerHTML = '<div style="padding:8px;color:#888;">...</div>';
    ensure(area, cols).then(() => { const sel = document.getElementById('corTargetSelect'); if (sel && sel.value === target) origBy(area, target); });
  };
  /* the correlation tab is open: the columns it will offer are fetched in the background (in parallel), so choosing another column finds them loaded */
  const pre = {};
  setInterval(() => {
    if (window.__statsTab !== 'correlation') return;
    let area = null; try { area = window.__mainArea ? window.__mainArea('cor') : null; } catch (e) { area = null; }
    if (!area || pre[area]) return;
    pre[area] = 1; try { ensure(area, shown(area).concat(['population', 'population_per_km2_buffer_3km', 'population_density', 'pop_workplaces_density', 'workplaces_and_population_density'])); } catch (e) { /* the panel is not ready */ }
  }, 1500);
  }
  window.addEventListener('load', init);
})();
