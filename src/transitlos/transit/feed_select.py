"""Which downloaded feeds serve an area (a city, a state): by the box of their stops, saved with every feed (``pyGTFSHandler.downloaders.utils.feed_bbox``).

A feed is not cut by state or city: a nationwide feed (Amtrak, intercity buses) or a multi-state agency belongs to every area it has stops in. ``feeds_for_area`` takes the
feeds of the folders given (their saved boxes are written first when a folder has none), keeps the ones with stops in the area and drops unusable folders and duplicated
copies, ready for ``state_candidates`` (which clips the loaded feeds to the area).

    feeds = feeds_for_area([state_gtfs_dir, us_wide_dir], state_geometry)
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Sequence, Union

from pyGTFSHandler.downloaders.utils.feed_bbox import feed_touches_area

from transitlos.transit.profiles import drop_duplicate_feeds, usable_feeds

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shapely.geometry.base import BaseGeometry

logger = logging.getLogger(__name__)


def _feed_dirs(root: Union[str, Path]) -> List[Path]:
    """The feed folders under ``root``: ``root`` itself when it is a feed, else its sub-folders that hold a ``stops.txt``."""
    root = Path(root)
    if (root / "stops.txt").is_file():
        return [root]
    return sorted(d for d in root.iterdir() if d.is_dir() and (d / "stops.txt").is_file()) if root.is_dir() else []


def feeds_for_area(roots: Sequence[Union[str, Path]], area: BaseGeometry, exact: bool = True, dedupe: bool = True) -> List[Path]:
    """The feed folders under ``roots`` with stops inside ``area`` (a shapely geometry in lon/lat), usable and without duplicated copies.

    Args:
        roots: Folders holding feed folders (a state's feeds, the nationwide ones, ...), or feed folders themselves.
        area: The area (shapely geometry, lon/lat).
        exact: Test the stops of a feed whose saved box meets the area's box (a nationwide feed's box meets almost every area); False keeps every feed whose box meets it.
        dedupe: Drop the older of two copies of the same service.

    Returns:
        The feed folders.
    """
    out: List[Path] = []
    for root in roots:
        for d in _feed_dirs(root):
            try:
                if feed_touches_area(str(d), area, exact=exact):
                    out.append(d)
            except Exception as e:  # an unreadable feed does not stop the others
                logger.warning(f"Feed '{d}' not tested against the area: {e}")
    out = usable_feeds(out)
    return drop_duplicate_feeds(out) if dedupe and len(out) > 1 else out
