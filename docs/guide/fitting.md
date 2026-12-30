# Fitting the score to observed transit use

`transitlos.fit` finds the curves of the score (waiting, walk, speed, mode) from the transit shares of areas. It needs `torch`; a GPU for a country or several cities. A first example: `examples/fit_your_own_score.ipynb`.

| Module | What it does |
|---|---|
| `evidence` | the curves, their bands, the test of the surroundings and the test of a base |
| `spatial` | the errors that neighbouring areas share |
| `relation` | from level of service to share: a straight line per place; density and census around it |
| `national`, `cities` | the two uses: one country, several cities. They share no data and no values |
| `invented` | invented curves on the real services: which way of fitting finds them again |

## The order

1. **Speed**, with all modes equal, so that it takes everything it can. Then it is frozen.
2. **Waiting, walk, mode and the service around**, together. All pairs of waiting and walk curves (three and four forms, ten and twelve steepnesses), mode factors and weights and distances of the surroundings are tried.
3. **Density and census**, on what the finished level of service leaves. They change neither the mean nor the steepness of the line.

No form or literature value is asked for. A stop is never worth more than a train at 30 km/h without waiting (`evidence.STOP_TOP`): speed can make up for a slower mode or a wait, not go beyond.

## How the curves are chosen

Neighbouring areas miss the line together (the same river, the same employer), so a thousand neighbourhoods are not a thousand independent facts. `spatial` estimates how much error every area has of its own and how much it shares with those near it, and `evidence` weights every candidate curve by how likely the shares are with such errors. The result is the average of all curves with those weights, not the single best one, which jumps between fits.

Several cities have waiting, walk and mode of their own around common ones; the common ones are the result. The mode is the exception: cities differ most in it, and the middle of their values may suit none. It is the one factor that explains the shares best on average over the cities, every city counting the same.

**Band.** `band` holds the range with 90 % of the evidence for every curve, and at least the error the fit makes with invented curves, 90 % of the time (`invented.widened`: value ± 1.645 × `error`). The maps draw it hatched behind the curve.

## What is tested, not set

* **How far the service around counts.** A stop is worth more where the services around it are good too. Several distances, and none, are compared in every fit (`tests.surroundings`). A new place goes through the same test.
* **Whether a place has a base**: a share that no service explains. The evidence of a base of any size (0 to 90 % of the mean share) is set against that of none, both as likely beforehand; above 50 % the place gets one (`tests.base`). A very flat curve looks like a base, so the curves expected from the other places are used. A single place on its own has no such help and its answer is weaker; there `base="never"` leaves the base out and still reports the test.
* **Whether the way of fitting works**: `invented` draws curves of many forms, invents the shares of the real areas with them (the real services, survey sizes and shared errors) and fits them. `python <study>/..._fit.py invented` writes the table. Speed and mode are judged together ("speed and mode"): speed is fitted first and takes part of the mode's effect on purpose.

## A new place

* **Another city among the cities**: add its areas to the table (`cities_data`) and run the fit. Its base and its reach are tested by themselves. Under 15 areas a city has a line but does not count in the curves.
* **Another country**: write the tables of `national.Data` (`transitlos.country.fit_data`), run `national.run` and then `national.invented`.
* Compare what is left out of the fit with the literature score, which gets the same line, the same surroundings test and the same controls. Do not use a fit that loses.
