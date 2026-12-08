"""Uncanny Dodge: Arik keeps his Dexterity-dependent defences while flat-footed.

His dated level-20 sheet lists Uncanny Dodge. The card records it as
``dex_denial_loss: 0``, the shared field both engines read for retained
Dexterity: a flat-footed defender with it does not lose Dexterity to AC in the
attack window. Arik's compiled reactions include none that need Dexterity, so
the legal and rejected cases use the shared Zephyr Dance fixture, which is
refused when Dexterity to AC is denied.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples/characters"), str(ROOT / "tests")]
import pit, roster  # noqa: E402
from test_characters import card  # noqa: E402

ARIK = 0


def zephyr_spent(**defender):
    attacker = card(
        "Blade", abilities={"Strike": dict(time="main", effects=[dict(op="profile", accuracy=10, dice="1d8")])}
    )
    target = card(
        "Target",
        ac=20,
        abilities={
            "Zephyr Dance": dict(transcription="Zephyr Dance"),
            "Pass": dict(time="main", effects=[dict(op="heal", value=0)]),
        },
        **defender,
    )
    actors = [
        dict(id="Blade", team="a", position=[0, 0, 0]),
        dict(id="Target", team="b", position=[5, 0, 0], flat_footed=True),
    ]
    state = roster.start([attacker, target], actors, 2, scoped=True)
    state["order"] = [0, 1]
    state["units"][1]["native"]["all_out"] = True
    state["tape"] = [[20, 12], [8, 4]]
    after, log = roster.step(state, dict(main="Strike"))
    return "Zephyr Dance" in after["units"][1]["spent"]


class UncannyDodge(unittest.TestCase):
    def test_arik_card_records_retained_dexterity(self):
        for mode in ("measured", "bound"):
            self.assertEqual(pit.prepare(mode, "default")[ARIK]["card"]["dex_denial_loss"], 0)

    def test_legal_flat_footed_with_retained_dexterity_keeps_dex_reactions(self):
        self.assertTrue(zephyr_spent(dex_denial_loss=0))

    def test_rejected_flat_footed_without_it_loses_dex_reactions(self):
        self.assertFalse(zephyr_spent())


if __name__ == "__main__":
    unittest.main()
