"""Which columns the census correlations of a city take."""
import geopandas as gpd
import h3
import numpy as np
from shapely.geometry import Point

from transitlos.map.build.stats_payload import correlation_payload


def test_no_score_or_prediction_among_the_variables():
    cells = sorted(h3.grid_disk(h3.latlng_to_cell(40.0, -3.0, 9), 20))
    r = np.random.default_rng(0)
    ll = np.array([h3.cell_to_latlng(c) for c in cells])
    dens = np.exp(8 + 40 * (ll[:, 0] - 40) + r.normal(0, 0.3, len(cells)))
    aged = r.uniform(0, 0.4, len(cells))
    los = 8 * np.log(dens) - 20 * aged + r.normal(0, 1, len(cells))
    g = gpd.GeoDataFrame({"h3_cell": cells, "population": r.uniform(10, 500, len(cells)), "population_per_km2_buffer_3km": dens, "level_of_service": los,
                          "level_of_service_literature": los * 1.5, "predicted_transit_share": los / 100, "over65_share": aged}, geometry=[Point(b, a) for a, b in ll], crs=4326)
    out = correlation_payload(g, [c for c in g.columns if c not in ("h3_cell", "geometry")])
    assert [v["name"] for v in out["variables"]] == ["over65_share"]


def test_only_the_density_of_workplaces_is_a_variable():
    from transitlos.map.build.stats_payload import _is_density

    assert not _is_density("workplaces_density") and not _is_density("renter_share") and not _is_density("street_length_m_per_km2_buffer_1km")
    for name in ("population_density", "pop_workplaces_density", "gba_population_per_km2_buffer_3km", "worldpop_population_per_km2_buffer_1km", "pop_workplaces_total_per_km2_buffer_3km", "dwelling_density"):
        assert _is_density(name), name
