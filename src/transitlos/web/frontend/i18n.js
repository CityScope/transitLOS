/* Language of a map. The browser's language is used when the map has it (else English); a dropdown button next to the 3D button (the map's top-left control group)
 * changes it and the choice is kept for every map of the site. Texts are translated by exact match with `<dir>/<lang>.json` ({english text: translation}, written by
 * transitlos.map.translations): no text of the page has to be changed. Texts that appear later (panels, popups) are translated as they come.
 *   window.I18N_CFG = { dir: 'i18n' }   (relative to the page)      window.I18N = { lang, set(code), t(text) }
 */
(function () {
  const CFG = window.I18N_CFG || {}, DIR = (CFG.dir || 'i18n').replace(/\/$/, ''), KEY = 'ptlos_lang';
  let lang = 'en', dict = {}, langs = { en: 'English' }, busy = false, queued = 0;
  const orig = new WeakMap();   // text node / element attribute -> its English original
  const ATTR = ['title', 'placeholder', 'aria-label'];
  const pick = (avail) => {
    let s = null; try { s = localStorage.getItem(KEY); } catch (e) { /* private mode */ }
    if (s && avail[s]) return s;
    for (const l of (navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language || 'en'])) { const c = String(l).toLowerCase().split('-')[0]; if (avail[c]) return c; }
    return 'en';
  };
  const has = (k) => Object.prototype.hasOwnProperty.call(dict, k);
  const NUM = /[-+\u2212]?\d(?:[\d.,]*\d)?/g;
  // exact text; else "a · b" / "a — b" parts one by one; else the text with its numbers replaced by {} (the dictionary holds "Level of service {}%") and the numbers put back
  function one(k) {
    if (has(k)) return dict[k];
    const nums = k.match(NUM);
    if (nums) { const tpl = k.replace(NUM, '{}'); if (has(tpl)) { let i = 0; return dict[tpl].replace(/\{\}/g, () => nums[i++] || ''); } }
    const al = alias(k); if (al !== null && al !== k) return tr(al);
    const p = parts(k); if (p) { const v = {}; let ok = true; for (const n in p.v) { let r = n === 'name' || n === 'any' ? p.v[n] : one(p.v[n]); if (r === null) r = one(cap(p.v[n])); if (r === null && p.long) r = p.v[n]; if (r === null) { ok = false; break; } v[n] = r; } let i = 0; if (ok) return p.out.replace(/\{(\w*)\}/g, (m, n) => (n ? v[n] : p.nums[i++])); }
    // composed names: "Median rent (%)", "National election 2023: turnout", "PSOE vote"
    const c = colon(k); if (c > 0) { const h = one(k.slice(0, c)); if (h !== null) { const b = tr(k.slice(c + 2)); return h + ': ' + (b === null ? k.slice(c + 2) : b); } }
    if (/[^.]\.$/.test(k)) { const r = one(k.slice(0, -1)); if (r !== null) return r + '.'; }
    const u = / \(((?:[^()]|\([^()]*\))+)\)$/.exec(k); if (u) { const r = one(k.slice(0, u.index)), i = one(u[1]); if (r !== null || (i !== null && !/ [\u00b7\u2014] /.test(k.slice(0, u.index)))) return (r === null ? k.slice(0, u.index) : r) + ' (' + (i === null ? u[1] : i) + ')'; }   // one of the two may be a name, or translated already
    if (/ vote$/.test(k) && has('{name} vote')) return dict['{name} vote'].replace('{name}', k.slice(0, -5));
    return null;
  }
  const colon = (k) => { let d = 0; for (let i = 0; i < k.length; i++) { if (k[i] === '(') d++; else if (k[i] === ')') d--; else if (!d && k[i] === ':' && k[i + 1] === ' ') return i; } return -1; };   // the first ": " outside parentheses
  // Sentences with a variable piece: "{x} share", "Total valid votes cast in the {} national election." ({} a number, {name} kept as it is, {any} left out, any other piece translated itself). Longest pattern first; in a long sentence a piece without translation stays as it is.
  const cap = (s) => (has(s) ? s : s.charAt(0).toUpperCase() + s.slice(1));
  let pats = null;
  function parts(k) {
    if (!pats) pats = Object.keys(dict).filter((p) => /\{[a-z]+\}/.test(p)).sort((a, b) => b.length - a.length).map((p) => { const names = [];
      const re = p.split(/(\{\w*\})/).map((s) => { if (!/^\{\w*\}$/.test(s)) return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); names.push(s.slice(1, -1)); return s === '{}' ? '([-+\u2212]?\\d(?:[\\d.,]*\\d)?)' : '(.+?)'; }).join(''); return { re: new RegExp('^' + re + '$'), names, out: dict[p], long: p.replace(/\{\w*\}/g, '').length > 30 }; });
    for (const p of pats) { const m = p.re.exec(k); if (!m) continue; const v = {}, nums = []; p.names.forEach((n, i) => { if (n) v[n] = m[i + 1].trim(); else nums.push(m[i + 1]); }); return { v, nums, out: p.out, long: p.long }; }
    return null;
  }
  // Another wording of a text that has a translation (column same_as of transitlos/i18n/texts.csv, sent with every language under "@")
  function alias(k) { const A = dict['@'] || {}; if (A[k]) return A[k]; const nums = k.match(NUM), a = nums && A[k.replace(NUM, '{}')]; if (!a) return null; let i = 0; return a.replace(/\{\}/g, () => (nums[i++] || '').replace(a.indexOf('{}{}') < 0 ? /^-/ : /^$/, '')); }
  function tr(t) {
    const k = t.trim(); if (!k) return null;
    let r = one(k); if (r !== null) return t.replace(k, r);
    const lead = /^[|\u00b7\s\u00a0\p{Extended_Pictographic}\p{So}\ufe0f]+(?=\S)/u.exec(k); if (lead) { r = tr(k.slice(lead[0].length)); return r === null ? null : t.replace(k, lead[0] + r); }   // "| network": the sign in front is kept
    for (const sep of [' \u00b7 ', ' \u2014 ', ', ']) {
      if (k.indexOf(sep) < 0) continue;
      let hit = false; const out = k.split(sep).map((x) => { const y = one(x.trim()); if (y !== null) { hit = true; return y; } return x; });
      if (hit) return t.replace(k, out.join(sep));
    }
    return null;
  }
  function node(n) {
    if (n.nodeType === 3) {
      const p = n.parentNode; if (!p || /^(SCRIPT|STYLE|TEXTAREA)$/.test(p.nodeName)) return;
      const cur = n.nodeValue, base = orig.has(n) && (cur === orig.get(n).tr || cur === orig.get(n).en) ? orig.get(n).en : cur;
      const t = lang === 'en' ? null : tr(base), out = t === null ? base : t;
      if (t !== null || orig.has(n)) orig.set(n, { en: base, tr: out });
      if (out !== cur) n.nodeValue = out;
    } else if (n.nodeType === 1) {
      if (/^(SCRIPT|STYLE)$/.test(n.nodeName) || n.getAttribute('translate') === 'no') return;
      for (const a of ATTR) {
        if (!n.hasAttribute(a)) continue;
        const key = a, store = orig.get(n) || {}, cur = n.getAttribute(a), rec = store[key], base = rec && (cur === rec.tr || cur === rec.en) ? rec.en : cur;
        const t = lang === 'en' ? null : tr(base), out = t === null ? base : t;
        if (t !== null || rec) { store[key] = { en: base, tr: out }; orig.set(n, store); }
        if (out !== cur) n.setAttribute(a, out);
      }
      for (let c = n.firstChild; c; c = c.nextSibling) node(c);
    }
  }
  function all() { busy = true; try { node(document.body); } finally { busy = false; } }
  const soon = () => { if (queued) return; queued = requestAnimationFrame(() => { queued = 0; all(); }); };
  async function load(code) {
    let d = {}; if (code !== 'en') { try { const r = await fetch(DIR + '/' + code + '.json'); if (r.ok) d = await r.json(); } catch (e) { /* English */ } }
    dict = d; pats = null;   // together: a text translated while the file loads uses the old words with the old patterns
    lang = code; document.documentElement.setAttribute('lang', code); all(); const b = document.getElementById('langButton'); if (b) b.title = langs[code] || code;
  }
  function set(code) { if (!langs[code]) return; try { localStorage.setItem(KEY, code); } catch (e) { /* ignore */ } return load(code); }
  function button() {
    if (document.getElementById('langButton')) return true;
    const grp = document.querySelector('.maplibregl-ctrl-top-left .maplibregl-ctrl-group'); if (!grp) return false;
    const btn = document.createElement('button'); btn.id = 'langButton'; btn.type = 'button'; btn.textContent = '🌐'; btn.title = langs[lang] || lang;
    btn.style.cssText = 'display:block;border:0;border-top:1px solid #ddd;border-radius:0;background:transparent;color:#222;cursor:pointer;font:15px sans-serif;width:29px;height:29px;padding:0;margin:0;';
    const menu = document.createElement('div'); menu.id = 'langMenu';
    menu.style.cssText = 'display:none;position:fixed;z-index:100000;background:#fff;border:1px solid #ccc;border-radius:6px;box-shadow:0 2px 8px rgba(0,0,0,.3);padding:4px 0;min-width:130px;font:13px sans-serif;';
    document.body.appendChild(menu);
    const fill = () => { menu.innerHTML = ''; Object.keys(langs).forEach((c) => { const it = document.createElement('div'); it.textContent = langs[c]; it.setAttribute('data-lang', c);
      it.style.cssText = 'padding:6px 12px;cursor:pointer;color:#222;' + (c === lang ? 'font-weight:700;background:#eef3fa;' : ''); it.onmouseenter = () => { if (c !== lang) it.style.background = '#f3f3f3'; }; it.onmouseleave = () => { it.style.background = c === lang ? '#eef3fa' : ''; };
      it.onclick = () => { menu.style.display = 'none'; set(c); }; menu.appendChild(it); }); };
    btn.onclick = (e) => { e.stopPropagation(); fill(); const r = btn.getBoundingClientRect(); const low = r.top > innerHeight / 2;   // a bar at the bottom opens its menu upwards
      menu.style.display = menu.style.display === 'none' ? 'block' : 'none'; const z = menu.currentCSSZoom || 1;
      menu.style.left = Math.max(8, Math.min(low ? r.left : r.right + 6, innerWidth - 145 * z)) / z + 'px'; menu.style.top = low ? 'auto' : r.top / z + 'px'; menu.style.bottom = low ? (innerHeight - r.top + 8) / z + 'px' : 'auto'; };
    document.addEventListener('click', () => { menu.style.display = 'none'; });
    const d3 = document.getElementById('score3dButton'); grp.insertBefore(btn, d3 && d3.parentNode === grp ? d3.nextSibling : null);
    return true;
  }
  async function init() {
    try { const r = await fetch(DIR + '/index.json'); if (r.ok) { const ix = await r.json(); langs = ix.langs || langs; } } catch (e) { /* English only */ }
    await load(pick(langs));
    let n = 0; const t = setInterval(() => { button(); const b = document.getElementById('langButton'), d3 = document.getElementById('score3dButton'); if (b && d3 && d3.parentNode === b.parentNode && d3.nextSibling !== b) d3.parentNode.insertBefore(b, d3.nextSibling); if (++n > 120) clearInterval(t); }, 500); button();   // next to the 3D button as soon as that exists
    new MutationObserver(() => { if (!busy && lang !== 'en') soon(); }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTR });
    window.addEventListener('storage', (e) => { if (e.key === KEY && e.newValue && e.newValue !== lang && langs[e.newValue]) load(e.newValue); });   // another page of the site (the city inside the combined map) follows
  }
  window.I18N = { get lang() { return lang; }, set, t: (s) => (lang !== 'en' && tr(s)) || s };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
