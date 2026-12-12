"""The New Path Engine scripts package.

Domain layout:
  - ``scripts/*.py``: core 3.5e/GURPS combat, rules, sheets, skills, noncombat, kernel bridge
  - ``scripts/gm/``: MCP server, 4-panel DM Screen, planning, scene SQLite journal, Notion writers
  - ``scripts/importers/``: D&D 3.5e / 5e / 40K / WFRP / GURPS / PRC8 / Temple+ converters
  - ``scripts/harvest/``: offline I:\\Sourcebooks harvesters and OCR verification scripts
  - ``scripts/canon/``: canon table, Stephanus verse addressing, TEATD realm tooling
  - ``scripts/fixtures/``: campaign benchmark and replay verification scripts

A compatibility finder aliases moved ``scripts.<name>`` imports to their
canonical ``scripts.<subpackage>.<name>`` module objects.
"""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import importlib.util
from pathlib import Path
import sys


_PKG_DIR = Path(__file__).resolve().parent
_SUBPACKAGES = ("gm", "harvest", "canon", "fixtures")


def _build_aliases() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for sub in _SUBPACKAGES:
        subdir = _PKG_DIR / sub
        if not subdir.is_dir():
            continue
        for py in subdir.glob("*.py"):
            if py.stem == "__init__":
                continue
            mapping[f"scripts.{py.stem}"] = f"scripts.{sub}.{py.stem}"
    return mapping


_ALIASES = _build_aliases()


class _AliasLoader(importlib.abc.Loader):
    def __init__(self, alias_name: str, canonical: str, origin: str | None) -> None:
        self.alias_name = alias_name
        self.canonical = canonical
        self.origin = origin
        self._orig_spec = None
        self._orig_package = None

    def create_module(self, spec):
        mod = importlib.import_module(self.canonical)
        self._orig_spec = getattr(mod, "__spec__", None)
        self._orig_package = getattr(mod, "__package__", None)
        return mod

    def exec_module(self, module) -> None:
        if self._orig_spec is not None:
            module.__spec__ = self._orig_spec
        if self._orig_package is not None:
            module.__package__ = self._orig_package
        sys.modules[self.alias_name] = module
        pkg = sys.modules.get("scripts")
        if pkg is not None:
            setattr(pkg, self.alias_name.rsplit(".", 1)[1], module)

    def get_code(self, fullname: str):
        if not self.origin:
            return None
        return compile(Path(self.origin).read_bytes(), self.origin, "exec")

    def is_package(self, fullname: str) -> bool:
        return False


class _MovedModuleFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        canonical = _ALIASES.get(fullname)
        if not canonical:
            return None
        if (_PKG_DIR / f"{fullname.rsplit('.', 1)[1]}.py").is_file():
            return None
        spec = importlib.util.find_spec(canonical)
        origin = spec.origin if spec else None
        return importlib.machinery.ModuleSpec(
            fullname,
            _AliasLoader(fullname, canonical, origin),
            origin=origin,
        )


if not any(isinstance(f, _MovedModuleFinder) for f in sys.meta_path):
    sys.meta_path.append(_MovedModuleFinder())
