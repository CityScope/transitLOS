"""What a nation-wide page says about its country: the names of its levels, the nation, the short codes of its first level.

The tables of a nation-wide map have fixed places for the levels (``state``, ``county``, ``place``, ``district``, ``section``: first level of the country to the census section), whatever the country
calls them. The names come from the country's level schema in pyCensus, so a new country needs none of its own; a study can replace any name and add levels of its own (the US congressional districts).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Dict, Iterable, Mapping, Optional

#: level of the page's tables -> global level of pyCensus
SLOTS = {"state": "region", "county": "subregion", "place": "municipality", "district": "district", "section": "section"}
METRO, CORE = "UN metro area", "UN urban core"


def _letters(name: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(name)) if not unicodedata.combining(c))


def short_codes(names: Iterable[str], known: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """A different code of three letters for every name: the first letters, or, where two names would share them, the first letters of their words.

    Args:
        names: The names.
        known: Codes to use as they are.
    """
    out = {n: c for n, c in (known or {}).items()}
    todo = [n for n in dict.fromkeys(names) if n not in out]
    first = {n: re.sub(r"[^A-Za-z]", "", _letters(n)).upper()[:3] or _letters(n)[:3].upper() for n in todo}
    used = set(out.values())
    for n in todo:
        words = re.findall(r"[A-Za-z]+", _letters(n).upper()) or [first[n]]
        letters = "".join(words)
        # the first letters when they are free and nobody else wants them; then initials filled up with the last word; then any three letters in order
        tries = [first[n]] if sum(c == first[n] for c in first.values()) == 1 else []
        initials = "".join(w[0] for w in words)
        tries += [(initials + words[-1][1:])[:3]] if len(words) > 1 else []
        tries += [letters[0] + letters[i] + letters[j] for i in range(1, len(letters)) for j in range(i + 1, len(letters))]
        tries += [letters[:2] + str(i) for i in range(1, 10)] + [first[n]]
        out[n] = next((t for t in tries if len(t) >= min(3, len(letters)) and t not in used), first[n])
        used.add(out[n])
    return out


def country_view(country: str, first_level_names: Iterable[str] = (), labels: Optional[Mapping[str, str]] = None, codes: Optional[Mapping[str, str]] = None) -> dict:
    """The country part of a page's configuration: ``{"country": iso2, "nation_name", "labels": {level: name}, "codes": {name of a first level unit: short code}}``.

    Args:
        country: Country key, ISO code or name (``pycensus.levels.country_key``).
        first_level_names: Names of the units of the first level (they get the short codes).
        labels: Names that replace or extend the ones of the country's schema.
        codes: Short codes to use as they are.
    """
    from pycensus import levels

    key = levels.country_key(country)
    own = levels.global_labels(key)
    named = {slot: own[g] for slot, g in SLOTS.items() if g in own}
    named.update(metro=METRO, core=CORE)
    named.update(labels or {})
    return {"country": (levels.iso2(key) or key).lower(), "nation_name": levels.country_name(key), "labels": named, "codes": short_codes(first_level_names, codes)}
