"""A nation-wide map of any country, built one unit (province, county, canton) at a time.

A study describes its country once (:class:`transitlos.country.spec.CountrySpec`: levels, feeds, service day, search reach, speed limits) and calls the steps with it:

    run       the stations of all the feeds, then the cells of every unit
    tables    the unit's own cells, sections and stops, and the coarser levels made of them
    columns   the same columns at every level
    chunks    the statistics tables of the page, the ranking and the click cards
    sample    the country's sample behind the statistics panel, its correlations and curves
    lines     route lines, timetables of the lines and the data of the map editor
    packs     what the browser needs to score the country again (stations, sampled cells, development markers)
    page      the scripts and the look of the page
    build     all of them, in order
    memsched  runs heavy jobs in memory-capped processes as the free memory allows

Every unit keeps ``<units folder>/<unit id>/results/...`` and ``.../scoring/...``; the national files are in ``data/``.
"""
