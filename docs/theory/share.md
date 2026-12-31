# Share model and scale

The transit share is transit / (transit + motorized).

## The line

For each place (`fit.relation.Relation.line`), with mean level of service \(\bar S\), mean share \(\bar y\) and base fraction \(f\in[0,0.9]\):

\[ p = f\bar y+\frac{\bar y(1-f)}{\bar S}\,S \quad\text{(clipped to }[10^{-6},1]) \]

With \(f=0\) the share is **proportional** to the level of service.

## Density and census

Controls \(X\) shift the **log-odds**, which is logistic in form (`Relation.__call__`, `scoring.share_link.share_of`):

\[ o=e^{\,\min(\max(r,-1),\,u)},\quad u=0.7\,\min\!\Big(1,\frac{\bar S_i}{0.5\,\bar S}\Big),\qquad p'=\frac{p\,o}{1-p+p\,o}\iff \operatorname{logit}p'=\operatorname{logit}p+r \]

\(r\) is the part of \(Xb\) that the level of service does not explain: its mean and its linear trend on the level of service are removed. The limits (`scoring.share_link.limited`) keep a place with hardly any service at hardly any transit use: density and census can double its odds at most, and nothing once there is no service. They cost no accuracy on areas left out. The area predictions \(\mu\) are then multiplied by \(1+\lambda+\tau\,(\bar S_i-\bar S)\), with \(\lambda,\tau\) chosen so that the mean share and the slope equal those of the line. So controls move single areas and not the line.

The strengths \(b\) minimise a weighted loss \(e^2+5\max(|e|-0.06,0)^2\) plus a ridge term, by Adam (`fit.relation.loss`, `fit.relation.fit`).

`fit.relation.controls_only` is the comparison without level of service: \(p=\sigma(\alpha_{\text{place}}+Xb)\).

## Scale of the level of service

A country's score is scaled so that its mean level of service equals the mean share divided by 0.9 (`fit.national.run`, constant `TOP`). Without controls or base, a level of 100 then stands for a 90 % share. The mapped level is capped at 100. The factor multiplies the four scores (`ScoreParams.scale`, `country.share_model.factor`), so each keeps its own scale: waiting, walking and mode from 0 to 1, speed 1 at 27.5 km/h and more above it. The most a stop is worth is 1: the fit is repeated until this limit and the scale agree.

## Inversion

`scoring.share_link.score_for_share` gives the level of service needed for a target share:

\[ S=100\,\frac{t'-\text{base}}{\text{slope}},\qquad t'=\frac{t/o}{1-t+t/o} \]

clipped to [0, 100]. `match_mean` and `match_mean_base` adjust slope or base to reproduce an observed mean share.
