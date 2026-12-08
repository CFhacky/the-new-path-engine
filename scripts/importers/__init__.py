"""Plug-in registry for converters that make Codex rows executable.

Each module in this package converts one vendored source (vendor/<name>/) into
the engine's rule and effect definitions (scripts/abilities.py), the way
scripts/d35e_import.py does for D35E. A module exposes:

    NAME = "prc8"                       # status label: "<NAME>_converted"
    def codex_converted(edition, family, book, name) -> bool
    def codex_gap(edition, family, book, name) -> str | None   # optional

codex_converted is true only when the row compiles to an executable rule.
codex_gap names the specific reason a matched row does not compile (the
unsupported idiom, primitive or field), so failures are recorded per entry.
Adding a converter needs no edit outside its own module: corpus_coverage.py
and codex_bindings.py discover every module listed here at import time.
"""

import importlib
import pkgutil

_LOADED = None


def converters():
    global _LOADED
    if _LOADED is None:
        found = []
        for info in sorted(pkgutil.iter_modules(__path__), key=lambda i: i.name):
            if info.name.startswith("_"):
                continue
            module = importlib.import_module(f"{__name__}.{info.name}")
            if hasattr(module, "NAME") and hasattr(module, "codex_converted"):
                found.append(module)
        _LOADED = found
    return _LOADED


def status(edition, family, book, name):
    """Return (status, gap) for a Codex row no earlier adapter covers."""
    gaps = []
    for module in converters():
        if module.codex_converted(edition, family, book, name):
            return f"{module.NAME}_converted", None
        gap = getattr(module, "codex_gap", None)
        reason = gap(edition, family, book, name) if gap else None
        if reason:
            gaps.append(f"{module.NAME}: {reason}")
    return None, "; ".join(gaps) or None
