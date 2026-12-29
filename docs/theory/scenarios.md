# Scenarios, costs, potential

## Headway scenarios

A headway factor \(x\) on a line re-times its departures evenly at \(x\,h\), and every station and cell is rescored (`access.headway_core.HeadwayNet`).

Vehicles of a line (`scenarios.headway.vehicles`), length \(L\), layover 0.15:

\[ n=\frac{2L(1+0.15)/v}{h} \]

The investment of a change is the change in vehicles times the vehicle price (`scenarios.headway.cost`). Freed vehicles count as money saved.

## Goals

One level-of-service goal and one share goal per urban class (`scenarios.goals`, degree of urbanisation). A share goal becomes a level of service through the share line, shifted to pass through the cell's share today (`country.scenarios.share_goal`, `scoring.share_link.score_for_share`).

**Search** (`HeadwayNet.search`): greedy. Each step raises the frequency of one line by ×1.25, at most ×3 in all: the line with the largest fall in summed shortfall \(\sum_{\text{cells}}\max(g-S,0)\) per unit cost of added vehicles. The shortfall counts cells, not people. It is a heuristic with no optimality guarantee.

**Sharing over areas** (`scenarios.line_people.line_shares`): each line's vehicles are split by the people it serves in each area, so areas add up.

For a country, goals are solved per class on a grid of settings and interpolated (`country.scenario_grid`).

## Costs

`costs.model`:

| Quantity | Rule |
|---|---|
| construction | cost per km × km + cost per station × stations, × the country's construction factor |
| operation | (hours × rate + km × rate) × price level × efficiency |
| maintenance | by route km and alignment |
| yearly value | \(C\,\dfrac{r}{1-(1+r)^{-T}}\), or \(C/T\) when \(r=0\) (the current setting, `costs.params.DISCOUNT_RATE`) |

`costs.network.network_costs` reports each figure as market money (PPP × price level), PPP money, and mean yearly incomes. Fleet includes turning (0.15, when running vehicles are given) and spare (0.20) vehicles. Sources: [Costs: sources](../guide/costs-sources.md).

## Development potential

`stats.potential.fit_potential` fits two increasing logistic curves by weighted least squares: level of service given log density, and log density given level of service. Two curves avoid the flattening of inverting a regression.

| Mark (`potential_flags`) | Conditions |
|---|---|
| more transit | among the worst 15 % of peers, ≥ 25 % below typical, dense enough, and its density predicts a high level |
| more housing | among the sparsest 15 % of peers, typical density ≥ 1.33 × its own, level ≥ the 75th percentile of served cells and ≥ 15, at least half buildable |

Peers are 8 equal-weight groups along the curve (`peer_limit`), so the limit follows the spread at each density.
