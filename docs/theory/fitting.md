# Fitting

`transitlos.fit` estimates the curves from the transit shares of survey areas. A country (`fit.national`) and a set of cities (`fit.cities`) are fitted separately.

## Candidates

`fit.evidence.Grid` computes each area's level of service under every candidate:

| Part | Candidates |
|---|---|
| headway | power, exponential, logistic from 3 min; 10 half-value points from 1.5 to 120 min |
| walk | power and exponential, starting at 114.8 or 300 m; 12 half distances from 60 to 5000 m |
| bus value | 7 values |
| surroundings | none, or 5 weights for each radius |

Order (`fit.evidence.estimate`): the speed exponent first with all modes equal (`speed_first`), then everything else with the speed fixed. Density and census come last.

## Errors that neighbours share

Neighbouring areas miss the line together, so they are not independent evidence. `fit.spatial.Group` models the errors with covariance

\[ \Sigma_{ij}=\delta_{ij}\,\sigma^2_{i}+a_ia_j\big(c_1e^{-d_{ij}/r_1}+c_2e^{-d_{ij}/r_2}\big),\qquad r_2>r_1 \]

The own variance \(\sigma^2_i\) mixes survey noise (more people asked, less noise) with area-specific error. Both \(\sigma\) and \(a\) grow with the share seen around the area and may differ by region. The parameters come from restricted maximum likelihood with weak penalties (`Group.fit`).

With \(\Sigma=LL^\top\), shares and candidates are whitened by \(L^{-1}\). Each candidate's log-likelihood uses its own best non-negative slope (and base) (`Group.log_likelihood`).

## Evidence-weighted average

The weight of candidate \(c\) is proportional to its likelihood, with equal prior weights on the grid (`fit.evidence.weights`):

\[ \hat f(x)=\sum_c w_c f_c(x),\qquad w_c\propto e^{\ell_c} \]

This is model averaging over the grid. Slope and base are maximised, not integrated out. `as_spec` then picks a simple curve within 0.02 of the average, or else the closest.

**Several places** (`common`). Each place has its own half values and bus value, spread log-normally around common ones. The spread is also averaged over. The single bus value finally used minimises the mean unexplained variance over places (`shared`, `misfit`).

## Uncertainty bands

The band is the 5 % and 95 % weighted quantiles of the candidate curves at each point (`_quantiles`, `_summary`). Each grid value stands for the values up to half-way to the next. It is pointwise, and reflects the listed forms only.

## Tests in every fit

**Surroundings.** The radius and weight with most evidence. Zero is allowed (`_summary`, `surroundings`).

**Base** (`base_test`). Compare the evidence of a base fraction from 18 values up to 0.9, equally likely, with that of no base:

\[ \text{gain}=\log\Big(\tfrac1{18}\sum_{f>0}E_f\Big)-\log E_0,\qquad P(\text{base})=\frac{1}{1+e^{-\text{gain}}} \]

A base is used if gain > 0 and the fit allows one. A flat curve mimics a base, so the curve weights expected from the other places serve as prior (`elsewhere`).

## Invented curves

`fit.invented` checks whether the method can recover a known truth, in the spirit of simulation-based calibration:

1. `truths` draws curves of many forms, including forms outside the grid.
2. `shares` invents shares on the real services, with the real sample sizes and shared errors.
3. `compare` fits them and reports bias, root-mean-square error, band coverage (90 % expected) and base detection.

## Held-out figures

Five folds of whole spatial blocks. Curves and relation are refitted without each fold (`national.run`, `cities.run`). The default ("literature") score goes through the same relation and folds. Fit quality is the people-weighted \(R^2\) (`scoring.share_fit.r2`).
