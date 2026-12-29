/* The scenario settings of the Ranking tab's scenario view (behind its settings button): the headway of the headway scenario, the level of service goals and the transit share goals of the
 * five degree-of-urbanization classes. Each block has its own Configure (unlocks its inputs) and Reset (the defaults, at once); changes are staged (window.__scorePending)
 * and applied by the Recompute button under all blocks, which shows only when something changed. A last block sets up the custom scenario (the map editor) or deletes it.
 * The values live in window.__goals (shared by every city page); this file only draws them. */
(function () {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const HX0 = 0.5;
  const open = { hx: false, goal: false, share: false };   // the blocks whose inputs are unlocked
  let draft = null;   // staged values {hx, goals, shares}

  const G = () => window.__goals, C = () => window.__urbanClasses;
  const live = () => ({ hx: G().headway(), goals: G().goals(), shares: G().shares() });
  const cur = () => draft || live();
  const changed = () => { if (!draft) return false; const l = live(); return draft.hx !== l.hx || draft.goals.some((v, i) => v !== l.goals[i]) || draft.shares.some((v, i) => v !== l.shares[i]); };
  function stage() {
    const P = window.__scorePending; if (!P) return;
    P.settings = changed();
    P.commit.settings = () => { const d = draft; draft = null; if (!d) return; G().setHeadway(d.hx); d.goals.forEach((x, j) => G().setGoal(j, x)); d.shares.forEach((x, j) => G().setShare(j, x)); draw(); };
    if (window.__scorePendingUI) window.__scorePendingUI();
  }
  const set = (fn) => { draft = draft || live(); fn(draft); stage(); draw(); };
  const defaults = { hx: () => HX0, goal: () => C().map((c) => c.goal), share: () => C().map((c) => c.share) };

  function block(key, title, body) {
    const on = open[key];
    return '<div class="scnBlk" style="border-top:1px solid #eee;padding:6px 0"><div style="display:flex;align-items:center;gap:6px;margin-bottom:4px"><b style="flex:1">' + title + '</b>' +
      '<button data-scn="cfg:' + key + '">' + (on ? 'Lock' : 'Configure') + '</button><button data-scn="reset:' + key + '">Reset</button></div>' + body + '</div>';
  }
  function classRow(attr, vals, dis) {
    return '<table style="border-collapse:collapse;font-size:11px;width:100%">' + C().map((c, i) => '<tr><td style="padding:1px 4px 1px 0">' + esc(c.name) + '</td><td style="text-align:right"><input type="number" data-scn="' + attr + ':' + i +
      '" min="0" max="100" step="1" value="' + vals[i] + '" style="width:58px"' + (dis ? ' disabled' : '') + '></td></tr>').join('') + '</table>';
  }
  function html() {
    if (!G() || !C()) return '';
    const v = cur(), dis = (k) => !open[k];
    const hx = '<div style="display:flex;align-items:center;gap:6px"><span>Headway ×</span><input type="range" data-scn="hxr" min="0.1" max="2" step="0.05" value="' + v.hx + '" style="flex:1"' + (dis('hx') ? ' disabled' : '') + '>' +
      '<input type="number" data-scn="hx" min="0.1" max="2" step="0.05" value="' + +(+v.hx).toFixed(3) + '" style="width:58px"' + (dis('hx') ? ' disabled' : '') + '></div>';
    let own = false; try { own = !!(window.__scoreEditOn && window.__scoreEditDebug && window.__scoreEditDebug.engine() && window.__scoreEditDebug.engine().hasEdits()); } catch (e) { /* no editor yet */ }
    return '<div style="font:12px/1.4 sans-serif;color:#333;margin-top:10px">' +
      block('hx', 'Headway scenario', hx) + block('goal', 'Level of service goal', classRow('goal', v.goals, dis('goal'))) + block('share', 'Transit share goal (%)', classRow('share', v.shares, dis('share'))) +
      '<div style="padding:6px 0"><button data-scn="recompute" style="display:' + (changed() ? 'inline-block' : 'none') + ';font-weight:600;background:#2a6fdb;color:#fff;border:0;border-radius:4px;padding:4px 10px">Recompute</button></div>' +
      '<div style="border-top:1px solid #eee;padding:6px 0;display:flex;gap:6px"><button data-scn="custom">' + (own ? 'Edit custom scenario' : 'Set up custom scenario') + '</button></div></div>';
  }
  let drawing = false, again = false;
  function draw() {   // asked again while the block is replaced (a focused field's blur handler): drawn once more right after
    if (drawing) { again = true; return; }
    drawing = true;
    try { draw0(); } finally { drawing = false; }
    if (again) { again = false; draw(); }
  }
  function draw0() {
    const el = $('scoreScnCfg'); if (!el) return;
    el.innerHTML = html();
    el.querySelectorAll('[data-scn]').forEach((x) => {
      const [k, i] = x.dataset.scn.split(':');
      if (x.tagName === 'INPUT' && k === 'hxr') x.addEventListener('input', () => { const t = el.querySelector('[data-scn="hx"]'); if (t) t.value = +(+x.value).toFixed(3); });   // the number follows the slider while it moves
      if (x.tagName === 'INPUT') x.addEventListener('change', () => {
        const n = +x.value; if (!isFinite(n)) return;
        if (k === 'hx' || k === 'hxr') set((d) => { d.hx = n; }); else if (k === 'goal') set((d) => { d.goals[+i] = n; }); else if (k === 'share') set((d) => { d.shares[+i] = n; });
      });
      else x.addEventListener('click', () => {
        if (k === 'cfg') { open[i] = !open[i]; draw(); }
        else if (k === 'reset') {   // the defaults are precomputed: applied at once, the block locked again
          const l = live(); draft = draft || l;
          if (i === 'hx') draft.hx = HX0; else if (i === 'goal') draft.goals = defaults.goal(); else draft.shares = defaults.share();
          open[i] = false; stage();
          if (!changed()) draft = null;
          if (window.__scorePending && window.__scorePending.settings) window.__scoreComputeAll(); else draw();
        }
        else if (k === 'recompute') window.__scoreComputeAll();
        else if (k === 'custom') { const b = $('routeEditToggleBtn'); if (b) b.click(); }
      });
    });
  }
  window.__scoreScnCfg = { draw };
  if (window.__goals) window.__goals.on(() => { draft = null; draw(); });
  window.addEventListener('scoringchange', () => draw());
})();
