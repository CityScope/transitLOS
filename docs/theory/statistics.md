# Statistics

**Equity** (`stats.equity.equity_statistics`). People-weighted mean, median, share above thresholds and Gini coefficient \(G=1-2A\), with \(A\) the area under the Lorenz curve of level of service.

**Correlation beyond density** (`stats.correlation.correlation`). A spline of log density is the control. For each census variable: *gain*, the rise in \(R^2\) on held-out spatial blocks; *slope*, level-of-service points per standard deviation at equal density; *influence*, slope relative to that of density. Only census columns of high or medium resolution are read ([classes](https://cityscope.github.io/pyCensus/theory/resolution/)); where several cities are pooled, each is compared only with itself. Local effects use multiscale geographically weighted regression (pycensus), kept when held-out blocks confirm them. These are associations, not effects.

**Skill by service class** (`stats.share_skill`). \(R^2\), deviance skill and calibration.

**Benchmark** (`stats.share_models`). Boosted trees predict whole held-out metro areas.

**Stability** (`stats.stability`). Root-mean-square difference of log curves between random starts and between places.

**Buffer density** (`access.neighbourhood.density_within`). Sum of a count within a radius over the area of the cells counted.
