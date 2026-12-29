import h3
import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold

from pycensus.stats.metrics import weighted_r2_score
from pycensus.stats.partial import heldout_ridge_r2
from transitlos.access.city_net import level_of_hexagons
from transitlos.map.build.area_stats import area_statistics


def table(seed=0):
    rng, cells = np.random.default_rng(seed), sorted(h3.grid_disk(h3.latlng_to_cell(40.4, -3.7, 8), 22))
    n = len(cells)
    dens = np.exp(rng.normal(8, 1, n))
    return pd.DataFrame({"h3_cell": cells, "population": rng.uniform(1, 500, n), "population_per_km2_buffer_3km": dens, "university_share": rng.uniform(0, 1, n), "poverty_share": rng.uniform(0, 1, n)}), \
        20 * np.log(dens) - 100 + rng.normal(0, 5, n)


def test_processes_give_the_same_statistics():
    t, level = table()
    runs = {("Fit", "base"): level, ("Fit", "dial"): np.minimum(level + 10, 100)}
    areas = {"metro": t, "core": t.iloc[200:900]}
    one, two = (area_statistics(areas, ["university_share", "poverty_share"], runs, None, w) for w in (1, 2))
    assert list(one) == list(two) == [(*k, a) for k in runs for a in areas]
    for k in one:
        assert one[k]["cells"] == len(areas[k[2]]) and one[k]["mean_los"] == two[k]["mean_los"]
        assert one[k]["correlation"]["variables"] == two[k]["correlation"]["variables"]
    assert one["Fit", "dial", "metro"]["mean_los"] > one["Fit", "base", "metro"]["mean_los"]


def test_level_of_hexagons_takes_the_mean_of_finer_cells_and_the_value_of_coarser_ones():
    a, b, c = (h3.latlng_to_cell(40.4 + i, -3.7, 9) for i in range(3))
    fine = sorted(h3.cell_to_children(a, 11))[:2]
    ids = np.array([int(x, 16) for x in (*fine, h3.cell_to_parent(b, 7))], np.uint64)
    np.testing.assert_allclose(level_of_hexagons(ids, np.array([1.0, 3.0, 0.0]), np.array([10.0, 50.0, 7.0]), [a, b, c]), [40.0, 7.0, 0.0])


@pytest.mark.parametrize("seed", range(3))
def test_heldout_ridge_is_the_exact_ridge(seed):
    rng = np.random.default_rng(seed)
    X, g, w = rng.uniform(0, 1, (900, 9)), rng.integers(0, 40, 900), rng.uniform(0.1, 300, 900)
    y = X @ rng.normal(0, 3, 9) + rng.normal(0, 1, 900)
    code, pred = pd.factorize(g)[0], np.zeros(900)
    for tr, te in GroupKFold(5).split(X, y, code):
        pred[te] = np.clip(Ridge(alpha=1e-3, solver="svd").fit(X[tr], y[tr], sample_weight=w[tr]).predict(X[te]), y[tr].min(), y[tr].max())
    assert heldout_ridge_r2(X, y, w, g) == pytest.approx(weighted_r2_score(y, pred, w), abs=1e-9)
