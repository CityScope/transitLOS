/* The money of the scoring, ranking and scenario bar, one choice for the whole page: real (market USD), price adjusted (USD at purchasing power parity, the unit of the network costs)
 * or income adjusted (the real value over the mean yearly income: money in incomes). A place gives {price_level, mean_income}.
 *   __money.mode / __money.set(mode)  the choice (event 'scoremoney' on change)     __money.usd(ppp, place)  a cost in USD at PPP formatted in the chosen money
 *   __money.real(usd, place)  a cost in market USD (the vehicle prices of the scenarios) in the chosen money;  the network value (construction) is in USD at PPP
 *   __money.scenario(net, vehicles)  a network with other headways: {invest, value, maint, run}
 *   __money.mult(place)  the factor from USD at PPP (null: unknown)               __money.select(id)       the <select> html */
(function () {
  if (window.__money) return;
  const M = window.__money = {
    mode: 'real', me: null,
    mult(p) { p = p || M.me || {}; return M.mode === 'real' ? (p.price_level == null ? 1 : p.price_level) : M.mode === 'price' ? 1 : (p.mean_income > 0 ? 1 / p.mean_income : null); },
    fmt(v) {
      if (v == null || !isFinite(v)) return '–';
      const a = Math.abs(v), s = v < 0 ? '-' : '';
      if (M.mode === 'income') return s + (a >= 1e6 ? (a / 1e6).toFixed(a >= 1e8 ? 0 : 1) + 'M' : a >= 1e4 ? (a / 1e3).toFixed(0) + 'k' : a >= 100 ? a.toFixed(0) : a >= 1 ? String(+a.toFixed(1)) : String(+a.toPrecision(2)));
      return s + '$' + (a >= 1e9 ? +(a / 1e9).toPrecision(3) + 'G' : a >= 1e6 ? (a / 1e6).toFixed(a >= 1e8 ? 0 : 1) + 'M' : a >= 1e4 ? (a / 1e3).toFixed(a >= 1e5 ? 0 : 1) + 'k' : a >= 1e3 ? String(+a.toPrecision(3)).replace(/(\d)(\d{3})$/, '$1,$2') : a.toFixed(0));
    },
    usd(ppp, p) { const m = M.mult(p); return ppp == null || m == null ? '–' : M.fmt(ppp * m); },
    real(usd, p) { p = p || M.me || {}; return M.usd(usd == null ? null : usd / (p.price_level > 0 ? p.price_level : 1), p); },   // a cost in market USD (vehicle prices): back to PPP first
    select(id) { const o = (v, t) => '<option value="' + v + '"' + (M.mode === v ? ' selected' : '') + '>' + t + '</option>'; return '<label style="flex:1">Money<select id="' + id + '" style="width:100%">' + o('real', 'Real') + o('price', 'Price adjusted') + o('income', 'Income adjusted') + '</select></label>'; },
    /* the money of a network when its vehicles [bus, tram, train] change by `veh` (costs/network.py: scenario_money), million USD at PPP: the vehicles to buy (negative: freed), and per year the value
     * (every asset over its life, and the maintenance), the maintenance and the service. The change is a share of the vehicles running today, of the area's own fleet. */
    scenario(net, veh) {
      const o = { invest: 0, value: net.value, maint: net.maint, run: net.run };
      net.modes.forEach((c, i) => { const k = net.today[i] > 0 && veh ? (veh[i] || 0) / net.today[i] : 0; o.invest += k * c[0]; o.value += k * (c[1] + c[2]); o.maint += k * c[2]; o.run += k * c[3]; });
      return o;
    },
    set(m) { if (m === M.mode) return; M.mode = m; window.dispatchEvent(new Event('scoremoney')); },
  };
})();
