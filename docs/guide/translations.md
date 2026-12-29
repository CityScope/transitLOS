# Texts of the map pages and their translations

Every text a map can show is a row of one table, `src/transitlos/i18n/texts.csv`. Open it in a spreadsheet, change a translation and save it as CSV (UTF-8). Nothing else has to be edited: the next build writes the dictionaries of the page from it.

| column | content |
|---|---|
| `text` | the English text as it stands in the page. `{}` is a number, `{x}` and `{y}` a piece that is translated on its own, `{name}` one that is kept, `{any}` one that is dropped |
| `where` | the files of the code that show it |
| `same_as` | instead of translations: another text whose translation it shares, or `=` for a name, unit or code that is the same in every language |
| `es`, `ca`, `eu`, ... | the translation in each language |

The names and descriptions of the census columns are translated in pyCensus, because they belong to its data.

## See every text

```
python -m transitlos.map.texts --all all.csv
```

writes one file with everything a map can show, the census columns included.

## After changing a page

```
python -m transitlos.map.texts                 # what is missing
python -m transitlos.map.texts --add           # adds a row for each new text; fill in its translations
```

It reads the code of the pages, so it finds a text even when no tab, card or message shows it at that moment: a text of the code without a row, an empty translation, or one that lost its `{}`. A study with page code of its own gives its folder
too (`python -m transitlos.map.texts --add path/to/code`). `tests/test_translations.py` fails while something is missing.

Before a map is published, `python -m transitlos.map.translation_check http://localhost:8000/map.html` opens the built page and lists what still shows in English, which also covers the texts that come from the data.

The pages stay in English and are translated in the browser (`web/frontend/i18n.js`).
