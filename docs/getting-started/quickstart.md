# Quickstart

Stop scores of the stations of Cambridge, Massachusetts.

```python
import datetime as dt
from shapely.geometry import box
import geopandas as gpd
from pyGTFSHandler.downloaders import MobilityDatabaseCatalog
from transitlos import compute_stop_scores, download_and_prepare_stops

area = gpd.GeoDataFrame(geometry=[box(-71.12, 42.36, -71.09, 42.38)], crs=4326)   # Cambridge, MA
catalog = MobilityDatabaseCatalog()
feeds = catalog.download_feeds(catalog.search_feeds(area, official_only=True), "gtfs")

stops = download_and_prepare_stops(sorted(feeds), aoi=area)   # one row per station
stops = compute_stop_scores(stops.drop(columns=["mrc_score", "speed_score", "frequency_score", "stop_score"]))
print(stops[["stop_name", "headway_minutes", "avg_speed_kmh", "stop_score"]].head())
```

From stops to streets and residents: [example notebook](../examples/transit_level_of_service.ipynb).
