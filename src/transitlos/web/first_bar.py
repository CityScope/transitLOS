"""The top bar of a page that is still loading: level of service and value of the network, in the words of the page (``map/build/inject.py``)."""
from __future__ import annotations

from typing import Optional


def usd(v: float) -> str:
    """As ``__money.fmt`` of the page (``web/frontend/score_money.js``)."""
    for unit, name, fine in ((1e9, "G", 0), (1e6, "M", 1e8), (1e3, "k", 1e5)):
        if v >= (1e4 if name == "k" else unit):
            return f"${v / unit:.3g}G" if name == "G" else f"${v / unit:.{0 if v >= fine else 1}f}{name}"
    return f"${float(f'{v:.3g}'):,.0f}"


def html(los: float, people: float, value_usd: Optional[float]) -> str:
    """Level of service, value of the network (infrastructure and vehicles, market USD) and the same per person; without a value, the level alone."""
    text = f"<b>{los:.1f}</b>"
    return text + (f" &nbsp;|&nbsp; network <b>{usd(value_usd)}</b> \u00b7 <b>{usd(value_usd / people)}</b> per person" if value_usd else "")
