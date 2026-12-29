"""The development view is measured on the density within 1 km."""
import geopandas as gpd
import numpy as np

from transitlos.map.build.stats_payload import density_field


def frame(**cols):
    n = 200
    rng = np.random.default_rng(1)
    base = np.exp(rng.normal(7, 1, n))
    los = 20 * np.log(base) + rng.normal(0, 5, n)
    data = {"level_of_service": los, "population": np.ones(n), "pop_density": base[::-1].copy()}
    data.update({k: f(base, rng) for k, f in cols.items()})
    return gpd.GeoDataFrame(data)


def test_the_nearest_buffer_is_used():
    g = frame(population_per_km2_buffer_1km=lambda b, r: b * 1.0, population_per_km2_buffer_5km=lambda b, r: b * 2.0)
    assert density_field(g) == "population_per_km2_buffer_1km"


def test_falls_back_to_the_cell_density():
    assert density_field(frame()) == "pop_density"
