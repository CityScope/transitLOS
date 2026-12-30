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
    assert 0.0 <= np.mean(flags[100:] != None) < 0.15  # noqa: E711  (about the share beyond two standard deviations, a few percent of the area)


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


def test_mostly_unbuildable_cells_are_never_more_housing():
    d, s = city()
    s2, d2 = s.copy(), d.copy()
    s2[:50] = 100                      # 50 cells much better served than their density gives (more housing)
    d2[:50] = np.minimum(d2[:50], 300)
    fit = potential.fit_potential(d2, s2)
    plain = potential.potential_flags(d2, s2, fit)
    assert (plain[:50] == "more_housing").mean() > 0.8
    ub = np.zeros(len(d2))
    ub[:50] = 0.9                      # those cells are parks, water or forest
    cut = potential.potential_flags(d2, s2, fit, unbuildable=ub)
    assert (cut[:50] == "more_housing").sum() == 0
    assert (cut[50:] == plain[50:]).all()   # buildable cells keep their flags
    under = np.where(np.arange(len(d2)) < 50, potential.UNBUILDABLE_MIN - 0.01, 0.0)
    assert (potential.potential_flags(d2, s2, fit, unbuildable=under) == plain).all()   # just under the limit keeps the flag


def test_a_cell_is_judged_by_the_peers_of_its_density():
    """The spread grows with the density: the worst of the dense cells are marked by the spread there, not by one spread for all; a few extreme cells do not move the limit."""
    rng = np.random.default_rng(5)
    x = rng.uniform(5, 10, 8000)
    los = np.clip(4 * (x - 4) + rng.normal(0, 1, 8000) * np.where(x > 8, 6, 1), 0.1, 100)
    x, los = np.r_[x, 9.5], np.r_[los, 1.0]
    fit = potential.fit_potential(np.exp(x), los)
    at, limit = fit["forward"]["peer_at"], fit["forward"]["peer_limit"]
    assert len(at) == potential.PEERS and limit[-1] < 3 * limit[0] < 0
    flags = potential.potential_flags(np.exp(x), los, fit)
    dense = x > 9
    assert flags[-1] == "more_transit" and 0.03 < (flags[dense] == "more_transit").mean() < 0.2
    more = los.copy()
    more[:40] = 100.0
    assert np.abs(np.array(potential.fit_potential(np.exp(x), more)["forward"]["peer_limit"]) - limit).max() < 1.5


def test_more_transit_needs_people_in_the_cell_itself():
    d, s = city()
    s[:20] = 1.0
    d[:20] = 20000
    fit = potential.fit_potential(d, s)
    assert (potential.potential_flags(d, s, fit)[:20] == "more_transit").all()
    own = d.copy()
    own[:20] = 50.0                    # nearly empty hexagons beside a dense quarter
    assert not (potential.potential_flags(d, s, fit, own_density=own)[:20] == "more_transit").any()


def test_housing_reads_the_own_density_and_transit_that_around():
    """A sparse cell in a dense, well-served quarter is more housing; a dense one in a sparse, served quarter is not."""
    rng = np.random.default_rng(5)
    x = rng.normal(7.5, 1.0, 4000)
    los = np.clip(10 + 60 / (1 + np.exp(-(x - 7.5) / 0.5)) + rng.normal(0, 4, 4000), 0.1, 100)
    around, own = np.exp(x), np.exp(x + rng.normal(0, 0.3, 4000))
    top = np.flatnonzero(x > 8.5)
    own[top[:20]] /= 20
    fit = potential.fit_potential(around, los, own_density=own)
    assert (potential.potential_flags(around, los, fit, own_density=own)[top[:20]] == "more_housing").mean() > 0.9
    assert not (potential.potential_flags(around, los, potential.fit_potential(around, los))[top[:20]] == "more_housing").any()
    assert fit["min_density"] == potential.fit_potential(around, los)["min_density"]
    assert {"ax", "ay"} <= set(potential.curve_points(fit)) and "ax" not in potential.curve_points(potential.fit_potential(around, los))
