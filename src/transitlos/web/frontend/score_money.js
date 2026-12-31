/* The money of the scoring, ranking and scenario bar, one choice for the whole page: real (market USD), price adjusted (USD at purchasing power parity, the unit of the network costs)
 * or income adjusted (the real value over the mean yearly income: money in incomes). A place gives {price_level, mean_income}.
 *   __money.mode / __money.set(mode)  the choice (event 'scoremoney' on change)     __money.usd(ppp, place)  a cost in USD at PPP formatted in the chosen money
 *   __money.real(usd, place)  a cost in market USD (the vehicle prices of the scenarios) in the chosen money;  the network value (construction) is in USD at PPP
 *   __money.scenario(net, vehicles)  a network with other headways: {invest, value, maint, run}
 *   __money.mult(place)  the factor from USD at PPP (null: unknown)               __money.select(id)       the <select> html */
(function () {
  if (window.__money) return;
  /* Money is shown in one currency (__money.currency, remembered); each figure is converted from the one it is stored in.
   * Units per US dollar, annual averages of 2025: World Bank PA.NUS.FCRF (euro area: EMU); TWD: US Federal Reserve G.5A. */
  const RATES = /*RATES*/{"EUR": 0.88497, "USD": 1, "CAD": 1.39811, "MXN": 19.2375, "CLP": 951.329, "ILS": 3.45189, "CNY": 7.18985, "TWD": 31.1663}/*END*/;
  const SIGNS = { EUR: '€', USD: '$', CAD: 'CA$', MXN: 'MX$', CLP: 'CLP$', ILS: '₪', CNY: 'CN¥', TWD: 'NT$' }, KEY = 'ptlos.currency';
  /* the currency of a column without a source prefix: that of the country of the page, else of the nearest of these places to the centre of the map */
  const PLACES = [[-71, 42.4, 'USD'], [-122.4, 37.8, 'USD'], [-98, 39, 'USD'], [-79.4, 43.7, 'CAD'], [-103.3, 20.7, 'MXN'], [-73, -36.8, 'CLP'], [-3.7, 40.4, 'EUR'], [10, 53.5, 'EUR'], [34.8, 31.3, 'ILS'], [121.5, 31.2, 'CNY'], [121.5, 25, 'TWD']];
  const SOURCES = [[/^(acs\d?|ushs|lodes(_wac|_rac)?|usrc|dhc)_/, 'USD'], [/^(ine|eustat)_/, 'EUR'], [/^destatis_/, 'EUR'], [/^statcan_/, 'CAD'], [/^cbs_/, 'ILS'], [/^inegi_/, 'MXN']];
  const MONEY = /income|wage|salary|rent(median|perm2|_per_|_total|_m2|_monthly|al_deposits|_mean)|_rent_(median|mean)|contractrent|home_?value|price_per|valor_tasado|_eur_/i;
  const NOT = /share|gini|p80|households?_|incomehouseholds|under|_to_|_and_over|universe|population|burden|_rate|ratio|cagr|change|growth|(^|_)n_|count|rented|renter|median_share|index/i;
  /* a country map says its currency (NATION_CFG.currency; older pages: Spain's first level); the other maps show US dollars */
  const nation = () => { const C = window.NATION_CFG; return C ? C.currency || (C.units && C.units.state === 'ccaa' ? 'EUR' : C.units && C.units.state === 'state' ? 'USD' : null) : null; };
  const home = () => nation() || 'USD';
  function local() {
    if (nation()) return nation();
    const m = window.__mainMap || window.__map, c = m && m.getCenter ? m.getCenter() : null;
    if (!c) return null;
    const d = (p) => Math.hypot((p[0] - c.lng) * Math.cos(c.lat * Math.PI / 180), p[1] - c.lat);
    return PLACES.reduce((a, b) => (d(b) < d(a) ? b : a))[2];
  }
  const stored = () => { try { const c = localStorage.getItem(KEY); return RATES[c] ? c : null; } catch (e) { return null; } };
  const compact = (v) => { const a = Math.abs(v), k = a >= 1e9 ? [1e9, 'G'] : a >= 1e6 ? [1e6, 'M'] : a >= 1e4 ? [1e3, 'k'] : [1, '']; return (+(v / k[0]).toPrecision(3)).toLocaleString('en-US') + k[1]; };
  const M = window.__money = {
    mode: 'real', me: null, rates: RATES, currencies: Object.keys(RATES), picked: stored(),
    get currency() { return M.picked || home(); },
    get sign() { return SIGNS[M.currency]; },
    setCurrency(c) {
      if (!RATES[c] || c === M.currency) return;
      M.picked = c; try { localStorage.setItem(KEY, c); } catch (e) {}
      ['currencychange', 'scoremoney', 'colorbychange'].forEach((e) => window.dispatchEvent(new Event(e)));
    },
    convert(v, from, to) { return v / RATES[from] * RATES[to || M.currency]; },
    /* an amount stored in `from`, in the chosen currency */
    amount(v, from) { if (v == null || !isFinite(v)) return '–'; const x = M.convert(+v, from || 'USD'); return (x < 0 ? '-' : '') + M.sign + compact(Math.abs(x)); },
    /* the currency a column is stored in; null: not money (or unknown) */
    columnCurrency(f) {
      if (!f || !MONEY.test(f) || NOT.test(f)) return null;
      const s = SOURCES.find((x) => x[0].test(f));
      return s ? s[1] : local();
    },
    mult(p) { p = p || M.me || {}; return M.mode === 'real' ? (p.price_level == null ? 1 : p.price_level) : M.mode === 'price' ? 1 : (p.mean_income > 0 ? 1 / p.mean_income : null); },
    fmt(v) {
      if (v == null || !isFinite(v)) return '–';
      if (M.mode !== 'income') v = M.convert(v, 'USD');   // costs are in US dollars
      const a = Math.abs(v), s = v < 0 ? '-' : '';
      if (M.mode === 'income') return s + (a >= 1e6 ? (a / 1e6).toFixed(a >= 1e8 ? 0 : 1) + 'M' : a >= 1e4 ? (a / 1e3).toFixed(0) + 'k' : a >= 100 ? a.toFixed(0) : a >= 1 ? String(+a.toFixed(1)) : String(+a.toPrecision(2)));
      return s + M.sign + (a >= 1e9 ? +(a / 1e9).toPrecision(3) + 'G' : a >= 1e6 ? (a / 1e6).toFixed(a >= 1e8 ? 0 : 1) + 'M' : a >= 1e4 ? (a / 1e3).toFixed(a >= 1e5 ? 0 : 1) + 'k' : a >= 1e3 ? String(+a.toPrecision(3)).replace(/(\d)(\d{3})$/, '$1,$2') : a.toFixed(0));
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
  window.__columnText = (f, v) => { const from = v == null || v === '' || !isFinite(v) ? null : M.columnCurrency(f); return from ? M.amount(v, from) : null; };
})();
