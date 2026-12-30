"""Rounding of the labels on the map."""
import re
from pathlib import Path

import transitlos


def test_labels_do_not_ask_for_zero_digits() -> None:
    """MapLibre reads ``max-fraction-digits: 0`` as not given: whole numbers need ``round``."""
    root = Path(transitlos.__file__).parent
    bad = [str(f.relative_to(root)) for f in root.rglob("*.js") if re.search(r"max-fraction-digits['\"]\s*:\s*0\b", f.read_text(encoding="utf-8"))]
    assert not bad
