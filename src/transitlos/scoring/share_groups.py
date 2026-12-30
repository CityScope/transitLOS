"""Groups of the survey areas, for the graphs of the transit share by level of service (``web/frontend/share_curves.js``): by urban area type, density of people and thirds of census variables.

    t = area_means(area, people, cells[list(COLUMNS)], n)      # of the cells of every area
    by = groupings(t, main_class(area, people, smod, n), place)      # [{"key", "name", "names", "colors", "of": group of every area, -1 = none}]

The thirds are taken inside each place (city, province), so a group never is one rich city against a poor one; density has fixed limits.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Optional

#: the settlement types of the Degree of Urbanisation (GHSL SMOD code: name, colour), largest first
SETTLEMENTS = {30: ("Urban centre", "#c2255c"), 23: ("Dense town", "#e07b00"), 22: ("Semi-dense town", "#b8860b"), 21: ("Suburban", "#1a9850"), 13: ("Village", "#0fa3b1"), 12: ("Dispersed rural", "#2a6fdb"),
               11: ("Mostly uninhabited", "#7b4fc9")}
SMOD = "urbanization_smod"
DENSITY, LIMITS = "population_per_km2_buffer_1km", (1500, 5000, 10000)       # people per km2 within 1 km
DENSITY_NAMES = ("Under 1,500 people/km²", "1,500 to 5,000", "5,000 to 10,000", "Over 10,000")
#: {key: (name, the columns that may hold it, for each place the first one with values)}. They need not be in the model: the graph compares groups, nothing is predicted from it. Of the ways to travel only
#: walking, a share of all trips: the transit share leaves it out.
THIRDS = {
    "walk": ("Walk share", ("walk_share", "walk_commute_share")),
    "income": ("Income", ("incomePerCapitaMean", "statcan_incomeTotalMedianRecipients", "medianHouseholdIncome")),
    "poverty": ("Poverty", ("poverty_share", "casen_poverty_rate")),
    "inequality": ("Income inequality (Gini index)", ("giniIndex",)),
    "nocar": ("Households without a car", ("zero_vehicle_households_share", "cbs_no_vehicle_rate")),
    "car": ("Households with a car", ("car_ownership_rate",)),
    "university": ("University education", ("university_share", "cbs_academic_degree_rate")),
    "basic": ("Primary education or less", ("education_basic_or_less_share", "education_primary_or_less_share")),
    "employment": ("Employment rate", ("employment_rate", "cbs_employment_rate")),
    "unemployment": ("Unemployment", ("unemployment_rate",)),
    "minority": ("Ethnocultural minority", ("minority_ethnicity_share", "ethnoculturalMinority_share", "dhc_nonwhite_share")),
    "white": ("White population", ("white_share", "dhc_white_share")),
    "black": ("Black population", ("dhc_black_share",)),
    "hispanic": ("Hispanic population", ("dhc_hispanic_share",)),
    "asian": ("Asian population", ("dhc_asian_share",)),
    "native": ("Native American population", ("dhc_native_share",)),
    "foreign": ("Foreign born", ("foreign_born_share",)),
    "under18": ("People under 18", ("under18_share",)),
    "over65": ("People over 65", ("over65_share",)),
    "workplaces": ("Workplaces density", ("workplaces_density",)),
    "household": ("Household size", ("householdSizeMean", "mean_household_size", "statcan_householdSizeMean", "ine_householdSizeMean", "cbs_householdSizeMean", "inegi_occupantsPerDwellingMean")),
    "renters": ("Renters", ("renter_households_share", "renter_rate", "renter_share", "cbs_renter_rate")),
    "rent": ("Rents", ("rent_per_home_mean", "rent_per_m2_mean")),
    "price": ("Home prices", ("price_per_home_mean", "price_per_m2_mean")),
    "homesize": ("Home size", ("home_size_m2_mean",)),
    "old": ("Homes built before 1945", ("dwellings_built_before_1945_share",)),
    "new": ("Homes built after 2000", ("dwellings_built_after_2000_share",)),
    "religious": ("Religious population", ("religious_share", "usrc_adherents_share", "cbs_religious_observant_share")),
    "jewish": ("Jewish population", ("cbs_jewish_share", "usrc_jewish_share")),
    "muslim": ("Muslim population", ("cbs_muslim_share", "usrc_muslim_share")),
    "social": ("Social status index", ("socialStatusIndex",)),
    "left": ("National election: left-wing parties", ("elec_national_left_share",)),
    "right": ("National election: right-wing parties", ("elec_national_right_share",)),
    "democrat": ("National election: Democrats", ("elec_national_democrat_share",)),
    "republican": ("National election: Republicans", ("elec_national_republican_share",)),
    "turnout": ("National election: turnout", ("elec_national_turnout_rate",)),
    "state_left": ("Regional election: left-wing parties", ("elec_state_left_share",)),
    "state_right": ("Regional election: right-wing parties", ("elec_state_right_share",)),
    "local_left": ("Local election: left-wing parties", ("elec_municipal_left_share",)),
    "local_right": ("Local election: right-wing parties", ("elec_municipal_right_share",)),
    "local_turnout": ("Local election: turnout", ("elec_municipal_turnout_rate",)),
}
THIRD_NAMES = ("Lowest third", "Middle third", "Highest third")
RAMP3, RAMP4 = ("#2a6fdb", "#b8860b", "#c2255c"), ("#2a6fdb", "#1a9850", "#e07b00", "#c2255c")
COLUMNS = (SMOD, DENSITY, *dict.fromkeys(c for _, cols in THIRDS.values() for c in cols))
KNOWN = 0.5         # part of an area's people a census value must cover
PART = 0.1          # part of the areas a factor must be known in, to be offered
FEWEST = 9          # areas of a place with a value, to cut it in thirds


def main_class(group: np.ndarray, people: np.ndarray, classes: np.ndarray, n: int) -> np.ndarray:
    """The class most of the people of every group (0 .. n - 1) live in; NaN without any."""
    t = pd.DataFrame({"g": group, "p": people, "k": classes}).dropna()
    t = t.groupby(["g", "k"], as_index=False)["p"].sum().sort_values("p").drop_duplicates("g", keep="last")
    return t.set_index("g")["k"].reindex(range(n)).to_numpy(float)


def area_means(area: np.ndarray, people: np.ndarray, cells: pd.DataFrame, n: int) -> pd.DataFrame:
    """The people-weighted mean of every column of ``cells`` in each area (0 .. n - 1); NaN where it covers less than :data:`KNOWN` of the people."""
    area, people = np.asarray(area), np.asarray(people, float)
    total, out = np.bincount(area, people, n), {}
    for c in cells:
        v = pd.to_numeric(cells[c], errors="coerce").to_numpy(float)
        ok = np.isfinite(v)
        known = np.bincount(area[ok], people[ok], n)
        out[c] = np.where(known > KNOWN * np.maximum(total, 1e-9), np.bincount(area[ok], (people * np.where(ok, v, 0))[ok], n) / np.maximum(known, 1e-9), np.nan)
    return pd.DataFrame(out)


def thirds(values: np.ndarray, place: np.ndarray) -> np.ndarray:
    """0, 1 or 2: the third of its place each value is in; -1 without a value or in a place with fewer than :data:`FEWEST`."""
    v = pd.Series(np.asarray(values, float))
    g = v.groupby(np.asarray(place))
    n, rank = g.transform("count"), g.rank(method="min")      # equal values (none at all, often) stay together
    return np.where(v.notna() & (n >= FEWEST), np.minimum((rank.fillna(1) - 1) * 3 // n.clip(lower=1), 2), -1).astype(int)


def groupings(means: pd.DataFrame, smod: np.ndarray, place: np.ndarray, each: bool = False, fine: Optional[np.ndarray] = None) -> list:
    """The groupings the areas have values for (:data:`SETTLEMENTS`, density, :data:`THIRDS`): known in :data:`PART` of all areas, or with ``each`` in half of the areas of one place (a graph of one place at a time).
    ``fine`` (boolean per area): the areas small enough for a census variable to say something about their people; the others are in no third."""
    fine = np.ones(len(means), bool) if fine is None else np.asarray(fine, bool)
    smod = pd.Series(np.asarray(smod, float))
    kinds = [k for k in SETTLEMENTS if (smod == k).any()]
    out = [{"key": "settlement", "name": "Urban area type", "names": [SETTLEMENTS[k][0] for k in kinds], "colors": [SETTLEMENTS[k][1] for k in kinds],
            "of": smod.map({k: i for i, k in enumerate(kinds)}).fillna(-1).astype(int).tolist()}]
    if DENSITY in means:
        d = means[DENSITY].to_numpy(float)
        out.append({"key": "density", "name": "Density", "names": list(DENSITY_NAMES), "colors": list(RAMP4), "of": np.where(np.isfinite(d), np.searchsorted(LIMITS, np.nan_to_num(d), side="right"), -1).tolist()})
    for key, (name, columns) in THIRDS.items():
        v = pd.Series(np.nan, means.index)
        for c in columns:
            if c in means:
                v = v.where(v.groupby(np.asarray(place)).transform("count") > 0, means[c].where(fine))        # a place has one source
        of = thirds(v, place)
        known = pd.Series(of >= 0)
        if known[fine].mean() > PART or (each and known.groupby(np.asarray(place)).mean().max() > KNOWN):
            out.append({"key": key, "name": name, "names": list(THIRD_NAMES), "colors": list(RAMP3), "of": of.tolist()})
    return out
