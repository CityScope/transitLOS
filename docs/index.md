---
title: transitLOS
headline: "How good is the transit here?"
lead: "A transit level-of-service score for every street, H3 cell and census unit."
start: getting-started/installation/
examples: examples/transit_level_of_service_map/
map: examples/transit_level_of_service_result.html
art: "Transit level of service of Cambridge in hexagons, with rail lines and stations"
steps:
  - title: Stops
    text: "Mode, headway and speed score each station."
    code: "compute_stop_scores()"
  - title: Walk
    text: "The score decays with the walking distance."
    code: "compute_level_of_service()"
  - title: Cells
    text: "Scores on H3 cells and census units."
    code: "level_of_service_to_h3()"
  - title: Fit
    text: "Curves estimated from observed transit use."
    code: "transitlos.fit"
  - title: Maps
    text: "Web maps with scenarios and costs."
    code: "transitlos.map"
install: |
  pip install "transitlos @ git+https://github.com/CityScope/transitLOS.git"
usage: |
  from transitlos import compute_stop_scores, download_and_prepare_stops
  
  stops = download_and_prepare_stops("gtfs.zip", aoi=area)
  stops = compute_stop_scores(stops)
---

## Built on

| Package | Used for |
|---|---|
| [geohierarchy](https://cityscope.github.io/geohierarchy/) | H3 cells and census levels |
| [pygeofeatures](https://cityscope.github.io/pyGeoFeatures/) | OpenStreetMap extracts and features |
| [pyCensus](https://cityscope.github.io/pyCensus/) | census and population |
| [fancymaps](https://cityscope.github.io/fancymaps/) | maps |
| [pyGTFSHandler](https://cityscope.github.io/pyGTFSHandler/) | GTFS feeds |
| [UrbanAccessAnalyzer](https://cityscope.github.io/UrbanAccessAnalyzer/) | streets and walking distances |
