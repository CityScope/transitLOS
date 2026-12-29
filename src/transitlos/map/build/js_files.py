"""Reading the JavaScript files of the panels."""
from __future__ import annotations

from pathlib import Path

from fancymaps.panels.shared import expand



_ORIG_FILE = str(Path(__file__).resolve().parent.with_suffix(".py"))   # the path of the module this one was split from




_JS_DIR = Path(_ORIG_FILE).resolve().parent / "js"   # the JavaScript of the panels lives in files next to this module


def _js_file(name: str) -> str:
    """Text of the JavaScript file ``name`` of the ``js`` folder, its ``//__FM__file#part`` lines replaced by fancymaps' shared functions."""
    return expand(_own(name))


def _own(name: str) -> str:
    """The file as transitLOS keeps it."""
    parts = _JS_DIR / (name + ".d")
    if parts.is_dir():   # a long file kept as ordered parts 01.js, 02.js, ... joined back unchanged
        return "".join(f.read_text(encoding="utf-8") for f in sorted(parts.glob("*.js")))
    return (_JS_DIR / name).read_text(encoding="utf-8")


def _js_template(name: str, values: list) -> str:
    """JavaScript file ``name`` with ``__PY_k__`` replaced by ``values[k]``."""
    text = _js_file(name)
    for k, v in enumerate(values):
        text = text.replace(f"__PY_{k}__", str(v))
    return text
