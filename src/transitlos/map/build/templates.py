"""Reading the HTML, CSS and JavaScript templates of ``map/templates``."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Sequence

_DIR = Path(__file__).resolve().parent.parent / "templates"


def _template(name: str, values: Sequence = ()) -> str:
    """Text of the template ``name`` with every ``__PY_k__`` replaced by ``values[k]``, formatted as an f-string would."""
    text = (_DIR / name).read_text(encoding="utf-8")
    return re.sub(r"__PY_(\d+)__", lambda m: format(values[int(m[1])], ""), text) if values else text
