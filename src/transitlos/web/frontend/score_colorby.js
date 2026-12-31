/* "Color by" of the city maps: the colour of the hexagons and circles by the level of service (the default), the published transit share, any column of the opacity / circle lists, or (when a scenario other than the
 * base is on) the change of the level of service. The control sits above "Circle size by"; score_tab.js paints the cells (cbColour) when `window.__colorBy` is not the level of service. */
(function () {
  'use strict';
  window.__colorBy = 'level_of_service';
  function build() {
    const op = document.getElementById('opacitySelect'), cs = document.getElementById('circleFieldSelect');
    if (!op || !cs || document.getElementById('colorBySelect')) return !!document.getElementById('colorBySelect');
    const ref = cs.closest('.__csel-wrap') || cs;   // the page wraps long dropdowns in a searchable control
    let lab = ref.previousElementSibling; while (lab && !/circle size by/i.test(lab.textContent || '')) lab = lab.previousElementSibling;   // the heading of the Circle size by control
    const host = ref.parentNode, row = document.createElement('div');
    row.id = 'colorByRow'; row.style.cssText = 'margin-bottom:6px';
    row.innerHTML = '<' + (lab ? lab.tagName.toLowerCase() : 'label') + (lab && lab.className ? ' class="' + lab.className + '"' : '') + (lab && lab.getAttribute('style') ? ' style="' + lab.getAttribute('style') + '"' : '') + '>Color by</' + (lab ? lab.tagName.toLowerCase() : 'label') + '><select id="colorBySelect" style="width:100%"' + (cs.className ? ' class="' + cs.className + '"' : '') + '></select><div id="colorByLegend" style="display:none;margin-top:3px"><div style="height:8px;border-radius:2px;background:linear-gradient(90deg,#f7fbff,#9ecae1,#084594);border:1px solid #ccc"></div><div style="display:flex;justify-content:space-between;font-size:12px;color:#555"><span id="colorByMin"></span><span id="colorByMax"></span></div></div>';
    let at = lab || ref; while (at.previousSibling && (at.previousSibling.nodeType === 3 || at.previousSibling.tagName === 'BR')) at = at.previousSibling;   // the heading may be plain text
    host.insertBefore(row, at);
    const sel = row.querySelector('select');
    const nm = (k) => window.__shareName(k);
    const fill = () => {
      const scn = window.__scenarioShown ? !!window.__scenarioShown() : false, seen = scn ? { transit_share: 1 } : {};   // under a scenario the predicted share of the base stands where the observed one is
      const cur0 = window.__colorBy || sel.value, cur = scn && cur0 === 'transit_share' ? 'base_share' : !scn && cur0 === 'base_share' ? 'transit_share' : cur0; if (cur !== cur0) window.__colorBy = cur;
      const o = scn ? [['level_of_service', 'Level of service'], ['base_share', nm('base_share')], ['est_share', nm('est_share')], ['diff_share', nm('diff_share')], ['diff_los', 'Change in level of service']]
        : [['level_of_service', 'Level of service'], ['transit_share', nm('transit_share')], ['est_share', nm('est_share')], ['walk_share', 'Walk share'], ['active_share', 'Walking and cycling share']].filter((w) => !/^(transit|walk|active)_share$/.test(w[0]) || op.querySelector('option[value="' + w[0] + '"]'));   // an observed share only where the page has one
      o.forEach((x) => { seen[x[0]] = 1; });
      const add = (s) => { if (!s) return; Array.prototype.forEach.call(s.options, (q) => { if (q.value && q.value !== 'none' && !seen[q.value]) { seen[q.value] = 1; o.push([q.value, q.textContent]); } }); };
      const fixed = o.length; add(op); add(document.getElementById('circleFieldSelect'));
      const C = window.__colorCols; if (C) C.columns().forEach((c) => { if (!seen[c]) { seen[c] = 1; o.push([c, C.label(c)]); } });   // every census column
      if (window.__colOrderFor && !C && o.length > fixed + 1) {   // the columns follow the page's relevance order (the same as the Opacity by and Circle size by lists), the fixed choices stay first
        const ex = o.splice(fixed), by = {}; ex.forEach((x) => { by[x[0]] = x; });
        window.__colOrderFor('opacitySelect', ex.map((x) => x[0])).forEach((v) => { if (by[v]) o.push(by[v]); });
        ex.forEach((x) => { if (o.indexOf(x) < 0) o.push(x); });
      }
      o.unshift(['none', 'No column']);   // first: the list shows it as the switch before the box
      sel.innerHTML = o.map((x) => '<option value="' + x[0] + '"' + (x[0] === cur ? ' selected' : '') + '>' + x[1].replace(/</g, '&lt;') + '</option>').join('');
      if (!o.some((x) => x[0] === cur)) { sel.value = 'level_of_service'; window.__colorBy = 'level_of_service'; }
    };
    fill();
    const pick = (el, res) => { if (!el) return; const o = res.map((r) => Array.prototype.find.call(el.options, (q) => r.test(q.value))).find(Boolean); if (o && el.value !== o.value) { el.value = o.value; el.dispatchEvent(new Event('change', { bubbles: true })); } };
    pick(op, [/^transit_share$/]); pick(cs, [/^(pop_workplaces_density|workplaces_and_population_density)$/, /^population_density$/, /^population_per_km2$/, /density/i]);   // defaults: opacity by transit share, circle size by the density of people and workplaces, else of people
    const grad = (a) => 'linear-gradient(90deg,' + a.join(',') + ')';   // the legend draws the very ramps the cells are coloured with (score_tab.js)
    const R = () => window.__scoreRamps || { SEQ: ['#6aa8d8', '#2a6fb5', '#083b80'], DIV: ['#2166ac', '#d1e5f0', '#f7f7f7', '#fddbc7', '#b2182b'], SHARE_DIV: ['#b2182b', '#fddbc7', '#f7f7f7', '#d1e5f0', '#2166ac'] };
    const SPECIAL = { get est_share() { return ['0%', '60%', grad(R().SEQ)]; }, get base_share() { return ['0%', '60%', grad(R().SEQ)]; }, get diff_share() { return ['−5 pts', '+5 pts', grad(R().SHARE_DIV)]; }, get diff_los() { return ['−20', '+20', grad(R().DIV.slice().reverse())]; } };
    /* the map legend's first block (title, colour bar, end labels) is the level of service: it follows the Color by choice (the control's own small legend is not needed) */
    const hideOwn = () => { const el = document.getElementById('colorByLegend'); if (el) el.style.display = 'none'; };
    let orig = null;
    let blk = null;
    const block = () => { if (blk && blk.t.isConnected) return blk; const lg = document.getElementById('mapLegend'); if (!lg) return null; const k = lg.children; for (let i = 0; i < k.length - 2; i++) if (/level of service/i.test(k[i].textContent) && k[i].children.length === 0 && k[i + 1].style && /gradient/.test(k[i + 1].style.background || k[i + 1].getAttribute('style') || '')) return (blk = { t: k[i], bar: k[i + 1], lab: k[i + 2] }); return null; };
    const ends = (f) => {   // [lowest, highest, ramp] of a choice
      const sp = SPECIAL[f], d = !sp && window.__statsColumnDomain ? window.__statsColumnDomain(f) : null, fm = (v) => (Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 1 ? v.toFixed(1) : v.toPrecision(2));
      const pc = d && d[1] <= 1.0001 && /share|rate/i.test(f), fx = (v) => (pc ? (100 * v).toFixed(v * 100 < 10 ? 1 : 0) + '%' : fm(v));   // fractions of 0-1 are shown as percentages
      return sp || [d ? fx(d[0]) : '', d ? fx(d[1]) : '', grad(R().SEQ)];
    };
    const scale = (f, own) => { const e = ends(f); own.style.display = '';
      if (!own.querySelector('#colorByMin')) own.innerHTML = '<div style="height:8px;border-radius:2px;border:1px solid #ccc"></div><div style="display:flex;justify-content:space-between;font-size:12px"><span id="colorByMin"></span><span id="colorByMax"></span></div>';   // colorcols.js writes its bins here
      own.firstChild.style.background = e[2]; document.getElementById('colorByMin').textContent = e[0]; document.getElementById('colorByMax').textContent = e[1]; };
    const legend = () => {
      if (window.__colorCols && window.__colorCols.is(window.__colorBy)) return;   // colorcols.js draws the bins of a column
      hideOwn(); const f = window.__colorBy, own = document.getElementById('colorByLegend'), B = own && own.closest('.pnl-l') ? null : block();
      if (!B) { if (own) { const los = own.previousElementSibling; if (los) los.style.display = f === 'level_of_service' ? '' : 'none'; if (f !== 'level_of_service') scale(f, own); } return; }   // the map's panel has the level of service apart: another choice has its own scale
      if (!orig) orig = { t: B.t.textContent, bar: B.bar.getAttribute('style'), lab: B.lab.innerHTML };
      if (f === 'level_of_service') { B.t.textContent = orig.t; B.bar.setAttribute('style', orig.bar); B.lab.innerHTML = orig.lab; return; }
      const e = ends(f);
      const name = (Array.prototype.find.call(sel.options, (q) => q.value === f) || {}).textContent || f;
      B.t.textContent = name; if (window.__modeSplit && __modeSplit.of(f)) { __modeSplit.style(); B.t.insertAdjacentHTML('beforeend', ' <span class="msi">' + __modeSplit.of(f) + '</span>'); }
      B.bar.setAttribute('style', orig.bar.replace(/background:[^;]*(;|$)/, '') + ';background:' + e[2]);
      B.lab.innerHTML = '<span style="flex:1;text-align:left;">' + e[0] + '</span><span style="flex:1;text-align:right;">' + e[1] + '</span>';
    };
    window.addEventListener('palettechange', () => setTimeout(legend, 0));
    sel.addEventListener('change', () => { window.__colorBy = sel.value; legend(); window.dispatchEvent(new Event('colorbychange')); });
    ['scoringchange', 'scorelivescn'].forEach((ev) => window.addEventListener(ev, () => { const before = window.__colorBy; fill(); if (before !== window.__colorBy) window.dispatchEvent(new Event('colorbychange')); legend(); }));
    return true;
  }
  let n = 0; const t = setInterval(() => { if (build() || ++n > 120) clearInterval(t); }, 500);
})();
