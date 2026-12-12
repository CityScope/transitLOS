# Degree of urbanization classes and level-of-service goals

The "Investment needed" column of the Ranking tab measures how far each place is from a **level-of-service goal**, with one goal per class of the degree of urbanization. The classes and the default goals are in `transitlos.goals`; a study can replace the goals.

## The classes

A cell takes the class of the 1 km cell of the **degree of urbanization** (GHS-SMOD R2023A, `pycensus.land.urbanization`, the UN method endorsed by the UN Statistical Commission in 2020 and applied by Eurostat, the OECD and the World Bank) that its centre lies in. The cell's code is in the column `urbanization_smod`.

| Class | SMOD code | Default level-of-service goal | Default transit share goal |
|---|---:|---:|---:|
| Urban centre | 30 | 65 | 18 % |
| Dense urban cluster | 23 | 55 | 14 % |
| Semi-dense urban cluster | 22 | 45 | 10 % |
| Suburban or peri-urban | 21 | 30 | 7 % |
| Rural cluster | 13 | 15 | 5 % |

Low density rural (12), very low density rural (11) and water (10) have **no goal**: their cells count nothing toward the goals or the investment needed. The same definition applies in every country, so a dense neighbourhood is classed alike in Latin America and Germany.

## The goals

The goals are **not fitted and not from a standard**; they are a reasoned default, kept the same for every study unless it sets its own.

* The compact-core goal of **65** was chosen from the observed share of transit commuters against the level-of-service score in the maps' US and Canadian cities (Boston, San Francisco, Toronto): the share is flat below about 30, starts to count at about 50 to 60 and climbs fastest from about 60 to 80, so 65 is past the knee where the effect of service is largest. The other goals step down by 10 points per class (55, 45, 30), to 15 for rural places, where service of any kind is a matter of coverage.
* The observed curve mixes service with density (the best-served cells are the dense core), so it is evidence for the target, not an estimate of the effect. The fitted US score is smooth by construction (the odds of transit are proportional to `1 + A / eps`); the steeper stretch between about 50 and 80 is in the data, not in the form.
* "Investment needed" = the construction cost of the place's network per person-point of level of service, times the person-points that the goals lack (for every cell below its class goal, residents times the shortfall). It uses the all-modes network and the same money and per options as the offer.

## Scenarios that share these limits

The classes of the degree of urbanization, the level-of-service goals, the transit share goals and the headway of the headway-change scenario are **one state for the whole page** (`window.__goals`, kept in the browser): the Ranking tab and the editor's scenarios (service goal, transit share goal, frequency dial) read and write the same values, so a change in one place changes all areas and both tabs. A study sets its own values with `transitlos.goals.set_goals`, `set_shares` or `CityConfig.goals`.

| Scenario | Groups | Default |
|---|---|---|
| Service goal | the five classes of the degree of urbanization (the same in every area) | 15 / 30 / 45 / 55 / 65 |
| Transit share goal | the same five classes | 5 / 7 / 10 / 14 / 18 % (the observed commute shares at about the goal scores in the US maps' cities, rounded) |
| Headway change | all routes | headway x 0.5, the frequency doubled (a value above 1 lengthens the headway and shows the money saved) |
| Custom scenario | the user's own lines drawn or deleted | none |

In the Ranking tab, **Investment for** picks which of these the "Investment needed" column costs: the capital the network needs per person-point of level of service times the points the goals lack (level of service goal; for the transit share goal the goal of each class is the score the place's fitted share link needs for its target share), or the vehicles bought or saved by the headway change, or the user's scenario where the place has it costed.
