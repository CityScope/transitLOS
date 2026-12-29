"""The "Draw a new line" editor of the multi map page (a ``save_maplibre`` extension)."""
from __future__ import annotations

from pathlib import Path
from typing import Tuple

_DIR = Path(__file__).resolve().parent


def route_editor() -> Tuple[str, str]:
    """``(html, script)`` of the editor. The lines are read with ``window.__linesState()``.

    Returns:
        The toolbar and its script.
    """
    return tuple((_DIR / name).read_text(encoding="utf-8") for name in ("route_editor.html", "route_editor.js"))
