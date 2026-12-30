# Level of service

A service pattern has a mode \(m\), a headway \(h\) (min), a speed \(v\) (km/h) and a walking distance \(d\) (m).

## Headway and waiting

`transit.direction_subset.direction_headway_minutes` and `transit.retime.headway` take the departure gaps \(g_i\) of one direction in a window of length \(T\). The time before the first and after the last departure is one more gap:

\[ h=\frac{\sum_i g_i^2}{T} \]

This is the gap that a passenger arriving at a random time falls into, so the mean wait is \(h/2\). With gaps of mean \(\bar g\) and coefficient of variation \(CV\), \(h=\bar g\,(1+CV^2)\). Irregular service therefore counts as less frequent.

**Default curve** (`scoring.frequency.frequency_score`, `scoring.params.headway_score`). \(H=1\) up to \(h_s=3\) min. Beyond, the elasticity of the score grows with the headway, \(\varepsilon(h)=p+q\ln h\), and integrating \(d\ln H/d\ln h=-\varepsilon(h)\) gives

\[ H(h)=\exp\!\Big(-\varepsilon(h_s)\ln\tfrac{h}{h_s}-\tfrac q2\ln^2\tfrac{h}{h_s}\Big) \]

## Speed

The speed is distance over time within 15 min on each side of the stop, dwell included. The distance is the straight line by default, or along the route (`transit.stops.download_and_prepare_stops`, `speed_method`).

**Default curve** (`scoring.speed.speed_score`), a Hill curve with \(M=1.15\), \(n=2\), \(V(30)=1\):

\[ V(v)=M\frac{v^n}{v^n+K^n},\qquad K=30\,(M-1)^{1/n} \]

With every curve, a service slower than 5 km/h (`scoring.params.V_LOW`) scores as 5 km/h.

## Mode

`scoring.mrc.mrc_score`: bus 0.800, tram 0.894, rail 1. Optional replacements, off by default: \(1/(1+CV^2)\) for the mode value (`MR_CV`) and a crowding factor (`comfort_score`).

## Walking

`scoring.walk_access.walk_decay`: full value for \(t\le t_p\) (200 m at 1.3 m/s), then

\[ D=\Big(1+\frac{t-t_p}{t_0}\Big)^{-p},\qquad t_0=t_{0,m}(1+k\,s) \]

with \(p=1\), \(k=2.5\), \(t_{0,m}\) = 6.6 (bus), 9.4 (rail), 14.55 min (tram) and \(s\) the stop score. A better stop is walked to from farther.

## One pattern

`scoring.stop_score.stop_score`:

\[ s=\min\big(1,\sqrt{MRC\cdot V}\;H\big),\qquad \text{level of service}=s\cdot D(t;s) \]

`scoring.params.stop_score` also offers a weighted product and a weighted power mean of exponent `agg_p` (1 arithmetic, 0 geometric, \(-1\) harmonic).

## Fitted curves

The fitted score (`fit.evidence.Options.score`, `country.share_model.params`) is a product:

\[ q = W(d)\;\min\Big(1,\;H(h)\,\Big(\tfrac{\min(v,150)}{30}\Big)^{\beta}\mu_m\Big) \]

The limit of 1 is `ScoreParams.stop_top`, on the scale of the score. \(\mu_{rail}=1\), \(\mu_{tram}=(1+\mu_{bus})/2\). The curve forms are in `scoring.curve_specs.values`:

| Curve | Form |
|---|---|
| walk, exponential | \(e^{-z}\), \(z=\max(d-r,0)/c\) |
| walk, Lomax | \((1+z)^{-b}\) |
| walk, Gaussian / Weibull | \(e^{-z^2}\) / \(e^{-z^b}\) |
| headway, pieces | constant elasticity in each headway range |
| headway, Hill | \(1/(1+((h-r)/h_0)^b)\) |

## Alternative shapes

`scoring.shapes` samples any curve as a table. numpy, C and JavaScript interpolate it the same way (`scoring.params.Curve`).
