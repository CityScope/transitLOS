"""Every text of the map pages in one table, ``i18n/texts.csv``: a row per text with where it is written and its translation in every language.

    python -m transitlos.map.texts                 # what the table lacks: texts of the code without a row, empty or wrong translations
    python -m transitlos.map.texts --add           # also adds a row, still to be translated, for each new text, and writes the ``where`` column again
    python -m transitlos.map.texts --all all.csv   # the whole list of a map, with the names of the census columns (which live in pycensus)

A study with page code of its own gives its folder too (``python -m transitlos.map.texts [--add] folder``). The table opens in any spreadsheet. ``text`` is the English text as the page shows it: ``{}`` stands for a number, ``{x}`` and ``{y}`` for a piece translated on its own, ``{name}`` for one kept as it is and
``{any}`` for one left out. ``same_as`` takes the place of the translations: another text whose translation it shares, or ``=`` for a name, a unit or a code that is the same in every language.
The dictionaries of the pages are made from it (:mod:`transitlos.map.translations`); nothing else has to be edited.
"""
from __future__ import annotations

from typing import Optional, Sequence

import argparse
import sys
from pathlib import Path

from fancymaps.i18n.bytext import COLUMNS, LANGUAGES, ByText  # noqa: F401
from fancymaps.i18n.scan import covers, texts_of  # noqa: F401
from fancymaps.i18n.table import load as shared_table
from fancymaps.panels.shared import SHARED

PACKAGE = Path(__file__).resolve().parents[1]
FILE = PACKAGE / "i18n" / "texts.csv"
PATTERNS = (     # codes, column names and sources: the same in every language
    r"^[A-Z][A-Z0-9]{1,9}$", r"^[A-Za-z0-9]+(?:_[A-Za-z0-9]*)+$", r"^[a-z]+(?:[A-Z][a-z]+)+$", r"^a\d+bis\d+$",
    r"^(?:INE|INEGI|CBS|Eustat|Destatis|Bundesagentur|US Census Bureau|US Religion Census|LEHD LODES|LODES|ACS \d|Decennial DHC|Ministry of (?:Interior|Finance)|Zensus \d|ACS\d)")
SOURCES = ("map/**/*.js", "map/**/*.py", "map/**/*.html", "web/**/*.js", "web/**/*.py", "country/*.py", "ranking/**/*.js", "ranking/**/*.py", "scenarios/*.py")
SKIP = {"texts.py", "translations.py", "translation_check.py", "i18n.js", "editor.py", "editor_js.js.d",   # from here on: the drawing tool and settings box of the first maps
        "editor_html_1.css.html", "editor_html_2.html", "control_panel_html.css.html"}


def _census() -> list:
    """Census names that pycensus translates."""
    from pycensus import i18n

    return i18n.literals("es")


#: texts these pages show whose translations are written in fancymaps' table only
FROM_FANCYMAPS = frozenset((
    "Adds to R²", "Aggregate", "Area", "Autonomous community", "Binned by", "Block", "Block group", "Census district", "Census section",
    "Census tract", "Close", "Compare with", "Contrast", "Correlate with", "Correlation", "County", "Curve", "Distribute by", "Distribution", "Go to",
    "Hide the controls (keep the legend)", "Hide the legend", "Highest first", "Level", "Lowest first", "Map", "Map settings", "Mean", "Median",
    "Municipality", "Nation", "No match", "None", "None (fixed)", "Opacity", "Opacity by", "Per", "Place", "Place or rank...", "Province", "Rank",
    "Rank by", "Rank with the active filters", "Ranking", "Search a column...", "Services probably missing", "Shape", "Show", "State", "Statistics",
    "Total", "Variable",
))


def _shared() -> list:
    """The rows of fancymaps' table that ``FROM_FANCYMAPS`` names."""
    return [{"text": r["en"], "where": "fancymaps", "same_as": "", **r} for r in shared_table(SHARED.parents[1] / "i18n" / "texts.csv").values()
            if r["en"] in FROM_FANCYMAPS]


TABLE = ByText(FILE, PACKAGE, SOURCES, SKIP, PATTERNS, _census, [SHARED], _shared)
rows, save, words, same, names, is_name = TABLE.rows, TABLE.save, TABLE.words, TABLE.same, TABLE.names, TABLE.is_name
scan, problems, update = TABLE.scan, TABLE.problems, TABLE.update


def full(path: Path) -> int:
    """Writes the whole list of a map: the table and the names and descriptions of the census columns, which pycensus keeps; the number of texts."""
    from pycensus import i18n

    table = rows()
    own, census = {r["text"] for r in table}, {lg: i18n.literals(lg) for lg in LANGUAGES}
    table += [{"text": t, "where": "pycensus", **{lg: census[lg].get(t, "") for lg in LANGUAGES}} for t in sorted(set().union(*census.values()) - own)]
    save(table, path)
    return len(table)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folders", nargs="*", type=Path, help="folders with the page code of a study")
    ap.add_argument("--add", action="store_true", help="add the new texts to the table")
    ap.add_argument("--all", type=Path, help="write the whole list, census columns included, to this file")
    a = ap.parse_args(argv)
    if a.add:
        print(f"{update(a.folders)} texts added to {FILE}")
    if a.all:
        print(f"{full(a.all)} texts in {a.all}")
    found = problems(a.folders)
    for title, key in (("texts of the code without a row", "new"), ("rows without a translation", "empty"), ("translations that lose a value", "holes"), ("same_as without its text", "lost")):
        print(f"{len(found[key])} {title}")
        for t, w in found[key]:
            print(f"   {t!r}  {w}")
    return 1 if any(found.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
