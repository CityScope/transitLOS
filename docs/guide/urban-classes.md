# Degree of urbanization classes and level-of-service goals

The "Investment needed" column of the Ranking tab measures how far each place is from a **level-of-service goal**, with one goal per class of the degree of urbanization. The classes and the default goals are in `transitlos.scenarios.goals`; a study can replace the goals.

## The classes

A cell takes the class of the 1 km cell of the **degree of urbanization** (GHS-SMOD R2023A, `pygeofeatures.urbanization`, the UN method endorsed by the UN Statistical Commission in 2020 and applied by Eurostat, the OECD and the World Bank) that its centre lies in. The cell's code is in the column `urbanization_smod`.

| Class | SMOD code | Default level-of-service goal | Default transit share goal |
|---|---:|---:|---:|
| Urban centre | 30 | 75 | 30 % |
| Dense urban cluster | 23 | 65 | 20 % |
| Semi-dense urban cluster | 22 | 55 | 15 % |
| Suburban or peri-urban | 21 | 40 | 10 % |
| Rural cluster | 13 | 20 | 7 % |

Low density rural (12), very low density rural (11) and water (10) have **no goal**: their cells count nothing toward the goals or the investment needed. The same definition applies in every country, so a dense neighbourhood is classed alike in Latin America and Germany.

## The goals

The goals are **not fitted and not from a standard**; they are a reasoned default, kept the same for every study unless it sets its own.

* The goal of the urban centre is **75**, frequent service close to every home. The other goals step down by 10 points per class (65, 55), to 40 for suburbs and 20 for rural places, where service of any kind is a matter of coverage.
* The scale is that of the fitted maps: the mean level of service of the territory is its mean transit share / 0.9, so 100 stands for a transit share of 90 % (`transitlos.fit.national`, and `scoring/build_presets.py` of the city science study). A goal is a level of service, not the share the scale stands for at that level: many cores have good service and a lower share.
* "Investment needed" = the construction cost of the place's network per person-point of level of service, times the person-points that the goals lack (for every cell below its class goal, residents times the shortfall). It uses the all-modes network and the same money and per options as the offer.

## Scenarios that share these limits

The classes of the degree of urbanization, the level-of-service goals, the transit share goals and the headway of the headway-change scenario are **one state for the whole page** (`window.__goals`, kept in the browser): the Ranking tab and the editor's scenarios (service goal, transit share goal, frequency dial) read and write the same values, so a change in one place changes all areas and both tabs. A study sets its own values with `transitlos.scenarios.goals.set_goals`, `set_shares` or `CityConfig.goals`.

| Scenario | Groups | Default |
|---|---|---|
| Service goal | the five classes of the degree of urbanization (the same in every area) | 20 / 40 / 55 / 65 / 75 |
| Transit share goal | the same five classes | 7 / 10 / 15 / 20 / 30 % of the trips by transit or motorized (walking and cycling left out) |
| Headway change | all routes | headway x 0.5, the frequency doubled (a value above 1 lengthens the headway and shows the money saved) |
| Custom scenario | the user's own lines drawn or deleted | none |

In the Ranking tab, **Investment for** picks which of these the "Investment needed" column costs: the capital the network needs per person-point of level of service times the points the goals lack (level of service goal; for the transit share goal the goal of each class is the score the place's fitted share link needs for its target share), or the vehicles bought or saved by the headway change, or the user's scenario where the place has it costed.
