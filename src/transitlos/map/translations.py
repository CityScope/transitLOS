"""The languages of a map: the English-keyed dictionaries its page translates itself with (``i18n/<lang>.json``, in the folder of the map) and the list of languages (``i18n/index.json``).

The page (``frontend/i18n.js``) takes the language of the browser when the map has it (else English), shows a language dropdown next to the 3D button and
translates every text it already shows by exact match with these dictionaries, so no text of the page has to change. A dictionary joins:

* the labels and descriptions of census columns (``pycensus.i18n.literals``: the standard files live in pycensus),
* the texts of the transitLOS maps (``transitlos/i18n/texts.csv``, :mod:`transitlos.map.texts`),
* the words a study adds (``extra``: ``{english: text}``).
"""
from __future__ import annotations

from typing import Union, Iterable

import json
import re
from pathlib import Path
from typing import Dict, Optional

from . import texts

NAMES = {"en": "English", "es": "Español", "ca": "Català", "eu": "Euskara", "gl": "Galego", "de": "Deutsch", "fr": "Français", "zh": "中文", "he": "עברית", "ar": "العربية", "ru": "Русский", "pt": "Português", "tr": "Türkçe", "ja": "日本語", "vi": "Tiếng Việt"}


def dictionary(lang: str, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """``{english text: text in lang}`` for a language (empty for English)."""
    if lang == "en":
        return {}
    from pycensus import i18n

    out = dict(i18n.literals(lang))
    out.update(texts.words(lang))
    out.update(extra or {})
    return out


def aliases() -> Dict[str, str]:
    """``{other wording: text that has a translation}`` (the column ``same_as`` of the table); the page looks them up under the key ``"@"`` of its dictionary."""
    out = texts.same()
    words = set(dictionary("es"))
    for k in sorted(words):   # "Active commute", the category of "Active commute share (%)"
        m = re.fullmatch(r"(.+?) (?:share|rate)(?: \(%\))?", k)
        if m and "{" not in m[1] and m[1] not in words:
            out.setdefault(m[1], k)
    return out


def available() -> list:
    """Languages with a dictionary (and English)."""
    return ["en", *sorted(texts.LANGUAGES)]


def write(out_dir: Union[str, Path], languages: Optional[Iterable[str]] = None, extra: Optional[Dict[str, Dict[str, str]]] = None) -> dict:
    """Write ``<out_dir>/<lang>.json`` for each language and ``<out_dir>/index.json`` (``{"default": "en", "langs": {code: name}}``); returns the index."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    langs = list(languages or available())
    for lg in langs:
        words = dictionary(lg, (extra or {}).get(lg))
        if words:
            words["@"] = aliases()
        (out / f"{lg}.json").write_text(json.dumps(words, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    idx = {"default": "en", "langs": {lg: NAMES.get(lg, lg) for lg in langs}}
    (out / "index.json").write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")
    return idx


_REVIEW = """<!doctype html><html><head><meta charset="utf-8"><title>Translation review</title><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{font:14px sans-serif;margin:0;color:#222}header{position:sticky;top:0;background:#fff;border-bottom:1px solid #ccc;padding:8px 12px;z-index:2}
select,input,button{font:14px sans-serif;padding:4px 8px}table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #eee;padding:5px 10px;vertical-align:top;text-align:left}
th{position:sticky;top:48px;background:#f5f6f8}td.en{width:42%;color:#444}td.tr{background:#fcfdff}td.tr[contenteditable]:focus{outline:2px solid #3a6ea8;background:#fff}
tr.changed td.tr{background:#fff3c4}tr.hide{display:none}.n{color:#888;font-size:12px;margin-left:8px}</style></head><body>
<header><b>Translation review</b> &nbsp; Language <select id="lang"></select> &nbsp; Part <select id="part"><option value="ui">Interface</option><option value="columns">Census columns</option></select>
&nbsp; <input id="q" type="search" placeholder="Search..."> &nbsp; <button id="dl">Download my corrections</button><span class="n" id="cnt"></span>
<div class="n">Click a translation to edit it. Edited rows turn yellow and are kept in this browser. {} stands for a number.</div></header>
<table><thead><tr><th>English</th><th id="th">Translation</th></tr></thead><tbody id="b"></tbody></table>
<script>const D=__DATA__,NAMES=__NAMES__,RTL={ar:1,he:1};
const L=document.getElementById('lang'),P=document.getElementById('part'),B=document.getElementById('b'),Q=document.getElementById('q');
Object.keys(D).forEach(c=>{const o=document.createElement('option');o.value=c;o.textContent=NAMES[c]||c;L.appendChild(o)});
const key=()=>'rev_'+L.value+'_'+P.value,load=()=>{try{return JSON.parse(localStorage.getItem(key())||'{}')}catch(e){return{}}};
function draw(){const d=D[L.value][P.value]||{},ed=load();B.innerHTML='';let n=0;
 Object.keys(d).forEach(k=>{const tr=document.createElement('tr'),a=document.createElement('td'),b=document.createElement('td');a.className='en';a.textContent=k;b.className='tr';b.contentEditable='true';b.textContent=ed[k]!==undefined?ed[k]:d[k];
  if(RTL[L.value])b.dir='rtl';b.lang=L.value;if(ed[k]!==undefined&&ed[k]!==d[k]){tr.className='changed';n++}
  b.addEventListener('input',()=>{const e=load();e[k]=b.textContent;localStorage.setItem(key(),JSON.stringify(e));tr.className=b.textContent!==d[k]?'changed':'';count()});
  tr.appendChild(a);tr.appendChild(b);B.appendChild(tr)});count();filter()}
function count(){document.getElementById('cnt').textContent=B.querySelectorAll('tr.changed').length+' edited of '+B.children.length}
function filter(){const q=Q.value.toLowerCase();[...B.children].forEach(r=>{r.classList.toggle('hide',q&&!(r.textContent.toLowerCase().includes(q)))})}
L.onchange=P.onchange=draw;Q.oninput=filter;
document.getElementById('dl').onclick=()=>{const out={};Object.keys(D).forEach(c=>['ui','columns'].forEach(p=>{let e={};try{e=JSON.parse(localStorage.getItem('rev_'+c+'_'+p)||'{}')}catch(x){}
 const d=D[c][p]||{},ch={};Object.keys(e).forEach(k=>{if(e[k]!==d[k])ch[k]=e[k]});if(Object.keys(ch).length)(out[c]=out[c]||{})[p]=ch}));
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(out,null,1)],{type:'application/json'}));a.download='translation_corrections.json';a.click()};
draw();</script></body></html>"""


def review_page(path: Union[str, Path], languages: Optional[Iterable[str]] = None) -> Path:
    """A self-contained HTML page for native speakers to read and correct the dictionaries (English next to each language's text, editable, with a button that downloads only their corrections as JSON)."""
    from pycensus import i18n

    langs = [x for x in (languages or available()) if x != "en"]
    data = {}
    for lg in langs:
        data[lg] = {"ui": texts.words(lg), "columns": i18n.literals(lg)}
    html = _REVIEW.replace("__DATA__", json.dumps(data, ensure_ascii=False)).replace("__NAMES__", json.dumps(NAMES, ensure_ascii=False))
    out = Path(path)
    out.write_text(html, encoding="utf-8")
    return out
