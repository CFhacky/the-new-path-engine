"""Retsu's spiritual sense for fresh runs (owner ruling, 7 December 2026).

She knows something is there and its direction, but not its exact location,
and this sense alone allows no targeted attack. Range 60 ft; walls do not
block it. The historical replay keeps its recorded state (rehearsal.py) and is
refused here.
"""

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import sensing  # noqa: E402

RULING = (
    "Owner ruling, 7 December 2026 (migration/GM_RULINGS_REQUIRED.md"
    "#retsu-spiritual-sense-fresh-runs-7-december-2026): presence plus direction, 60 ft, not blocked by walls"
)
RANGE = 60


def spiritual_sense():
    """No line_of_effect: walls do not block it."""
    return dict(spiritual=dict(range=RANGE, source=RULING, determines="direction"))


def fresh(state):
    """A copy of a fresh-run state with Retsu's ruled sense declared."""
    if {"bundles", "played", "tape"} & set(state):
        raise ValueError("historical replay keeps its recorded state")
    out = copy.deepcopy(state)
    retsu = next((a for a in out["actors"] if a["id"] == "Retsu"), None)
    if retsu is None:
        raise ValueError("no Retsu in this scene")
    retsu["senses"] = dict(retsu.get("senses", {}), **spiritual_sense())
    sensing.validate_senses(retsu["senses"])
    return out
