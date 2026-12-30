"""Other forms of the score on the same data: how far around a place counts, one or two distances at once, and a stop that is never worth more than a limit.

    from transitlos.fit import national, variants
    variants.write(lambda cap: national.Country(national.Data(folder), cap), out)      # run with TORCH_PYTHON -> text

Every form is judged twice: by the evidence of the shares (logarithm, against the best single distance) and by the R2 of areas left out, with the curves and weights of each fold found without it.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from itertools import combinations
from pathlib import Path
from typing import Callable, Optional, Sequence, Union

import numpy as np
import torch

from .evidence import AROUND, Grid, estimate, with_around, with_two

CAPS = (float("inf"), 1.0, 0.65, 0.4, 0.25)       # the most a stop is worth; a train at 30 km/h without waiting is 1
WEIGHTS = (*AROUND[1:], 4.0)


class Place(ABC):
    """What is compared: a country or several cities. ``names``: the distances; ``folds``: the areas kept in each; ``near``, ``wide``: the distances of the density in use."""

    options: object
    parts: Callable
    cells: Callable
    names: list
    folds: list
    near: int
    wide: int

    @abstractmethod
    def group(self, kept: np.ndarray) -> dict:
        """The areas ``kept`` as :func:`.evidence.estimate` takes them."""

    @abstractmethod
    def density(self, i: int) -> torch.Tensor:
        """Control columns of the density within the distance ``i``."""

    @abstractmethod
    def census(self, few: bool) -> torch.Tensor:
        """Control columns of the density and the census; ``few``: the short list of census columns."""

    @abstractmethod
    def r2(self, scores: Sequence, X: Optional[torch.Tensor] = None) -> float:
        """R2 of the areas left out; ``scores``: the cells' level of service of every fold."""


def around(p: Place, s: torch.Tensor, choice: tuple) -> torch.Tensor:
    """The cells' level of service with that around within every ``(part, weight)`` of ``choice``."""
    own = p.cells(s, 0, 0.0)
    return own + sum(p.cells(s, k, a) - own for k, a in choice)


def distances(p: Place, scores: list) -> list:
    """The surroundings of finished scores (that of everything, then those of the folds): rows ``(distances, evidence, R2 left out, weights)``, the best first, for none, one and two distances."""
    every, n = np.ones(len(p.folds[0]), bool), len(p.names)
    forms = [()] + [(k,) for k in range(1, n + 1)] + list(combinations(range(1, n + 1), 2))
    choice = [[tuple(zip(f, w)) for w in np.array(np.meshgrid(*[WEIGHTS] * len(f))).reshape(len(f), -1).T] if f else [()] for f in forms]
    best, evidence = [], np.zeros(len(forms))
    for j, kept in enumerate([every, *p.folds]):
        parts, total = p.parts(scores[j]).cpu().numpy(), 0
        for g, i in p.group(kept).values():
            g.fit(with_around(parts, (n // 2, 1.0), i))
            x = np.array([with_two(parts, c, i) if len(c) == 2 else with_around(parts, c[0] if c else (0, 0.0), i) for f in choice for c in f])
            total = total + g.log_likelihood(x).cpu().numpy()
        cut = np.split(total, np.cumsum([len(f) for f in choice])[:-1])
        if j == 0:
            evidence = np.array([np.logaddexp.reduce(c) - np.log(len(c)) for c in cut])
        best.append([f[int(c.argmax())] for f, c in zip(choice, cut)])
    rows = []
    top = evidence[1:n + 1].max()
    for k, f in enumerate(forms):
        if len(f) < 2 or evidence[k] >= np.sort(evidence[n + 1:])[-10]:       # the ten best pairs
            r = p.r2([around(p, s, b[k]) for s, b in zip(scores[1:], best[1:])])
            rows.append((" + ".join(p.names[i - 1] for i in f) or "none", evidence[k] - top, r, [round(float(a), 2) for _, a in best[0][k]]))
    return sorted(rows, key=lambda r: -r[1])


def densities(p: Place, scores: Sequence) -> list:
    """R2 left out with the density within one or two distances next to the finished level of service of the folds: rows ``(distances, R2)``, the best first."""
    X = [p.density(i) for i in range(len(p.names))]
    one = [((i,), p.r2(scores, X[i])) for i in range(len(X))]
    first = [f[0] for f, _ in sorted(one, key=lambda r: -r[1])[:4]]
    pairs = sorted({tuple(sorted((i, j))) for i in {*first, p.near} for j in range(len(X)) if i != j} | ({(p.near, p.wide)} if p.near != p.wide else set()))
    return sorted([(" + ".join(p.names[i] for i in f), r) for f, r in one + [(f, p.r2(scores, torch.cat([X[i] for i in f], 1))) for f in pairs]], key=lambda r: -r[1])


def fitted(p: Place, base: str, part: Optional[int] = None) -> tuple:
    """The curves of everything and of every fold, and their scores. ``part``: the only distance of the surroundings to try."""
    grid = Grid(p.options, p.parts)
    found = estimate(grid, p.group(np.ones(len(p.folds[0]), bool)), None if part is None else (part,), base)
    if hasattr(p, "based"):
        p.based = set(found["tests"]["with_base"])
    curves = [found["curves"], *(estimate(grid, p.group(k), (found["curves"]["part"],), "given")["curves"] for k in p.folds)]
    return curves, [p.options.score(c) for c in curves]


def write(place: Callable, out: Union[str, Path], base: str = "never", caps: Sequence[float] = CAPS) -> None:
    """Compares the forms and writes them as text.

    Args:
        place: ``cap -> Place``.
        out: The text file.
        base: As in :func:`.evidence.estimate`.
        caps: The limits of a stop to try.
    """
    lines = []

    def say(text: str) -> None:
        lines.append(text)
        print(text, flush=True)
        Path(out).write_text("\n".join(lines) + "\n")

    say("limit of a stop   R2 left out   bus   speed   around")
    part = None
    for cap in caps:
        p = place(cap)
        with torch.no_grad():
            curves, scores = fitted(p, base, part)
        c = [(x["part"], x["surroundings"]) for x in curves]
        r = p.r2([p.cells(s, *a) for s, a in zip(scores[1:], c[1:])])
        say(f"{'none' if np.isinf(cap) else cap!s:>15}   {r:11.3f}   {curves[0]['bus']:.2f}   {curves[0]['speed']:.2f}   {p.names[c[0][0] - 1] if c[0][0] else 'none'} x {c[0][1]:.2f}")
        if np.isinf(cap):
            free, part = (p, scores, c), c[0][0]
    p, scores, c = free
    say("\nservice around   evidence   R2 left out   weights")
    with torch.no_grad():
        rows = distances(p, scores)
    for name, e, r, a in rows:
        say(f"{name:>20}   {e:8.1f}   {r:.3f}   {a}")
    say("\ncensus columns   R2 left out")
    for name, few in (("all", False), ("short list", True)):
        say(f"{name:>20}   {p.r2([p.cells(s, *a) for s, a in zip(scores[1:], c[1:])], p.census(few)):.3f}")
    say("\ndensity within   R2 left out")
    for name, r in densities(p, [p.cells(s, *a) for s, a in zip(scores[1:], c[1:])]):
        say(f"{name:>20}   {r:.3f}")
