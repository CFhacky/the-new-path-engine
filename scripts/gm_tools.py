"""Stable CLI and MCP entrypoint wrapper for scripts/gm/gm_tools.py."""

from __future__ import annotations

import importlib
import os
from pathlib import Path
import sys

_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

if __name__ == "__main__":
    os.environ["_GM_TOOLS_CLI"] = "1"
_impl = importlib.import_module("scripts.gm.gm_tools")

if __name__ == "__main__":
    os.environ.pop("_GM_TOOLS_CLI", None)
    sys.modules["scripts.gm_tools"] = _impl
    raise SystemExit(_impl.main())

sys.modules[__name__] = _impl
if "scripts" in sys.modules:
    setattr(sys.modules["scripts"], "gm_tools", _impl)
