"""Every text of a map has a translation: opens the pages, walks their tabs, lists and cards, and reports each piece of text that the dictionaries do not cover.

    python -m transitlos.map.translation_check <page or url>... [--lang es] [--local] [--out gaps.json]

The page gets a dictionary whose translations are between two signs; a text (or a piece of a composed text) that shows outside them was not translated.
Texts that are the same in every language (names of places, sources, products and parties, units, codes) have ``=`` in the column ``same_as`` of ``i18n/texts.csv``. ``--local`` checks the
pages with the scripts and dictionaries of this package instead of the ones they were built with. The exit code is 1 when a text is missing, so a deployment script
stops there; the text then needs a row in that table (:mod:`transitlos.map.texts`, which finds most of them in the code without opening a page).
"""
from __future__ import annotations

from typing import Any, Optional, Sequence

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, Iterable, List

from .texts import is_name
from .translations import aliases, dictionary

FRONTEND = Path(__file__).resolve().parents[1] / "web" / "frontend"
SKIP = "script,style,textarea,#langMenu,.maplibregl-map canvas,[translate=no]"
OPEN, CLOSE = "\u27e6", "\u27e7"   # every translation is put between these signs, so what stays outside them on the page was not translated
_READ = """(skip) => { const o = {}, place = (e) => e.nodeName.toLowerCase() + '#' + ((e.closest('[id]') || {}).id || ''), add = (t, w) => { t = t.trim(); if (/[A-Za-z]{2}/.test(t) && !(t in o)) o[t] = w; };
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
  while ((n = walk.nextNode())) { const p = n.parentElement; if (p && !p.closest(skip)) add(n.nodeValue, place(p)); }
  document.querySelectorAll('[title],[placeholder],[aria-label]').forEach((e) => { if (!e.closest(skip)) for (const a of ['title', 'placeholder', 'aria-label']) if (e.hasAttribute(a)) add(e.getAttribute(a), place(e) + '@' + a); });
  return o; }"""


def marked(words: dict) -> dict:
    """The dictionary with every translation between ``OPEN`` and ``CLOSE``; a variable piece of a sentence stays outside, so it has to be translated itself."""
    def put(v: str) -> str:
        parts = re.split(r"(\{(?!name\}|any\})[a-z]+\})", v)
        return "".join(p if i % 2 else f"{OPEN}{p}{CLOSE}" if p else "" for i, p in enumerate(parts))

    return {k: v if k == "@" else put(v) for k, v in words.items()}


def rest(text: str) -> List[str]:
    """The pieces of a text on a marked page that were not translated."""
    inner = re.compile(f"{OPEN}[^{OPEN}{CLOSE}]*{CLOSE}")
    while inner.search(text):
        text = inner.sub("\n", text)
    pieces = (re.sub(r"^[^\w]+|[^\w]+$", "", p) for p in re.split(r"\n| \u00b7 | \u2014 |, |: ", text))
    return [p for p in pieces if re.search("[A-Za-z]{2}", p)]


def places(url: str) -> set:
    """Names and codes of the areas of a page (its ranking), which stay as they are."""
    from urllib.request import urlopen

    try:
        with urlopen(url.rsplit("/", 1)[0] + "/stats_chunks/ranking.json", timeout=30) as r:
            levels = json.load(r)["levels"]
    except (OSError, ValueError, KeyError):
        return set()
    return {str(row[k]) for rows in levels.values() for row in rows for k in ("name", "short", "code", "state", "full") if row.get(k)}


def _page(url: str, lang: str, local: bool) -> Dict[str, str]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--use-angle=gl-egl", "--enable-gpu", "--ignore-gpu-blocklist"])
        try:
            g = b.new_context(viewport={"width": 1400, "height": 900}, locale=lang).new_page()
            def words(route: Any) -> None:
                d = {**dictionary(lang), "@": aliases()} if local else route.fetch().json()
                route.fulfill(body=json.dumps(marked(d), ensure_ascii=False), content_type="application/json")

            g.route(f"**/i18n/{lang}.json*", words)
            if local:
                script = (FRONTEND / "i18n.js").read_text(encoding="utf-8")
                g.route("**/js/i18n.js*", lambda r: r.fulfill(body=script, content_type="text/javascript"))

                def page(route: Any) -> None:       # a page may carry the translator inside
                    r = route.fetch()
                    route.fulfill(response=r, body=re.sub(r'(<script id="i18nBoot">.*?</script><script>).*?(</script>)', lambda m: m[1] + script + m[2], r.text(), count=1, flags=re.S))

                g.route(url, page)

            def read() -> dict:      # a text the page has just written waits for the translator: only what is still there a moment later counts
                first = g.evaluate(_READ, SKIP)
                if not first:
                    return first
                g.wait_for_timeout(700)
                again = g.evaluate(_READ, SKIP)
                return {k: v for k, v in first.items() if k in again}

            g.goto(url, wait_until="commit", timeout=60_000)
            g.wait_for_function("window.I18N && document.getElementById('statsButton')", timeout=60_000)
            g.wait_for_timeout(8000)
            out = read()
            g.evaluate("(document.getElementById('statsPanel') || { style: {} }).style.display != 'none' || document.getElementById('statsButton').click()")
            g.wait_for_timeout(1500)
            for tab in g.evaluate("[...document.querySelectorAll('.statsTabBtn')].map((b) => b.dataset.tab)"):
                g.evaluate("(t) => document.querySelector('.statsTabBtn[data-tab=\"' + t + '\"]').click()", tab)
                g.wait_for_timeout(2500)
                out = {**read(), **out}
            g.evaluate("document.getElementById('statsButton').click()")
            for x, y in ((700, 450), (640, 520), (780, 380)):   # the cards of a cell or a stop
                g.mouse.click(x, y)
                g.wait_for_timeout(1500)
                out = {**read(), **out}
            g.evaluate("(document.querySelector('[id^=routeEditToggle]') || { click() {} }).click()")
            g.wait_for_timeout(1500)
            return {**read(), **out}
        finally:
            b.close()


def check(pages: Iterable[str], lang: str = "es", local: bool = False, workers: int = 4) -> Dict[str, Dict[str, str]]:
    """``{page: {text without translation: where it is}}`` for pages given as addresses or files; empty when everything is translated."""
    keep = is_name()
    urls = [p if "://" in p else Path(p).resolve().as_uri() for p in pages]
    with ThreadPoolExecutor(workers) as ex:
        found = dict(zip(urls, ex.map(lambda u: _page(u, lang, local), urls)))
    own = {u: places(u) for u in urls}
    out = {u: {p: w for t, w in v.items() if not keep(t) and t not in own[u] for p in rest(t) if not keep(p) and p not in own[u]} for u, v in found.items()}
    return {u: v for u, v in out.items() if v}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pages", nargs="+")
    ap.add_argument("--lang", default="es")
    ap.add_argument("--local", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    gaps = check(a.pages, a.lang, a.local)
    for u, v in gaps.items():
        print(f"{u}: {len(v)} texts without translation")
        for t, w in sorted(v.items())[:40]:
            print(f"   {t!r}  ({w})")
    if a.out:
        Path(a.out).write_text(json.dumps(gaps, ensure_ascii=False, indent=1), encoding="utf-8")
    print("OK" if not gaps else "MISSING TRANSLATIONS")
    return 1 if gaps else 0


if __name__ == "__main__":
    sys.exit(main())
