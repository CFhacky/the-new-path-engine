"""Deterministic parsers for the 3.5 creature stat blocks in the Codex export.

statblock.parse(text) reads one Codex creature row's full text and returns a
fight card in the shape of scripts/d35e_import.creature_card. It reads only
the fixed stat-block fields (and the fixed "Breath Weapon" phrase), never the
descriptive prose, and raises Unsupported naming the reason when a row's
block does not yield a fightable card.
"""

from .statblock import Unsupported, parse  # noqa: F401
