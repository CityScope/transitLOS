"""The development view is measured on the buffer density (3, 4 or 5 km) that correlates best with the level of service."""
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


def test_best_correlated_buffer_is_chosen():
    g = frame(population_per_km2_buffer_3km=lambda b, r: np.exp(np.log(b) + r.normal(0, 1.5, len(b))), population_per_km2_buffer_5km=lambda b, r: b * 1.0)
    assert density_field(g) == "population_per_km2_buffer_5km"


def test_falls_back_to_the_cell_density():
    assert density_field(frame()) == "pop_density"
