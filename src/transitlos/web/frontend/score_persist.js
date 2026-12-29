/* The map controls the visitor changed stay when another city opens: the shape (hexagons, circles, census), the circle column, the opacity column and the area are kept in the browser
 * and set again on the next city page, when the control has that option. */
(function () {
  const IDS = ['baseGroupSelect', 'circleFieldSelect', 'opacitySelect', 'legendAreaSelect'], KEY = (id) => 'csMap:' + id;
  const get = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const put = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* no storage */ } };
  let tries = 0;
  function go() {
    const m = window.__mainMap || window.__map;
    if (!m || !m.loaded() || !document.getElementById('baseGroupSelect')) { if (tries++ < 120) setTimeout(go, 500); return; }
    for (const id of IDS) {
      const s = document.getElementById(id); if (!s) continue;
      const v = get(KEY(id));
      if (v != null && v !== s.value && Array.from(s.options).some((o) => o.value === v)) { s.value = v; s.dispatchEvent(new Event('change', { bubbles: true })); }
      s.addEventListener('change', (e) => { if (e.isTrusted) put(KEY(id), s.value); });   // only what the visitor chose
    }
  }
  go();
})();
