"""Every text of the interface has a translation in every language, and the tool that checks a built page finds what is missing."""
import json
import re

import pytest

from transitlos.map import texts
from transitlos.map import translation_check as tc
from transitlos.map import translations as tr

LANGS = [lg for lg in tr.available() if lg != "en"]


def test_every_text_of_the_code_is_in_the_table_with_its_translations():
    """Fails after a new text is written in the code of the pages; ``python -m transitlos.map.texts --add`` gives it a row."""
    assert {k: v for k, v in texts.problems().items() if v} == {}


def test_texts_are_read_from_the_code():
    code = """el.innerHTML = '<b title="Delete ' + name + '">Showing ' + n + ' of ' + all + '</b>' + (on ? 'Lock it' : `<i>${open ? 'Close it' : ''} Edit</i>`); // 'Not this'
    x.replace(/'/g, ''); fetch('a/b.json'); el.textContent = 'Compute';"""
    assert texts.texts_of(code) == {"Delete", "Showing {} of", "Lock it", "Close it", "Edit", "Compute"}


@pytest.mark.parametrize("lang", LANGS)
def test_placeholders_are_kept(lang):
    slots = lambda s: sorted(re.findall(r"\{\w*\}", s.replace("{any}", "")))
    bad = [k for k, v in tr.dictionary(lang).items() if slots(k) != slots(v)]
    assert bad == []


def test_marked_dictionary_shows_what_is_left():
    words = tc.marked({"Median rent": "Alquiler", "{x} per person": "{x} por persona", "@": {"a": "b"}})
    assert words["@"] == {"a": "b"}
    assert tc.rest(words["Median rent"] + " (Eustat)") == ["Eustat"]
    assert tc.rest(words["{x} per person"].replace("{x}", "Cars")) == ["Cars"]


def test_page_gets_the_current_script(tmp_path):
    from transitlos.map.buildstamp import add_languages

    page = add_languages("<html><body>x</body></html>", tmp_path / "map.html")
    again = add_languages(page.replace("window.I18N = {", "window.OLD = {"), tmp_path / "map.html")
    assert again.count('id="i18nBoot"') == 1 and "window.OLD" not in again
    assert json.loads((tmp_path / "i18n" / "es.json").read_text(encoding="utf-8"))["@"]
