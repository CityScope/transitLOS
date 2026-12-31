"""Info buttons ("i") beside the column names of the Correlation tab of a MapLibre page: nowhere else.

`col_info_script` writes `window.__columnMeta` (`{column: {name, source, level, description, unit, original}}`, from the same rows as the
Metadata tab) and `COL_INFO_JS`, whose panel shows a column's description, native resolution and source.
"""
from __future__ import annotations

import json
from typing import Dict, Iterable

# Derived columns that have no census source but do appear as selectable / plotted names.
_EXTRA_META = {
    "level_of_service": {"name": "Level of service", "source": "Computed by this study (transitLOS)", "level": "H3 cell",
                         "description": "Composite 0-100 score of how well public transport serves a place: speed, headway and walking access combined."},
    "population": {"name": "Population", "source": "Census / WorldPop (as available for the study area)", "level": "see the Metadata tab",
                   "description": "Residents counted in the cell or area."},
}


def column_meta_json(metadata_rows: Iterable[Dict], extra: Dict[str, Dict] = None) -> str:
    """Column metadata (name, source, levels, year, description...) as JSON for the info buttons.

    Args:
        metadata_rows: One dict per column (``column``, ``name``, ``source``, ``level``...).
        extra: Extra ``{column: metadata}`` for shown columns without a row.

    Returns:
        JSON text.
    """
    out: Dict[str, Dict] = {k: dict(v) for k, v in _EXTRA_META.items()}
    for k, v in (extra or {}).items():   # shown columns without a metadata row (e.g. shares folded into their count's row)
        out[k] = dict(v)
    for r in metadata_rows or []:
        col = r.get("column")
        if not col:
            continue
        native = r.get("native_levels") or ([r["level"]] if r.get("level") else [])
        out[col] = {
            "name": str(r.get("name") or col),
            "source": str(r.get("source") or ""),
            "level": ", ".join(str(x) for x in native),
            "description": str(r.get("description") or ""),
            "unit": str(r.get("unit") or ""),
            "original": str(r.get("original_name") or ""),
            "resolution": str(r.get("resolution") or ""),
        }
    return json.dumps(out, ensure_ascii=False).replace("</", "<\\/")


COL_INFO_JS = r"""
(function() {
  if (window.__colInfoInit) return;
  window.__colInfoInit = true;
  var TAB = 'statsTab_correlation';
  var st = document.createElement('style');
  st.textContent =
    '.colInfoBtn{display:inline-block;box-sizing:border-box;width:13px;height:13px;margin-left:4px;border:1px solid #9aa3ad;border-radius:50%;' +
    'font:italic 600 11.5px/11px Georgia,serif;text-align:center;color:#6b7580;background:#fff;cursor:pointer;vertical-align:middle;opacity:.7}' +
    '.colInfoBtn:hover{opacity:1;color:#2b6cb0;border-color:#2b6cb0}' +
    '.colInfoBtn.colInfoAbs{position:absolute;right:20px;top:50%;margin-top:-6px}' +
    '#colInfoPanel{position:fixed;z-index:30000;max-width:290px;min-width:200px;background:#fff;border:1px solid #c9ced6;border-radius:6px;' +
    'box-shadow:0 3px 12px rgba(0,0,0,.28);padding:8px 10px;font:12px/1.35 sans-serif;color:#222;display:none}' +
    '#colInfoPanel .ciT{font-weight:600;margin-bottom:4px;padding-right:14px}#colInfoPanel .ciX{position:absolute;right:6px;top:3px;cursor:pointer;color:#888;font-size:14px}' +
    '#colInfoPanel .ciK{color:#777;font-size:12px;text-transform:uppercase;letter-spacing:.03em;margin-top:5px}#colInfoPanel .ciD{color:#444}';   // dark mode: inverted by buildstamp
  document.head.appendChild(st);

  function meta(col) { return (window.__columnMeta || {})[col]; }
  function button(col) {
    var b = document.createElement('span');
    b.className = 'colInfoBtn'; b.textContent = 'i'; b.title = 'About this column'; b.setAttribute('data-col', col);
    return b;
  }
  /* the tab's column rows (data-cor) and its selectors */
  function decorate(el, col, abs) {
    var old = el.querySelector(':scope > .colInfoBtn');
    if (old && old.getAttribute('data-col') === col) return;
    if (old) old.remove();
    if (!meta(col)) return;
    var b = button(col);
    if (abs) b.classList.add('colInfoAbs');
    el.appendChild(b);
  }
  function scan() {
    var tab = document.getElementById(TAB); if (!tab) return;
    tab.querySelectorAll('[data-cor]').forEach(function(r) { if (r.firstElementChild) decorate(r.firstElementChild, r.getAttribute('data-cor')); });
    tab.querySelectorAll('select').forEach(function(s) {
      var btn = s.parentNode.querySelector(':scope > .__csel-btn');
      if (btn && s.value) decorate(btn, s.value, true);
    });
  }
  var timer = null;
  function later() { if (!timer) timer = setTimeout(function() { timer = null; scan(); }, 120); }
  function watch() {
    var tab = document.getElementById(TAB);
    if (!tab) return setTimeout(watch, 500);
    new MutationObserver(later).observe(tab, {childList: true, subtree: true, characterData: true});
    tab.addEventListener('change', later);
    scan();
  }
  watch();
  window.__colInfoScan = scan;

  // ---- panel ----
  var panel = null, openFor = null;
  function closePanel() { if (panel) panel.style.display = 'none'; openFor = null; }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function(c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; }); }
  function level(col) {   // a derived share or density has the level of the count it is made of
    var m = meta(col) || {};
    if (m.level) return m.level;
    var stem = col.replace(/_(share|rate|density)$/, '');
    var from = [stem + 'Population', stem + 'Adherents', stem + 'Households', stem].map(meta).filter(function(x) { return x && x.level; })[0];
    return from ? from.level : '';
  }
  function show(btn) {
    var col = btn.getAttribute('data-col'), m = meta(col) || {};
    if (document.documentElement.lang === 'es' && window.__columnMetaEs && window.__columnMetaEs[col]) m = window.__columnMetaEs[col];
    if (!panel) { panel = document.createElement('div'); panel.id = 'colInfoPanel'; document.body.appendChild(panel); }
    var row = function(k, v) { return '<div class="ciK">' + k + '</div><div class="ciD">' + (v ? esc(v) : '&mdash;') + '</div>'; };
    var text = String(m.description || '').replace(/\s*Source: [^.]*(\.[^ ][^.]*)*\.$/, '');   // the source has its own line
    panel.innerHTML = '<span class="ciX" title="Close">&times;</span><div class="ciT">' + esc(m.name || col) + '</div>' +
      row('Description', text) + row('Native resolution', level(col)) + row('Source', m.source);
    panel.style.display = 'block';
    var r = btn.getBoundingClientRect(), z = panel.currentCSSZoom || 1, w = panel.offsetWidth * z, h = panel.offsetHeight * z;
    var x = Math.min(Math.max(6, r.left), window.innerWidth - w - 6), y = r.bottom + 6;
    if (y + h > window.innerHeight - 6) y = Math.max(6, r.top - h - 6);
    panel.style.left = x / z + 'px'; panel.style.top = y / z + 'px';
    openFor = btn;
  }
  document.addEventListener('click', function(e) {
    var b = e.target.closest && e.target.closest('.colInfoBtn');
    if (b) { e.stopImmediatePropagation(); e.preventDefault(); if (openFor === b && panel && panel.style.display === 'block') closePanel(); else show(b); return; }
    if (e.target.closest && e.target.closest('.ciX')) { closePanel(); return; }
    if (panel && panel.style.display === 'block' && !e.target.closest('#colInfoPanel')) closePanel();
  }, true);
  ['mousedown', 'mouseup', 'pointerdown', 'touchstart'].forEach(function(ev) {
    document.addEventListener(ev, function(e) { if (e.target.closest && e.target.closest('.colInfoBtn')) e.stopPropagation(); }, true);
  });
  document.addEventListener('keydown', function(e) { if (e.key === 'Escape') closePanel(); });
})();
"""


def col_info_script(metadata_rows: Iterable[Dict], extra: Dict[str, Dict] = None, labels: Dict[str, str] = None, lookup_labels: Dict[str, str] = None) -> str:
    """`<script>` block: the metadata lookup plus the info-button machinery (runs once per page).

    `labels` is `{column: display name}` computed in Python so the JS panels show exactly the same readable names.

    Args:
        metadata_rows: One dict per column.
        extra: Extra ``{column: metadata}``.
        labels: ``{column: display name}``.
        lookup_labels: ``{column: label}`` for coded values.
    """
    labels_json = json.dumps(labels or {}, ensure_ascii=False).replace("</", "<\\/")
    lookup_json = json.dumps(lookup_labels or {}, ensure_ascii=False).replace("</", "<\\/")
    return f"<script>\nwindow.__PY_FIELD_LABELS = {labels_json};\nwindow.__LOOKUP_LABELS = {lookup_json};\nwindow.__columnMeta = {column_meta_json(metadata_rows, extra)};\n</script>\n<script>{COL_INFO_JS}</script>\n"
