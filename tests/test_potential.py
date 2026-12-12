"""The development potential: curves between density and level of service, potentials and the flags built on them."""
import numpy as np

from transitlos.stats import potential


def city(n=4000, seed=0):
    rng = np.random.default_rng(seed)
    density = np.exp(rng.uniform(np.log(50), np.log(30000), n))
    los = np.clip(5 + 80 / (1 + np.exp(-(np.log(density) - 7.5) * 1.6)) + rng.normal(0, 6, n), 1, 100)   # an S curve, not a line in log density
    return density, los


def test_curves_follow_a_curved_relation_better_than_a_line():
    d, s = city()
    fit = potential.fit_potential(d, s)
    x = np.log(d)
    pred = potential._eval(fit["forward"], x)
    line = np.polyval(np.polyfit(x, s, 1), x)
    sse = lambda p: ((s - p) ** 2).sum()  # noqa: E731
    assert sse(pred) < 0.7 * sse(line)


def test_marks_what_was_planted():
    d, s = city()
    s2, d2 = s.copy(), d.copy()
    s2[:50] = 100                      # 50 cells much better served than their density gives (more housing)
    d2[:50] = np.minimum(d2[:50], 300)
    s2[50:100] = 2                     # 50 dense cells with almost no service (more transit)
    d2[50:100] = 20000
    flags = potential.potential_flags(d2, s2, potential.fit_potential(d2, s2))
    assert (flags[:50] == "more_housing").mean() > 0.8
    assert (flags[50:100] == "more_transit").mean() > 0.8
    assert 0.05 < np.mean(flags[100:] != None) < 0.35  # noqa: E711  (about the share beyond one standard deviation, not most of the area)


def test_potentials_have_the_sign_of_the_gap():
    d, s = city()
    fit = potential.fit_potential(d, s)
    p = potentials = potential.potentials(np.array([20000.0, 500.0]), np.array([5.0, 80.0]), fit)   # dense and unserved, sparse and well served
    assert p["transit_points"][0] > 0 > p["transit_points"][1]
    assert potentials["housing_factor"][0] < 1 < potentials["housing_factor"][1]


def test_a_sparse_underserved_cell_is_not_more_transit():
    d, s = city()
    fit = potential.fit_potential(d, s)
    flag = potential.potential_flags(np.array([60.0]), np.array([1.0]), fit)
    assert flag[0] != "more_transit"          # the density rule: under 1000 people per km2


def test_density_los_curves_never_decrease():
    import numpy as np

    from transitlos.stats import potential

    rng = np.random.default_rng(1)
    dens = np.exp(rng.uniform(np.log(50), np.log(20000), 4000))
    los = np.clip(25 * np.log(dens / 50) - 40 * (dens > 8000) + rng.normal(0, 6, 4000), 1, 100)   # service dips at the top: the data decrease there
    fit = potential.fit_potential(dens, los)
    pts = potential.curve_points(fit)
    assert np.all(np.diff(pts["y"]) >= -1e-9) and np.all(np.diff(pts["by"]) >= -1e-9)
