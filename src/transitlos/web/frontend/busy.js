/* A thin second line in the top-centre bar while something is being computed (a colour or statistics change is coming): a short message and a progress bar; the bar goes back to normal when
   every task is done. window.__scoreBusy.start(key, message) / .progress(key, 0..1) / .done(key); tasks of the same key replace each other. */
(function () {
  const tasks = new Map(); let line = null, bar = null, txt = null, hideT = 0, shownAt = 0, sessTotal = 0, sessDone = 0;   // the bar counts the tasks of one busy spell: finished ones plus the progress of the running ones
  function ensure() {
    if (line && line.isConnected) return true;
    const host = document.getElementById('top-center-bar'); if (!host) return false;
    if (!document.getElementById('scoreBusyStyle')) { const st = document.createElement('style'); st.id = 'scoreBusyStyle'; st.textContent = '@keyframes scoreBusy{0%{margin-left:-35%}100%{margin-left:100%}}'; document.head.appendChild(st); }
    line = document.createElement('div'); line.id = 'scoreBusyLine';
    line.style.cssText = 'flex:0 0 100%;display:none;margin-top:2px;line-height:1;text-align:center;font:12px sans-serif;color:#556';
    txt = document.createElement('div'); txt.style.cssText = 'height:12px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis';
    const track = document.createElement('div'); track.style.cssText = 'height:5px;background:#e6ebf2;border-radius:3px;overflow:hidden;margin-top:2px';
    bar = document.createElement('div'); bar.style.cssText = 'height:5px;width:35%;background:#3366cc;border-radius:3px;animation:scoreBusy 1s linear infinite;transition:width .25s ease-out';
    track.appendChild(bar); line.appendChild(txt); line.appendChild(track); host.appendChild(line); return true;
  }
  function render() {
    if (!ensure()) return;
    if (!tasks.size) { line.style.display = 'none'; return; }
    const all = [...tasks.values()], last = all[all.length - 1]; line.style.display = 'block';
    const known = all.some((t) => t.p != null);
    if (known) {   // some task reports its progress: the bar is the share of the spell's tasks done (finished ones count whole, running ones by their own progress), and fills towards the right
      const frac = Math.min(1, Math.max(0, (sessDone + all.reduce((a, t) => a + (t.p == null ? 0 : t.p), 0)) / Math.max(1, sessTotal)));
      bar.style.animation = 'none'; bar.style.marginLeft = '0'; bar.style.width = Math.max(3, Math.round(100 * frac)) + '%';
      txt.textContent = last.msg + ' · ' + Math.round(100 * frac) + '%';
    } else { txt.textContent = last.msg; bar.style.width = '35%'; bar.style.animation = 'scoreBusy 1s linear infinite'; }
  }
  const api = {
    start(key, msg) { if (!tasks.size) { sessTotal = 0; sessDone = 0; } if (!tasks.has(key)) sessTotal++; tasks.set(key, { msg, p: null, t: performance.now(), guard: setTimeout(() => api.done(key), 60000) }); clearTimeout(hideT); if (!tasks.size || tasks.size === 1) shownAt = performance.now(); render(); },
    progress(key, p, msg) { const t = tasks.get(key); if (!t) return; t.p = p; if (msg) t.msg = msg; render(); },
    done(key) {
      const t = tasks.get(key); if (t) { clearTimeout(t.guard); sessDone++; } tasks.delete(key);
      clearTimeout(hideT); hideT = setTimeout(render, Math.max(0, 300 - (performance.now() - shownAt)));   // seen for at least a moment
    },
    /* start, let the line paint, then run the (synchronous) work: for steps that block the page */
    async run(key, msg, fn) { api.start(key, msg); await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0))); try { return await fn(); } finally { api.done(key); } },
  };
  window.__scoreBusy = api;
})();
