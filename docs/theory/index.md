# Theory

The maths behind the package. Each statement names the function that does it.

| Page | Content |
|---|---|
| [Level of service](level_of_service.md) | waiting, walking, mode, speed |
| [Combining services](combining.md) | lines, stops, cells, surroundings |
| [Share model and scale](share.md) | from level of service to transit share |
| [Fitting](fitting.md) | evidence, shared errors, tests |
| [Scenarios, costs, potential](scenarios.md) | what changes if service changes |
| [Statistics](statistics.md) | equity, correlation, stability |
| [References](references.md) | works behind the methods |

Two scorings exist. The **default** score has fixed curves (`scoring.params.ScoreParams()`).
The **fitted** score has curves estimated from observed transit shares (`transitlos.fit`).
