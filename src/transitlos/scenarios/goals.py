"""Level-of-service goals by degree of urbanization: the default of every study, which a study can replace.

A place is sorted into five classes by the degree of urbanization (``pycensus.land.urbanization``, GHS-SMOD 1 km) of the cell: urban centre, dense urban cluster, semi-dense urban
cluster, suburban or peri-urban, rural cluster. Cells of low density and very low density rural (and water) have no goal: they count nothing toward the goals and the
"Investment needed" column of the Place rank tab. The limits and their sources are in ``docs/guide/urban-classes.md``.

    from transitlos.scenarios import goals
    goals.default_goals()               # [20, 40, 55, 65, 75]
    goals.set_goals([10, 25, 40, 50, 60])   # a study with its own goals, before it builds its maps
    goals.classify(smod_codes)          # class 0-4 of each cell, ``NO_GOAL`` where it has none
"""
from __future__ import annotations

import json
from typing import List, Optional, Sequence

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

#: ``(name, GHSL SMOD code, default level-of-service goal, default transit share goal in %)``, lowest class first. The shares are transit / (transit + motorized), the transit share of
#: the maps; see docs/guide/urban-classes.md.
CLASSES = (
    ("Rural cluster", 13, 20, 7),
    ("Suburban or peri-urban", 21, 40, 10),
    ("Semi-dense urban cluster", 22, 55, 15),
    ("Dense urban cluster", 23, 65, 20),
    ("Urban centre", 30, 75, 30),
)
#: class of a cell that has no goal (low density rural, very low density rural, water, no data)
NO_GOAL = 255

_goals: List[int] = [c[2] for c in CLASSES]
_shares: List[float] = [float(c[3]) for c in CLASSES]

#: headway of the "headway change" scenario as a multiple of today's: 0.5 = the frequency doubled (headway halved), for every mode; shared by all areas
DEFAULT_HEADWAY_X = 0.5


def default_goals() -> List[int]:
    """The goals in force: the defaults of ``CLASSES`` unless a study called ``set_goals``."""
    return list(_goals)


def set_goals(goals: Optional[Sequence[float]]) -> None:
    """Replace the goals (one per class, lowest first) for the maps built from now on; ``None`` restores the defaults.

    Args:
        goals: Five levels of service from 0 to 100, or None.
    """
    if goals is None:
        _goals[:] = [c[2] for c in CLASSES]
        return
    if len(goals) != len(CLASSES):
        raise ValueError(f"one goal per class ({len(CLASSES)}) is needed, got {len(goals)}")
    _goals[:] = [int(round(g)) for g in goals]


def default_shares() -> List[float]:
    """The transit share goals (%) in force, one per class."""
    return list(_shares)


def set_shares(shares: Optional[Sequence[float]]) -> None:
    """Replace the transit share goals (%) of the classes for the maps built from now on; ``None`` restores the defaults.

    Args:
        shares: Five shares in %, or None.
    """
    if shares is None:
        _shares[:] = [float(c[3]) for c in CLASSES]
        return
    if len(shares) != len(CLASSES):
        raise ValueError(f"one share per class ({len(CLASSES)}) is needed, got {len(shares)}")
    _shares[:] = [float(x) for x in shares]


def classes_json() -> str:
    """The classes for the page: ``[{"name", "smod", "goal", "share"}]`` with the goals and shares in force."""
    return json.dumps([{"name": c[0], "smod": c[1], "goal": g, "share": sh} for c, g, sh in zip(CLASSES, _goals, _shares)])


def classify(smod: Sequence) -> np.ndarray:
    """Class (0 to 4, lowest first) of each cell from its GHSL SMOD code; ``NO_GOAL`` for the cells without a goal.

    Args:
        smod: The SMOD code of each cell (``pycensus.land.urbanization.sample_smod``).

    Returns:
        A uint8 array with the class of each cell.
    """
    import numpy as np

    s = np.asarray(smod)
    out = np.full(s.shape, NO_GOAL, dtype=np.uint8)
    for k, c in enumerate(CLASSES):
        out[s == c[1]] = k
    return out


#: the page script that holds the goals: shared by every area and every frame of a page (and kept in the browser): goals, transit share goals and the headway of the headway-change scenario, read by the Place rank tab and the scenarios
STATE_JS = """(function(){
  if (window.__goals) return;   // one state per page, whoever includes the script first
  var KEY = 'transitlos.scenarios.goals.v2', C = %s, HX = %s, listeners = [];
  window.__urbanClasses = C;
  function stored() { try { var o = JSON.parse(localStorage.getItem(KEY)); return o && o.goals && o.goals.length === C.length ? o : null; } catch (e) { return null; } }
  var st = stored() || {goals: C.map(function(c) { return c.goal; }), shares: C.map(function(c) { return c.share; }), headway: HX};
  if (st.headway == null) st.headway = HX;
  function save() { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) {} listeners.forEach(function(f) { try { f(); } catch (e) {} }); }
  window.__goals = {
    goals: function() { return st.goals.slice(); }, shares: function() { return st.shares.slice(); },
    setGoal: function(i, v) { st.goals[i] = +v; save(); }, setShare: function(i, v) { st.shares[i] = +v; save(); },
    headway: function() { return st.headway; }, setHeadway: function(v) { st.headway = +v; save(); },
    on: function(f) { listeners.push(f); }
  };
  window.addEventListener('storage', function(e) { if (e.key === KEY) { var o = stored(); if (o) { st = o; listeners.forEach(function(f) { try { f(); } catch (x) {} }); } } });
})();"""


def state_script() -> str:
    """``<script>`` with ``window.__goals`` (goals and transit share goals shared by all areas of the page) and ``window.__urbanClasses``."""
    return "<script>" + STATE_JS % (classes_json(), DEFAULT_HEADWAY_X) + "</script>\n"
