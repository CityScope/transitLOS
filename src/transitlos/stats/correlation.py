"""Which census variables go with the level of service of a place, once density is taken into account: :mod:`pycensus.stats.controlled` in transit words:

```python
out = correlation(los, density, weight, {"poverty_share": x1, "university_share": x2}, spatial_groups(cells))
out["r2_density"], out["variables"][0]      # {"name", "gain", "influence", "slope"}
```
"""
from __future__ import annotations

from typing import Optional, Sequence

import numpy as np

from geohierarchy.resolution import MEDIUM


def spatial_groups(h3_cells: np.ndarray, min_groups: int = 8, max_share: float = 0.3, valid: Optional[np.ndarray] = None, good_groups: int = 120) -> Optional[np.ndarray]:
    """Block of each H3 cell for held-out folds (:func:`pycensus.stats.folds.spatial_groups`). The page groups its cells in the same way (``corlive.js``).

    Args:
        h3_cells: The cells.
        min_groups: Fewest blocks.
        max_share: Largest share of the cells a block may hold.
        valid: Cells used; the others get ``""``.
        good_groups: Blocks wanted.

    Returns:
        Labels, or None with too few blocks.
    """
    from pycensus.stats import folds

    return folds.spatial_groups(h3_cells, min_groups=min_groups, max_share=max_share, valid=valid, good_groups=good_groups)


def correlation(los: np.ndarray, density: np.ndarray, weight: np.ndarray, variables: dict[str, np.ndarray], groups: np.ndarray, top: int = 12, seed: int = 0,
                resolution: Optional[dict[str, np.ndarray]] = None, min_resolution: int = MEDIUM, lon: Optional[np.ndarray] = None, lat: Optional[np.ndarray] = None,
                local_top: int = 12, anchors: int = 60, places: Optional[np.ndarray] = None, coarse: Sequence[str] = ()) -> Optional[dict]:
    """Held-out gain and influence of each census variable beyond density (:func:`pycensus.stats.controlled.correlation`).

    Args:
        los: Level of service of each cell.
        density: People per km2 around the cell (the control).
        weight: Population of each cell.
        variables: ``{name: values}``.
        groups: :func:`spatial_groups`.
        top: Variables kept.
        seed: Seed of the subsamples.
        resolution: ``{name: label per cell}`` (``geohierarchy.resolution``).
        min_resolution: Lowest label read.
        lon: Longitudes, for the local reading.
        lat: Latitudes.
        local_top: Variables read locally.
        anchors: Local models.
        coarse: Variables of low resolution, corrected with the others averaged over the same units.
        places: Place of each cell; each place is then compared only with itself.

    Returns:
        ``n``, ``r2_density``, ``r2_top``, ``r2_top_local``, ``reference_slope``, ``variables``, ``min_resolution``; None with too few cells.
    """
    from pycensus.stats import controlled

    return controlled.correlation(los, density, weight, variables, groups, top=top, seed=seed, resolution=resolution, min_resolution=min_resolution,
                                  lon=lon, lat=lat, local_top=local_top, anchors=anchors, places=places, coarse=coarse)
