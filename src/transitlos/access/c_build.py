"""Compiles a C file of the package on first use and again when it changes (gcc; OpenMP when available)."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Sequence


def shared_library(source: Path, name: str, needs: Sequence[Path] = ()) -> Path:
    """The shared library of a C file, compiled next to it (or into the ``search_core`` folder of the shared cache root when the package folder is read-only).

    Args:
        source: The C file.
        name: File name of the library.
        needs: Other C files it includes.
    """
    from transitlos.cache import get_cache_dir

    source = Path(source)
    changed = max(f.stat().st_mtime for f in (source, *needs))
    for folder in (source.parent, get_cache_dir("search_core", create=False)):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            lib = folder / name
            if not lib.exists() or lib.stat().st_mtime < changed:
                tmp = Path(tempfile.mkstemp(suffix=".so", dir=folder)[1])
                for flags in (["-fopenmp"], []):   # OpenMP when available, serial otherwise
                    r = subprocess.run(["gcc", "-O3", "-march=native", *flags, "-shared", "-fPIC", "-o", str(tmp), str(source), "-lm"], capture_output=True)
                    if r.returncode == 0:
                        break
                else:
                    raise RuntimeError(f"could not compile {source.name}: " + r.stderr.decode()[:500])
                tmp.replace(lib)
            return lib
        except OSError:
            continue
    raise RuntimeError(f"no writable folder for the compiled {source.name}")
