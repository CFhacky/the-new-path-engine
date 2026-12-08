"""Creature-type target restriction: card ``type``, effect ``only`` /
``except`` / ``by_type``.

A card records its creature type and subtypes as stored data,
``"type": {"type": "undead", "subtypes": []}``; the type names are OpenTemple's
MonsterCategory (vendor/opentemple/Core/Systems/D20/MonsterCategory.cs:3-20).
An effect may carry

* ``only`` / ``except``: ``{"types": [...], "subtypes": [...]}``; a target
  matches when its type is listed or any of its subtypes is
  (TemplePlus scr/spell_utils.py:284 checkCategoryType is an any-of). A target
  outside the filter is unaffected: ``{"actor": j, "unaffected": "only"}``.
* ``by_type``: ordered branches ``{"types"/"subtypes": ..., "effect": {...}}``;
  the first match replaces the whole effect (``{"actor": j, "by_type": n}``):
  Cure Light Wounds harms undead (OpenTemple CureLightWounds.cs:46-109),
  Searing Light rolls other dice against undead and constructs
  (SearingLight.cs:48-124).

The gate runs after immunity and before spell resistance and the save
(HoldPerson.cs:122-155 checks the type before the save), so an unaffected
target draws no dice. A target card without ``type`` facing a filtered effect
is refused with the same ValueError by the reference and the kernel.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import abilities, roster as r  # noqa: E402
from test_characters import card  # noqa: E402

try:
    import kernel_bridge as bridge
    from test_native_combat import NATIVE, kernel
except ImportError:  # pragma: no cover
    NATIVE = False

UNDEAD = {"type": "undead", "subtypes": []}
CONSTRUCT = {"type": "construct", "subtypes": []}
HUMAN = {"type": "humanoid", "subtypes": ["human"]}
ORC = {"type": "humanoid", "subtypes": ["orc"]}
OOZE = {"type": "ooze", "subtypes": []}
ANIMAL = {"type": "animal", "subtypes": []}

# Cure Light Wounds (OpenTemple CureLightWounds.cs:46-109; TemplePlus Spell090
# lines 20-70): heal, but positive-energy damage of the same dice, Will for
# half, against undead.
CURE = dict(op="heal", target="other", value="1d8+5", by_type=[
    dict(types=["undead"], effect=dict(op="energy", target="other", kind="positive", value="1d8+5",
                                       save="will", dc=15, half=True)),
])
# Searing Light (OpenTemple SearingLight.cs:48-124 at CL 6): d8 x 3, undead
# d6 x 6, constructs d6 x 3. A branch replaces the whole effect, so each
# carries the spell resistance check again.
SEARING = dict(op="energy", target="other", kind="positive", value="3d8", sr=True, cl=6, by_type=[
    dict(types=["undead"], effect=dict(op="energy", target="other", kind="positive", value="6d6", sr=True, cl=6)),
    dict(types=["construct"], effect=dict(op="energy", target="other", kind="positive", value="3d6", sr=True, cl=6)),
])
# Hold Person (OpenTemple HoldPerson.cs:122-155): humanoids only, type first.
HOLD = dict(op="mod", target="other", stat="accuracy", value=-4, save="will", dc=16,
            only=dict(types=["humanoid"]))
# Living creatures: not construct, not undead (spell_utils.py:291-296).
LIVING = dict(op="energy", target="other", kind="negative", value="2d6", save="fort", dc=14,
              half=True, except_=None)
LIVING.pop("except_")
LIVING["except"] = dict(types=["construct", "undead"])
# Sunburst's orc branch (OpenTemple Sunburst.cs:94) by subtype.
ORCS = dict(op="energy", target="other", kind="positive", value="1d6",
            by_type=[dict(subtypes=["orc", "half_orc"], effect=dict(op="energy", target="other",
                                                                     kind="positive", value="4d6"))])
BURST = dict(op="energy", target="other", kind="positive", value="2d6", radius=30,
             only=dict(types=["undead", "ooze", "plant"]))
BURST_ALT = dict(op="energy", target="other", kind="positive", value="2d6", radius=30, secondary="1d6",
                 by_type=[dict(types=["undead"], effect=dict(op="energy", target="other",
                                                             kind="positive", value="5d6"))])

# Touch profiles: the filter tests the opponent before the attack roll.
# Disrupt Undead (TemplePlus Spell135): undead only. Searing Light as a ranged
# touch (Spell412): dice by type, a diceless choice made before the roll.
RAY = dict(op="profile", accuracy=8, touch=True, ranged=True, max_range=60, damage_kind="positive",
           fury=False)
DISRUPT = dict(RAY, dice="1d6", only=dict(types=["undead"]))
SEARING_RAY = dict(RAY, dice="3d8", by_type=[dict(types=["undead"], effect=dict(RAY, dice="6d6")),
                                             dict(types=["construct"], effect=dict(RAY, dice="3d6"))])

SPELLS = dict(Cure=CURE, Searing=SEARING, Hold=HOLD, Living=LIVING, Orcs=ORCS, Disrupt=DISRUPT,
              SearingRay=SEARING_RAY)
TARGETS = dict(undead=UNDEAD, construct=CONSTRUCT, human=HUMAN, orc=ORC, ooze=OOZE, animal=ANIMAL)


def caster(*effects, **changes):
    abilities_ = {f"Cast{n}": dict(time="main", effects=[e]) for n, e in enumerate(effects)}
    return card("Caster", abilities=abilities_, sr=0, saves=dict(fort=2, ref=2, will=2), **changes)


def foe(name, kind, **changes):
    if kind is not None:
        changes["type"] = kind
    return card(name, hp=80, sr=0, touch=12, dodge=8, saves=dict(fort=2, ref=2, will=2), **changes)


def duel(effect, kind, seed):
    state = r.start([caster(effect, type=HUMAN), foe("Foe", kind)],
                    [dict(id="Caster", team="a", position=[0, 0, 0]),
                     dict(id="Foe", team="b", position=[5, 0, 0])], seed, scoped=True)
    state["order"] = [0, 1]
    return state


def crowd(effect, seed, kinds=("human", "undead", "ooze", "construct")):
    sheets = [caster(effect, type=HUMAN)] + [foe(f"F{n}", TARGETS[k]) for n, k in enumerate(kinds)]
    actors = [dict(id="Caster", team="a", position=[0, 0, 0])] + [
        dict(id=f"F{n}", team="b", position=[5 + 5 * n, 0, 0]) for n in range(len(kinds))]
    state = r.start(sheets, actors, seed, scoped=True)
    state["order"] = list(range(len(actors)))
    return state


def events(log, key):
    return [e for e in log["events"] if key in e]


def dumps(x):
    return json.dumps(x, sort_keys=True)


class Validation(unittest.TestCase):
    def test_card_type_shape(self):
        self.assertTrue(foe("A", UNDEAD)["ready"])
        for bad in ({"type": "undead"}, {"type": "Undead", "subtypes": []},
                    {"type": "magicalBeast", "subtypes": []}, {"type": "fey", "subtypes": ["Fire"]},
                    {"type": "fey", "subtypes": ["fire", "fire"]}, "undead",
                    {"type": "fey", "subtypes": [], "extra": 1}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "invalid creature type"):
                abilities.validate_creature_type(bad)

    def test_effect_shapes(self):
        for e in (CURE, SEARING, HOLD, LIVING, ORCS, BURST, BURST_ALT, DISRUPT, SEARING_RAY):
            abilities.validate_effect(copy.deepcopy(e), {})
        cases = {
            "invalid creature type match": [dict(HOLD, only={}), dict(HOLD, only=dict(types=["elf"])),
                                            dict(HOLD, only=dict(types="humanoid")),
                                            dict(HOLD, only=dict(kinds=["undead"]))],
            "creature type filters need a targeted effect": [
                dict(op="guard", value=2, reply=dict(op="profile", accuracy=10, dice="1d6"),
                     only=dict(types=["undead"]))],
            "by_type cannot ride a cone": [dict(SEARING, cone=30)],
            "by_type needs a list of branches": [dict(SEARING, by_type=[])],
            "by_type branch needs an effect": [dict(SEARING, by_type=[dict(types=["undead"])])],
            "by_type replaces the effect on the same target": [
                dict(SEARING, by_type=[dict(types=["undead"], effect=dict(CURE["by_type"][0]["effect"],
                                                                          target="self"))]),
                dict(SEARING, by_type=[dict(types=["undead"], effect=dict(HOLD))]),
                dict(SEARING, by_type=[dict(types=["undead"], effect=dict(RAY, dice="1d6"))]),
                dict(SEARING_RAY, by_type=[dict(types=["undead"], effect=SEARING["by_type"][0]["effect"])]),
                dict(SEARING, by_type=[dict(types=["undead"], effect=dict(SEARING["by_type"][0]["effect"],
                                                                          radius=10))]),
            ],
        }
        for message, effects in cases.items():
            for e in effects:
                with self.subTest(message, e=e), self.assertRaisesRegex(ValueError, message):
                    abilities.validate_effect(e, {})


class Reference(unittest.TestCase):
    def cast(self, spell, kind, seed):
        state = duel(SPELLS[spell], TARGETS[kind], seed)
        return r.step(state, dict(main="Cast0"))

    def test_unaffected_draws_no_dice(self):
        for seed in range(6):
            _, log = self.cast("Hold", "undead", seed)
            self.assertEqual(events(log, "unaffected"), [dict(actor=1, unaffected="only")])
            bare = r.step(duel(dict(op="mod", target="other", stat="accuracy", value=0), UNDEAD, seed),
                          dict(main="Cast0"))[1]
            self.assertEqual(log["dice"], bare["dice"])
            _, log = self.cast("Hold", "human", seed)
            self.assertFalse(events(log, "unaffected"))
            self.assertTrue(any(e.get("save") == "will" for e in log["events"]))
            _, log = self.cast("Living", "construct", seed)
            self.assertEqual(events(log, "unaffected"), [dict(actor=1, unaffected="except")])

    def test_cure_harms_undead(self):
        for seed in range(6):
            state, log = self.cast("Cure", "undead", seed)
            self.assertEqual(events(log, "by_type"), [dict(actor=1, by_type=0)])
            self.assertLess(state["units"][1]["native"]["hp"], 80)
            state, log = self.cast("Cure", "human", seed)
            self.assertFalse(events(log, "by_type"))

    def test_searing_light_dice(self):
        counts = {}
        for kind in ("undead", "construct", "human"):
            _, log = self.cast("Searing", kind, 1)
            counts[kind] = len(log["dice"])
        # One d20 for spell resistance, then 6d6 / 3d6 / 3d8.
        self.assertEqual(counts["undead"] - counts["construct"], 3)
        self.assertEqual(counts["construct"], counts["human"])

    def test_profile_gate(self):
        for seed in range(4):
            _, log = self.cast("Disrupt", "human", seed)
            self.assertEqual(events(log, "unaffected"), [dict(actor=1, unaffected="only")])
            self.assertEqual(log["dice"], [])
            _, log = self.cast("Disrupt", "undead", seed)
            self.assertTrue(log["dice"])
            _, log = self.cast("SearingRay", "construct", seed)
            self.assertEqual(events(log, "by_type"), [dict(actor=1, by_type=1)])

    def test_subtype_branch(self):
        _, log = self.cast("Orcs", "orc", 2)
        self.assertEqual(events(log, "by_type"), [dict(actor=1, by_type=0)])
        _, log = self.cast("Orcs", "human", 2)
        self.assertFalse(events(log, "by_type"))

    def test_untyped_target_refused(self):
        for spell in SPELLS:
            with self.subTest(spell), self.assertRaisesRegex(
                    ValueError, "creature type filter needs the target's creature type"):
                r.step(duel(SPELLS[spell], None, 0), dict(main="Cast0"))

    def test_area_filters_each_target(self):
        _, log = r.step(crowd(BURST, 4), dict(main="Cast0"))
        self.assertEqual([e["actor"] for e in events(log, "unaffected")], [1, 4])
        _, log = r.step(crowd(BURST_ALT, 4), dict(main="Cast0"))
        self.assertEqual(events(log, "by_type"), [dict(actor=2, by_type=0)])


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Kernel(unittest.TestCase):
    """r.step and bridge.turn on the same seeded dice, event for event."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def same(self, state, plan):
        with bridge.native(self.exe):
            python = r.step(copy.deepcopy(state), plan)
            native = bridge.turn(copy.deepcopy(state), plan)
        self.assertEqual(dumps(python[1]), dumps(native[1]))
        self.assertEqual(dumps(python[0]), dumps(native[0]))
        return python[1]

    def test_duels_match(self):
        seen = set()
        for spell, effect in SPELLS.items():
            for kind, record in TARGETS.items():
                for seed in range(5):
                    with self.subTest(spell, kind=kind, seed=seed):
                        log = self.same(duel(effect, record, seed), dict(main="Cast0"))
                        seen.update(k for e in log["events"] for k in ("unaffected", "by_type") if k in e)
        self.assertEqual(seen, {"unaffected", "by_type"})

    def test_areas_match(self):
        for effect in (BURST, BURST_ALT):
            for seed in range(5):
                with self.subTest(effect=effect, seed=seed):
                    self.same(crowd(effect, seed), dict(main="Cast0"))

    def test_untyped_target_refused_alike(self):
        for spell, effect in SPELLS.items():
            state = duel(effect, None, 0)
            with self.subTest(spell), bridge.native(self.exe):
                with self.assertRaises(ValueError) as python:
                    r.step(copy.deepcopy(state), dict(main="Cast0"))
                with self.assertRaises(ValueError) as native:
                    bridge.turn(copy.deepcopy(state), dict(main="Cast0"))
                self.assertEqual(str(python.exception), str(native.exception))
                self.assertEqual(str(native.exception), "creature type filter needs the target's creature type")

    def test_kernel_refuses_by_type_on_a_cone(self):
        state = duel(dict(SEARING["by_type"][0]["effect"]), UNDEAD, 0)
        state["sheets"][0]["rules"]["Cast0"]["effects"][0] = dict(SEARING, cone=30)
        state["sheets"][0]["rules"]["Cast0"]["effects"][0].pop("sr")
        with bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(state, dict(main="Cast0"))
        self.assertEqual(str(caught.exception), "by_type on a cone")


if __name__ == "__main__":
    unittest.main()
