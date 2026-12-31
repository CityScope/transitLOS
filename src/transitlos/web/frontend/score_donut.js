/* The R2 table of the Scoring tab (city pages and the worldwide map): how much of the transit share each model explains, for one city or the mean of all.
 * window.__scoreR2Table(element, rows, currentCity, nameOf, custom); a row carries `r2` {none: {density, census}, Fit: {los, density, census}, Literature: {...}} (scoring/r2_table.py);
 * opt.all false: no row for the mean of all; opt.columns {density: heading, ...}: other headings; custom(city) -> Promise of {los, density, census} of the Custom scoring, asked only for the cities on show. */
(function () {
  'use strict';
  const CSS = `
.r2t{font:13px/1.35 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}.r2t h4{margin:6px 0 6px;font-size:13px;font-weight:650;display:flex;align-items:baseline;gap:8px}.r2t h4 span{font-weight:400;opacity:.7;font-size:12px;margin-left:auto}
.r2t table{width:100%;border-collapse:collapse;margin-top:8px;table-layout:fixed}.r2t th{font-size:12px;font-weight:600;text-align:left;padding:5px 6px 6px 0;vertical-align:bottom;opacity:.8}.r2t thead th+th,.r2t td{width:23%}
.r2t tbody th{opacity:1;font-size:13px;vertical-align:middle}.r2t tbody tr{border-top:1px solid rgba(110,125,145,.22)}.r2t td{padding:7px 8px 7px 0}.r2t td b{font-weight:600;font-variant-numeric:tabular-nums}.r2t td.top b{color:#1f5fa8}
.r2t td i{display:block;height:5px;border-radius:3px;margin-top:4px;background:linear-gradient(to right,#2b6cb0 var(--w),rgba(110,125,145,.22) var(--w))}`;
  const COLUMNS = [['los', 'Level of service'], ['density', '+ density'], ['census', '+ density and census']], MODELS = [['none', 'Without level of service'], ['Fit', 'Fit'], ['Literature', 'Literature'], ['Custom', 'Custom']];
  let styled = false, turn = 0;
  window.__scoreR2Table = function (el, rows, me, nm, custom, pick, opt) {
    if (!el) return; const COLS = COLUMNS.map((c) => [c[0], (opt && opt.columns && opt.columns[c[0]]) || c[1]]), ok = rows.filter((r) => r.r2 && r.r2.Fit); if (!ok.length) { el.innerHTML = ''; return; }
    if (!styled) { styled = true; const s = document.createElement('style'); s.textContent = CSS; document.head.appendChild(s); }
    const cur = pick || el.dataset.pick || (ok.some((r) => r.city === me) ? me : 'all'), use = cur === 'all' ? ok : ok.filter((r) => r.city === cur), mine = ++turn, live = {}; let done = false; el.dataset.pick = cur;
    const val = (m, k) => { const v = (cur === 'all' ? use.filter((r) => COLS.every(([c]) => r.r2.Fit[c] != null)) : use).map((r) => (m === 'Custom' ? (live[r.city] || {})[k] : (r.r2[m] || {})[k])); return v.length && v.every((x) => x != null && isFinite(x)) ? v.reduce((a, b) => a + b, 0) / v.length : null; };
    const draw = () => {
      const ms = MODELS.filter((m) => m[0] !== 'Custom' || custom), top = {}; COLS.forEach(([k]) => { top[k] = Math.max(-9, ...ms.map((m) => val(m[0], k)).filter((v) => v !== null)); });
      const cell = (m, k) => { const v = val(m, k); return v === null ? '<td>' + (m === 'Custom' && !done ? '…' : '') + '</td>' : '<td' + (v >= top[k] - 0.0049 ? ' class="top"' : '') + '><b>' + Math.round(100 * v) + '%</b><i style="--w:' + Math.max(0, Math.min(100, 100 * v)).toFixed(0) + '%"></i></td>'; };
      const n = use.reduce((a, r) => a + (r.n_areas || 0), 0);
      el.innerHTML = '<div class="r2t"><h4>Transit share explained (R²)' + (n ? '<span>' + n.toLocaleString('en-US') + ' areas</span>' : '') + '</h4><select style="width:100%">' + ok.map((r) => '<option value="' + r.city + '"' + (r.city === cur ? ' selected' : '') + '>' + nm(r.city) + '</option>').join('') +
        (opt && opt.all === false ? '' : '<option value="all"' + (cur === 'all' ? ' selected' : '') + '>All cities</option>') + '</select><table><thead><tr><th></th>' + COLS.map((c) => '<th>' + c[1] + '</th>').join('') + '</tr></thead><tbody>' +
        ms.map((m) => '<tr><th>' + m[1] + '</th>' + COLS.map((c) => cell(m[0], c[0])).join('') + '</tr>').join('') + '</tbody></table></div>';
      el.querySelector('select').addEventListener('change', (e) => window.__scoreR2Table(el, rows, me, nm, custom, e.target.value, opt));
    };
    draw();
    if (custom) (async () => { for (const r of use) { try { live[r.city] = await custom(r.city); } catch (e) { live[r.city] = null; } if (mine !== turn) return; } done = true; draw(); })();
  };
})();

/* A scenario (or the three together) in the Ranking tab. Every place is a line on the same axis: a tick where it stands today and a dot where the scenario takes it, to the right for more and to the left (dashed) for less.
 * What it shows: transit share, level of service, or money: the investment (from zero: the vehicles to buy, or to the left those freed), the value, the maintenance or the service of the network per year.
 * st = {show: share | los | money, cost: invest | value | maint | run, per, scen: dial | goal | share | all, sort, up, q, cfg} (kept by the page);
 * o = {sc, head, me, override(r, k) -> a scenario record | '…' | undefined, cfg: the text of the button of the scenario settings}. */
window.__scoreCities = {
  html(rows, nm, st, o) {
    const sc = o.sc, hd = o.head, me = o.me || '', m = st.show === 'money', KS = [['dial', '#2a78d6'], ['goal', '#eb6834'], ['share', '#1baf7a']], on = KS.filter((k) => st.scen === 'all' || k[0] === st.scen), one = on.length === 1;
    const COST = [['invest', 'Investment'], ['value', 'Value per year'], ['maint', 'Maintenance per year'], ['run', 'Operation per year']], cost = m ? (st.cost || 'invest') : '', inv = cost === 'invest';
    const of = (x) => (st.show === 'share' ? x.share : x.los), text = (v) => (st.show === 'share' ? (100 * v).toFixed(1) + '%' : v.toFixed(1));
    const people = (r) => r.people_all || (r.scen[sc].base && r.scen[sc].base.people) || 0, gain = st.per === 'gain';
    /* what the money is divided by (x: the situation, base or a scenario): people, area or the people who use transit in it. `gain`: a scenario's added money per transit user it adds (or saved per user it loses), today's money per transit user: two different figures, so no difference between them is shown. FEW: with fewer users than this part of the people there is no figure per user */
    const FEW = 0.002;
    const riders = (r, x) => (x && x.share != null ? people(r) * x.share : 0), div = (r, x) => (st.per === 'pop' ? people(r) / 1000 : st.per === 'capita' ? people(r) : st.per === 'km2' ? r.km2 : st.per === 'user' || gain ? riders(r, x) : 1);
    const say = (v, r) => (v == null ? '–' : m ? __money.usd(v, r) : text(v)), sign = (v) => (v > 0 ? '+' : v < 0 ? '−' : '');
    const change = (v, r) => sign(v) + (m ? __money.usd(Math.abs(v), r) : ((st.show === 'share' ? 100 : 1) * Math.abs(v)).toFixed(1)), pct = (a, b) => (b > 0 ? sign(a) + (100 * Math.abs(a) / b).toFixed(Math.abs(a) < 0.1 * b ? 1 : 0) + '%' : '');
    const list = rows.filter((r) => r.scen && r.scen[sc]).map((r) => {
      const e = r.scen[sc], b = e.base || {}, d = div(r, b), per = 1e6 / d, net = r.money, base = !m ? of(b) : !net || !(d > 0) || ((gain || st.per === 'user') && !inv && d < FEW * people(r)) ? null : inv ? 0 : net[cost] * per;
      const bars = on.map(([k, col]) => {
        const ov = o.override ? o.override(r, k) : undefined; if (ov === '…') return { col, k, wait: true };
        const x = ov !== undefined ? ov : e[k]; if (!x || (base == null && !(gain && net))) return { col, k };
        if (!m) { const v = of(x); return v == null ? { col, k } : { col, k, v, add: v - base }; }
        if (!x.veh) return { col, k };
        const now = inv ? 0 : net[cost], add = __money.scenario(net, x.veh)[cost] - now, n = gain ? riders(r, x) - riders(r, b) : div(r, x), v = 1e6 * (gain ? add : now + add) / n;
        if (!isFinite(v) || (gain && (v < 0 || Math.abs(n) < 1e-4 * people(r)))) return { col, k };   // no transit user gained or lost, or more money for fewer users: no such figure
        return { col, k, v, add: gain && !inv ? null : v - base, part: gain || !(net.build > 0) ? null : add / net.build };
      });
      return { r, base, bars, net: m && net && d > 0 && !((gain || st.per === 'user') && d < FEW * people(r)) ? net.build * per : null };
    });
    /* the order: a scenario's figure or its change, the figure of today, people or the name */
    const best = (f) => (q) => { const g = q.bars.map(f).filter((v) => v != null); return g.length ? Math.max(...g) : null; };
    const SORTS = [['v', one ? hd[on[0][0]] : 'Highest scenario', best((b) => b.v)]].concat(inv ? [['net', 'Whole network today', (q) => q.net]] : gain ? [['base', 'Today', (q) => q.base]] : [['g', one ? 'Change' : 'Largest change', best((b) => b.add)], ['base', 'Today', (q) => q.base]],
      ...(one ? [] : on.map(([k]) => { const b = (q) => q.bars.find((x) => x.k === k); return [['v_' + k, hd[k], (q) => b(q).v]].concat(inv || gain ? [] : [['g_' + k, hd[k] + ' (±)', (q) => b(q).add]]); })), [['people', 'Population', (q) => people(q.r)], ['name', 'Name', null]]);
    const by = SORTS.find((s) => s[0] === st.sort) || SORTS.find((s) => s[0] === 'g') || SORTS[0], dir = st.up ? 1 : -1, pp = (v, r) => (m ? v * (__money.mult(r) || 0) : v);   // on the axis: in the money on show
    list.sort((a, b) => { if (!by[2]) return -dir * nm(a.r.city).localeCompare(nm(b.r.city)); const x = by[2](a), y = by[2](b); return x == null ? (y == null ? 0 : 1) : y == null ? -1 : dir * (m && by[0] !== 'people' ? pp(x, a.r) - pp(y, b.r) : x - y); });
    const plain = (s) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    /* a list of thousands of areas is drawn in parts: the first ones that match the search, more on demand */
    const long = list.length > 300; list.forEach((q, i) => { q.i = i; });
    const found = long && st.q ? list.filter((q) => plain(nm(q.r.city)).includes(plain(st.q))) : list, show = long ? found.slice(0, st.n || 100) : list;
    /* the axis: from the lowest to the highest value (zero is on it for the investment), round ticks */
    const all = list.flatMap((q) => [q.base, ...q.bars.map((b) => b.v)].filter((v) => v != null).map((v) => pp(v, q.r))).concat(inv ? [0] : []);
    let lo = Math.min(...all), hi = Math.max(...all); if (!(hi > lo)) { lo = Math.min(0, lo || 0); hi = Math.max(1e-9, hi || 1); }
    const raw = (hi - lo) / 4, p10 = Math.pow(10, Math.floor(Math.log10(raw))), step = [1, 2, 2.5, 5, 10].map((k) => k * p10).find((k) => k >= raw);
    lo = Math.floor(lo / step + 1e-9) * step; hi = Math.ceil(hi / step - 1e-9) * step;
    const ticks = []; for (let t = lo; t <= hi + step / 2; t += step) ticks.push(Math.abs(t) < step / 1e6 ? 0 : t);
    const at = (v, r) => 100 * (pp(v, r) - lo) / (hi - lo), tx = (t) => (m ? __money.fmt(t).replace(/^-/, '−') : st.show === 'share' ? +(100 * t).toFixed(1) + '%' : String(+t.toFixed(1)));
    const opt = (v, t, s) => '<option value="' + v + '"' + (s ? ' selected' : '') + '>' + t + '</option>', grid = ticks.map((t) => '<s style="left:' + (100 * (t - lo) / (hi - lo)).toFixed(2) + '%"></s>').join('');
    /* what the axis measures, always in view above its numbers: "Investment / 1 person (US$, Real)"; every part its own text, so each is translated */
    const PER = { total: '', pop: '1,000 people', capita: '1 person', km2: 'km²', user: 'Transit user', gain: 'Gained transit user' }[st.per] || '', MONEY = { real: 'Real', price: 'Price adjusted', income: 'Income adjusted' }[__money.mode];
    const axis = m ? '<b>' + COST.find((c) => c[0] === cost)[1] + '</b>' + (PER ? ' / <b>' + PER + '</b>' : '') + ' <span>(' + (__money.mode === 'income' ? '' : __money.currency + ', ') + '<span>' + MONEY + '</span>)</span>' : st.show === 'share' ? '<b>Transit share</b> (%)' : '<b>Level of service</b> (0–100)';
    const bar = (q, b) => {
      if (q.base == null && b.v == null) return '<div class="t">' + grid + '</div>'; const tick = q.base != null, line = tick && !(gain && !inv);
      const a = at(tick ? q.base : b.v, q.r), z = b.v == null ? a : at(b.v, q.r), less = z < a;
      return '<div class="t">' + grid + (b.v == null || !line ? '' : '<i class="l" style="left:' + Math.min(a, z).toFixed(2) + '%;width:' + Math.abs(z - a).toFixed(2) + '%;background:' + (less ? 'repeating-linear-gradient(90deg,' + b.col + ' 0 5px,transparent 5px 8px)' : b.col) + '"></i>') +
        (tick ? '<i class="p" style="left:' + a.toFixed(2) + '%"></i>' : '') + (b.v == null ? '' : '<i class="d" style="left:' + z.toFixed(2) + '%;background:' + b.col + '"></i>') + '</div>';
    };
    const chg = (q, b) => (gain && !inv ? '' : '<em' + (m ? '' : ' class="' + (b.add < -1e-9 ? 'dn' : 'up') + '"') + '>' + (inv ? (b.part == null ? '' : pct(b.part, 1)) : change(b.add, q.r)) + '</em>');
    const val = (q, b) => (b.wait ? '…' : b.v == null ? '–' : '<b>' + (inv ? change(b.v, q.r) : say(b.v, q.r)) + '</b> ' + chg(q, b));
    const today = (q) => (inv ? '<span>Whole network today</span> ' + say(q.net, q.r) : '<span>Today</span> ' + say(q.base, q.r));
    return '<style>.scb{font:12px/1.35 system-ui,sans-serif}.scb .k{display:flex;flex-wrap:wrap;gap:4px 14px;margin:8px 0}.scb .k span{display:inline-flex;align-items:center;gap:6px}.scb .k i{width:10px;height:10px;border-radius:50%}.scb .k i.p{position:static;width:3px;height:13px;margin:0;border-radius:1px}' +
      '.scb .p{position:absolute;top:1px;width:3px;height:13px;margin-left:-1.5px;background:currentColor;opacity:.75;border-radius:1px}.scb .f{display:flex;gap:6px;margin-top:2px}.scb .f>*{min-height:32px;box-sizing:border-box;font:inherit}.scb .f input{flex:1 1 40%;min-width:0;padding:4px 8px}.scb .f select{flex:1 1 40%;min-width:0}' +
      '.scb .f button{width:34px;flex:none;padding:0;border:1px solid rgba(110,125,145,.45);border-radius:6px;background:transparent;color:inherit;cursor:pointer}.scb .f button.w{width:auto;padding:0 12px}.scb .f button[aria-expanded=true]{background:rgba(110,125,145,.2)}.scb .c{padding:7px 0;border-top:1px solid rgba(110,125,145,.22)}.scb .c[hidden]{display:none}.scb .h{display:flex;justify-content:space-between;gap:8px;font-size:13px}' +
      '.scb .c.me .h>span:first-child{font-weight:650}.scb u{text-decoration:none;opacity:.6}.scb .v{font-variant-numeric:tabular-nums;white-space:nowrap}.scb .v b{font-weight:650}.scb em{font-style:normal;opacity:.75}.scb em.up{color:#0072b2;opacity:1}.scb em.dn{color:#d55e00;opacity:1}.scb .b,.scb .x{display:grid;grid-template-columns:1fr ' + (one ? '0' : m ? '112px' : '92px') + ';align-items:center;gap:' + (one ? 0 : 10) + 'px}' +
      '.scb .t{position:relative;height:15px;margin:0 7px}.scb .t s{position:absolute;top:0;bottom:0;width:1px;background:rgba(110,125,145,.22)}.scb .l{position:absolute;top:6px;height:3px}.scb .d{position:absolute;top:2px;width:11px;height:11px;margin-left:-5.5px;border-radius:50%;box-shadow:0 0 0 1.5px rgba(255,255,255,.85)}.scb .c .v span{opacity:.7}' +
      '.scb .ax{position:sticky;top:0;z-index:2;background:#fff;padding:4px 0 3px;border-bottom:1px solid #999}.scb .at{font-size:12px;margin:0 7px 3px;text-align:center}.scb .x{font-size:12px;color:#555}.scb .x .t{height:14px}.scb .x span{position:absolute;transform:translateX(-50%);white-space:nowrap}.scb .x span:first-child{transform:translateX(-7px)}.scb .x span:last-child{transform:translateX(calc(-100% + 7px))}</style>' +
      '<div class="scb"' + (long ? ' data-long="1"' : '') + '>' + (m ? '<div style="display:flex;gap:6px;margin-bottom:6px;font:12px sans-serif;align-items:flex-end;flex-wrap:wrap"><label style="flex:1.4">Cost<select data-cit="cost" style="width:100%">' + COST.map((c) => opt(c[0], c[1], c[0] === cost)).join('') + '</select></label>' + __money.select('citMoney') +
        '<label style="flex:1">Per<select data-cit="per" style="width:100%">' + opt('total', 'Total', st.per === 'total') + opt('pop', '1,000 people', st.per === 'pop') + opt('capita', '1 person', st.per === 'capita') + (rows.some((r) => r.km2 > 0) ? opt('km2', 'km²', st.per === 'km2') : '') + opt('user', 'Transit user', st.per === 'user') + opt('gain', 'Gained transit user', gain) + '</select></label></div>' : '') +
      '<div class="f"><input type="search" data-scq placeholder="Search..." autocomplete="off" value="' + (st.q || '').replace(/[&"<]/g, '') + '"><select data-cit="sort" aria-label="Sort by">' + SORTS.map((s) => opt(s[0], s[1], s === by)).join('') + '</select><button type="button" data-scd title="' + (st.up ? 'Lowest first' : 'Highest first') + '" aria-label="' + (st.up ? 'Lowest first' : 'Highest first') + '">' + (st.up ? '↑' : '↓') + '</button>' +
      (o.cfg ? '<button type="button" data-scg class="w" aria-expanded="' + !!st.cfg + '">' + o.cfg + '</button>' : '') + '</div>' +
      '<div class="k">' + (inv ? '' : '<span><i class="p"></i><span>Today</span></span>') + on.map(([k, col]) => '<span><i style="background:' + col + '"></i><span>' + hd[k] + '</span></span>').join('') + '</div>' +
      '<div class="ax"><div class="at">' + axis + '</div><div class="x"><div class="t">' + ticks.map((t) => '<span style="left:' + (100 * (t - lo) / (hi - lo)).toFixed(2) + '%">' + tx(t) + '</span>').join('') + '</div></div></div>' +
      show.map((q) => { const i = q.i; return '<div class="c' + (q.r.city === me ? ' me' : '') + '" data-n="' + plain(nm(q.r.city)).replace(/"/g, '') + '"' + (plain(nm(q.r.city)).includes(plain(st.q || '')) ? '' : ' hidden') + '><div class="h"><span><u>' + (i + 1) + '.</u> ' + nm(q.r.city) + '</span><span class="v">' +
        (one ? (inv ? '' : say(q.base, q.r) + ' → ') + val(q, q.bars[0]) : today(q)) + '</span></div>' + (one ? bar(q, q.bars[0]) + (inv ? '<div class="v">' + today(q) + '</div>' : '') : q.bars.map((b) => '<div class="b">' + bar(q, b) + '<div class="v">' + val(q, b) + '</div></div>').join('')) + '</div>'; }).join('') + (long && found.length > show.length ? '<button type="button" data-scm style="width:100%;min-height:36px;margin-top:8px">Show more</button>' : '') + '<div data-cfgbox></div></div>';   // the settings come after the results
  },
  bind(el, st, rerender) {
    el.querySelectorAll('[data-cit]').forEach((s) => s.addEventListener('change', (e) => { st[s.dataset.cit] = e.target.value; rerender(); }));
    const q = el.querySelector('[data-scq]'); if (q) q.addEventListener('input', () => { st.q = q.value.trim(); st.n = 0; if (el.querySelector('.scb').dataset.long) { clearTimeout(st.wait); st.wait = setTimeout(() => { rerender(); const e = el.querySelector('[data-scq]'); if (e) { e.focus(); e.setSelectionRange(e.value.length, e.value.length); } }, 250); return; } const s = st.q.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase(); el.querySelectorAll('.scb .c').forEach((c) => { c.hidden = !c.dataset.n.includes(s); }); });
    const d = el.querySelector('[data-scd]'); if (d) d.addEventListener('click', () => { st.up = !st.up; rerender(); }); const g = el.querySelector('[data-scg]'); if (g) g.addEventListener('click', () => { st.cfg = !st.cfg; rerender(); const at = st.cfg && el.querySelector('[data-cfgbox]'); if (at && at.firstChild) at.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); });
    const more = el.querySelector('[data-scm]'); if (more) more.addEventListener('click', () => { st.n = (st.n || 100) + 200; rerender(); });
    const c = el.querySelector('#citMoney'); if (c) c.addEventListener('change', () => __money.set(c.value));   // the page draws again on the scoremoney event
  },
};
