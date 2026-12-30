import json

import numpy as np
import pandas as pd

from transitlos.map import col_select as cs


def table(n=600, seed=0):
    rng = np.random.default_rng(seed)
    los = rng.uniform(0, 80, n)
    df = pd.DataFrame({"population": rng.uniform(100, 5000, n), "level_of_service": los, "under18_share": rng.uniform(0, .3, n), "cars_per_capita": rng.uniform(0, 1, n),
                       "population_per_km2_buffer_1km": rng.uniform(100, 9000, n), "population_per_km2_buffer_3km": los * 100 + rng.normal(0, 100, n),
                       "white_share": rng.uniform(.4, .9, n), "black_share": rng.uniform(0, .3, n), "hispanic_share": rng.uniform(.05, .3, n), "asian_share": rng.uniform(0, .06, n),
                       "native_share": rng.uniform(0, .01, n), "ethnoculturalMinority_share": rng.uniform(0, .5, n), "foreign_born_share": rng.uniform(0, .4, n),
                       "elec_national_left_share": rng.uniform(0, 1, n), "elec_national_other_share": rng.uniform(0, .1, n), "elec_national_turnout_rate": rng.uniform(.4, .9, n),
                       "metro_population": 3e6, "functional_area_population": 4e6, "dwellings_built_after_2000_share": rng.uniform(0, .3, n), "unemployment_rate": rng.uniform(0, .2, n)})
    return df


def test_the_template_follows_the_topics_and_keeps_counts_and_shares():
    names = [c for c, _ in cs.template(False)]
    for must in ("Population", "Workplaces", "Population + workplaces", "Pregnancies", "Disabled population", "Median age", "Population per km2", "Household size (persons)",
                 "Cars per capita", "Active commute share", "Median trip time", "Median trip speed", "Median trip distance", "Secondary education", "Education: other tertiary share",
                 "Unemployment rate", "Mean income per person", "At-risk-of-poverty rate", "GDP per capita", "Gini index", "Foreign-born share", "Minority ethnoculture share",
                 "Election national: other share", "Election municipal: turnout rate", "Rent per m2", "Price per m2", "Owner households share", "Median year built",
                 "Dwellings per building", "WorldPop population", "UN metro area population", "Functional area population"):
        assert must in names, must
    assert "Municipality population" not in names and "Workplaces density" not in names      # not in the simplified list any more
    assert len(set(names)) == len(names)


def test_resolution_picks_the_best_buffer_and_the_main_groups_by_data():
    df = table()
    simple, concepts = cs.template_columns(list(df.columns), True)
    assert cs.best_buffer(simple, cs.column_stats(df, list(df.columns))) == "population_per_km2_buffer_3km"   # the one that goes with the level of service most
    assert cs.main_groups(df, list(df.columns)) == ["white_share", "hispanic_share", "black_share"]   # every group with a mean of at least 5 %: Asian (3 %) and native (0.5 %) are left out
    assert concepts["Cars per capita"] == "cars_per_capita" and concepts["Election national: other share"] == "elec_national_other_share"


def test_religions_are_groups_too_and_totals_are_not():
    rng = np.random.default_rng(1)
    n = 400
    df = pd.DataFrame({"population": rng.uniform(100, 5000, n), "white_share": rng.uniform(.5, .8, n), "catholic_share": rng.uniform(.15, .3, n), "lds_share": rng.uniform(.0, .02, n),
                       "southernBaptist_share": rng.uniform(.05, .15, n), "nondenominational_share": rng.uniform(.03, .08, n), "muslim_share": rng.uniform(0, .01, n),
                       "religious_share": rng.uniform(.4, .6, n), "adherents_share": rng.uniform(.4, .6, n), "congregations_share": rng.uniform(0, .1, n)})
    got = cs.main_groups(df, list(df.columns))
    assert got == ["white_share", "catholic_share", "southernBaptist_share", "nondenominational_share"]   # at least 5 %, largest first; the totals and the 1-2 % groups are left out


def test_the_street_density_and_centrality_columns_kept_are_the_most_influential_ones():
    df = table()
    rng = np.random.default_rng(1)
    df["streetLength_per_km2_radius_1km"] = rng.uniform(0, 20, len(df))
    df["nNodes_per_km2_radius_3km"] = df["level_of_service"] * 3 + rng.normal(0, 5, len(df))
    df["streetBetweenness1km"] = rng.uniform(0, 1, len(df))
    df["streetHarmonicCloseness3km"] = df["level_of_service"] / 10 + rng.normal(0, .3, len(df))
    stats = cs.column_stats(df, list(df.columns))
    assert cs.best_of(list(df.columns), cs.STREET_DENSITY, stats) == "nNodes_per_km2_radius_3km"
    assert cs.best_of(list(df.columns), cs.STREET_CENTRALITY, stats) == "streetHarmonicCloseness3km"
    assert cs.best_of(["population"], cs.STREET_DENSITY, stats) is None      # a map without street columns keeps none


def test_housing_columns_are_found_under_the_name_of_their_source():
    from transitlos.map.col_select import template_columns

    c = template_columns(["acs5_householdSizeMean", "ushs_listing_price_per_m2", "acs5_rentMedianGross", "acs5_homeValueMedian", "acs5_roomsMedian"], True)[1]
    assert (c["Household size (persons)"], c["Price per m2"], c["Rent per home"], c["Price per home"], c["Median dwelling size"]) == (
        "acs5_householdSizeMean", "ushs_listing_price_per_m2", "acs5_rentMedianGross", "acs5_homeValueMedian", "acs5_roomsMedian")
    c = template_columns(["ine_valor_tasado_total_eur_m2_2016", "ine_valor_tasado_total_eur_m2_2026", "home_size_m2_mean", "home_size_m2_median"], False)[1]
    assert c["Price per m2"] == "ine_valor_tasado_total_eur_m2_2026" and c["Median dwelling size"] == "home_size_m2_median"
