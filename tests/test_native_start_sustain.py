"""Sustained effects at encounter creation: ``abilities.validate_effect`` on the kernel.

``roster.start`` validates each effect of an actor's ``sustain`` entry with
``abilities.validate_effect`` and the caster's pools. The native start
request (native/src/start.rs) used to refuse any sustain entry with effects
("start sustain effects"); it now validates them itself
(native/src/start/effects.rs).

The oracle is ``roster.start``: for every effect below, as written and
mutated, the kernel's reply is the reference's state (mapping order
included) or its ValueError message. The kernel may refuse only where the
reference stops with another Python error, or where the message would need
the order of a Python set of several unknown fields.
"""

import collections
import copy
import json
import random
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters")]
import abilities, characters, roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
# One valid example (or more) of every op in abilities.OPS.
M = {"op": "mod", "target": "other", "stat": "accuracy", "value": -2}
H = {"op": "heal", "value": 3}
DIRECT_CAST_ONLY = [{"op": "weapon_boon", "kind": "fire", "value": "1d6", "rounds": 10,
                     "level": 1, "concentration": 5}]

EXAMPLES = [
    {"op": "adapt", "target": "other", "save": "will", "dc": 15, "group": "g"},
    {"op": "native_check", "skill": 12, "effects": [{"op": "cancel"}]},
    {"op": "native_check", "skill": 12, "modifier": -2, "effects": [H]},
    {"op": "quick_contest", "target": "other", "skill": 12, "resist": "will", "resist_modifier": 1, "effects": [M]},
    {"op": "opposed", "opponent": 5, "effects": [H]},
    {"op": "check", "dc": 15, "modifier": 2, "effects": [H, {"op": "check", "dc": 3, "effects": [H]}]},
    {"op": "concede"},
    {"op": "relocate", "target": "other", "destination": [40, 0, 0], "destination_plane": "abyss", "boundary": "planar"},
    {"op": "relocate", "destination": [9, 0, 0.5], "destination_plane": "astral", "boundary": "planar", "voluntary": True, "bypass_protection": "x"},
    {"op": "dismiss", "rule": "Summon", "range": 30},
    {"op": "disarm", "target": "other"},
    {"op": "frighten", "target": "other", "radius": 30, "save": "will", "dc": 19},
    {"op": "test", "stat": "wp", "modifier": 10, "kind": "fear", "dos": "plus_one", "fail_on": 96, "effects": [H], "fail": [M],
     "degrees": [{"min": 1, "effects": [H]}, {"min": 3, "effects": [M]}], "fail_degrees": [{"min": 0, "effects": [M]}],
     "opposed": {"stat": "wp", "modifier": -10, "kind": "fear"}},
    {"op": "power_roll", "dice": "2d10", "bonus": 3, "threshold": 10, "effects": [H], "fail": [M],
     "degrees": [{"min": 1, "effects": [H]}], "step": 5},
    {"op": "summon", "duration": 3, "count": "1d4+1", "concentration": 2},
    {"op": "dot", "target": "other", "value": "1d6", "kind": "acid", "rounds": 3, "now": True, "save": "ref", "dc": 14, "saved_rounds": 1,
     "ends": {"save": "fort", "dc": 12}, "group": "acid"},
    {"op": "entangle", "target": "other", "rounds": 3, "save": "ref", "dc": 13, "anchored": True, "escape": {"str": 20, "escape_artist": 20},
     "partial": {"anchored": False, "escape": {"str": 15}}},
    {"op": "entangle", "target": "other", "grapple": 12, "pulse": {"op": "energy", "target": "other", "kind": "bludgeoning", "value": "1d6+4"}},
    {"op": "energy", "target": "other", "kind": "fire", "value": "6d6", "save": "ref", "dc": 15, "half": True, "sr": True, "cl": 9,
     "spell": ["arcane", "evocation", "fire"], "empower": True, "maximize": True, "only": {"types": ["undead"], "alignments": ["evil"]},
     "by_type": [{"subtypes": ["fire"], "effect": {"op": "heal", "target": "other", "value": 2}}]},
    {"op": "energy", "target": "other", "kind": "fire", "value": 5, "cone": 30, "except": {"subtypes": ["fire"]}},
    {"op": "energy", "target": "other", "kind": "fire", "value": 5, "line": 60, "line_width": 10},
    {"op": "energy", "target": "other", "kind": "force", "value": "1d4+1", "packets": 3, "max_range": 100},
    {"op": "energy", "target": "other", "kind": "fire", "value": "5d6", "radius": 20, "center": "other", "limit": 4, "secondary": "2d6"},
    {"op": "area", "target": "other", "radius": 20, "rounds": 5, "center": "other", "max_range": 100, "pulse": "occupant", "enter": "each",
     "drift": 10, "tags": ["obscuring"], "effects": [{"op": "energy", "target": "other", "kind": "acid", "value": "2d6"}]},
    {"op": "area", "target": "other", "radius": 20, "rounds": 5, "tags": ["obscuring"], "effects": []},
    {"op": "mod", "target": "other", "stat": "str", "value": "-1d6", "until": "encounter", "turns": 3, "bonus": "enhancement/Core.Bull", "group": "g",
     "save": "fort", "dc": 14, "reflect_tag": "fear", "contexts": ["fear"]},
    {"op": "mod", "stat": "dr", "value": 5, "dr_bypass": "magic"},
    {"op": "mod", "stat": "str_set", "value": 18}, {"op": "mod", "stat": "concealment", "value": 20},
    {"op": "mod", "stat": "skill.hide", "value": 2}, {"op": "mod", "stat": "spell_dc.fire", "value": 1}, {"op": "mod", "stat": "char.tb", "value": 1},
    {"op": "mod", "stat": "test.fear", "value": 10}, {"op": "mod", "stat": "check.*", "value": 1},
    {"op": "heal", "value": "2d8", "from_pool": "ki"}, {"op": "restore", "pool": "ki", "value": 1},
    {"op": "guard", "value": 2, "reply": {"op": "profile", "accuracy": 3, "dice": "1d8"}},
    {"op": "hold", "target": "other", "bonus": 9, "escape": 15, "recharge": "1d4", "pulse": {"op": "energy", "target": "other", "kind": "bludgeoning", "value": 4}},
    {"op": "trip", "target": "other", "bonus": 9, "follow": {"op": "profile", "accuracy": 3, "dice": "1d8"}},
    {"op": "purge", "groups": ["g"]}, {"op": "remove", "group": "g"}, {"op": "substitute", "value": 4}, {"op": "save_bonus", "value": 4},
    {"op": "profile", "accuracy": 9, "dice": "1d8+3", "critical": 19, "multiplier": 3, "offsets": "iterative", "paid_slot": "ki", "extra_slots": 1,
     "power_category": "two_hand", "precision": "2d6", "precision_when": "denied_or_flanked", "ability_terms": {"attack": "str", "damage": "str", "halves": 3},
     "riders": [{"kind": "fire", "value": "1d6"}], "crit_riders": [{"kind": "fire", "value": "1d10", "per_multiplier": True}], "deceptive": -4,
     "on_hit": [M], "contact": [H], "scale": 2, "confirm": 4,
     "declare": {"name": "Stunning Fist", "cost": {"ki": 1}, "save": "fort", "dc": 15, "immunity": "stun", "effects": [M]}},
    {"op": "profile", "accuracy": 9, "dice": "1d8", "ranged": True, "touch": True, "ray_cl": 5, "max_range": 100, "close_range": 30,
     "riders": [{"kind": "fire", "value": 2}], "point_blank": True, "shoot_into_melee": True, "precise_shot": False, "damage_kind": "fire"},
    {"op": "profile", "accuracy": 9, "dice": "1d8", "nightmare": {"concentration": 12, "multiplier": 2}, "nonlethal_packets": ["base", "fury"],
     "drop_lowest": 1, "pen": 2, "primitive": True, "sb_damage": True, "ranged": False},
]
JUNK = [None, True, False, 0, -1, 1, 7, 101, 1.5, -4.0, 0.5, 2, "", "x", "magic", "silver or good", " - ", "2d6", "-1d6", "self", "other", "fort", "ki", "iterative", [], {}, ["a"], [0], ["fire"], {"op": "heal", "value": 1}, [{"op": "cancel"}], {"str": 5}, [[1]], {"a": []}]

EXAMPLES += [
    # DR bypass (owner ruling 2026-12-09): labels, strike properties, armor divisors.
    {"op": "mod", "stat": "dr", "value": 10, "dr_bypass": "Cold Iron and good or  magic"},
    {"op": "mod", "stat": "dr", "value": 5, "dr_bypass": "—"},
    {"op": "mod", "stat": "enhancement", "value": 3}, {"op": "mod", "stat": "overcome.silver", "value": 1},
    {"op": "profile", "accuracy": 4, "dice": "1d8", "overcomes": ["magic", "slashing"], "enhancement": 2},
    {"op": "profile", "accuracy": 4, "dice": "2d6", "armor_divisor": 0.5},
    # Ability damage, drain and their healing (abilities ABILITY_DAMAGE).
    {"op": "ability_damage", "target": "other", "ability": "str", "value": "1d6", "save": "fort", "dc": 15, "half": True},
    {"op": "ability_damage", "target": "other", "ability": "con", "value": 2, "drain": True},
    {"op": "ability_heal", "ability": "all", "drain": True}, {"op": "ability_heal", "ability": "dex", "value": "1d4"},
    {"op": "profile", "accuracy": 4, "dice": "2d6", "armor_divisor": 10},
    # Dice against an alignment (owner ruling 2026-12-09).
    {"op": "profile", "accuracy": 4, "dice": "1d8", "aligned_dice": [{"alignments": ["evil"], "value": "2d6"}]},
    {"op": "mod", "stat": "aligned_d6.good", "value": 2},
    # Untyped extra weapon dice (owner ruling 2026-12-09).
    {"op": "profile", "accuracy": 4, "dice": "1d8", "extra_dice": [{"value": "2d6", "living": True},
                                                                  {"value": "1d10", "per_multiplier": True, "drain": True}]},
    {"op": "pass"}, {"op": "reroll"}, {"op": "cancel"}, {"op": "recover"}, {"op": "release"}, {"op": "reflect"},
    {"op": "replace_ac", "value": 12}, {"op": "dodge_ac", "value": 2}, {"op": "inspect_resistance", "target": "other"},
    {"op": "dream_call", "target": "other"},
]
SET_ORDER = "start value the order of a set of unknown effect fields"


def caster():
    hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
    hob["card"]["pools"] = dict(hob["card"].get("pools") or {}, ki={"max": 3, "reset": "day"})
    return hob


def slots(e, out):
    if isinstance(e, dict):
        out.append((e, None))
        for k in list(e):
            out.append((e, k))
            slots(e[k], out)
    elif isinstance(e, list):
        for k in range(len(e)):
            out.append((e, k))
            slots(e[k], out)


def mutate(rng, effect, pool, names):
    """``effect`` with one to three faults: a field dropped, added, replaced
    by junk or by another effect, or a value wrapped."""
    e = copy.deepcopy(effect)
    for _ in range(rng.choice([1, 1, 1, 2, 3])):
        out = []
        slots(e, out)
        box, k = rng.choice(out)
        kind = rng.randrange(6)
        if k is None:
            key, donor = rng.choice(names), rng.choice(pool)
            box[key] = copy.deepcopy(donor[key] if key in donor and rng.random() < 0.6 else rng.choice(JUNK))
        elif kind == 0 and isinstance(box, dict):
            del box[k]
        elif kind == 1 and isinstance(box, list):
            box.append(copy.deepcopy(rng.choice(JUNK + [box[k]])))
        elif kind == 2:
            box[k] = copy.deepcopy(rng.choice(pool))
        elif kind == 3 and isinstance(box[k], (dict, list)) and box[k]:
            box[k] = {"x": box[k]} if rng.random() < 0.3 else [copy.deepcopy(effect)]
        else:
            box[k] = copy.deepcopy(rng.choice(JUNK))
    return e


@unittest.skipUnless(NATIVE, "Rust unavailable")
class NativeStartSustain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = subprocess.Popen([str(kernel())], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    text=True, encoding="utf-8")
        cls.hob = caster()
        cls.rule = next(n for n, x in cls.hob["rules"].items() if x.get("time") in ("main", "swift"))

    @classmethod
    def tearDownClass(cls):
        cls.proc.stdin.close()
        cls.proc.wait()
        cls.proc.stdout.close()

    def both(self, effects):
        """(the kernel's reply, the reference's outcome) for a caster sustaining ``effects``."""
        actors = [dict(id="A", team="a", position=[0, 0, 0],
                       sustain={self.rule: dict(rounds=3, range=30, effects=effects)}),
                  dict(id="B", team="b", position=[5, 0, 0])]
        reports = [self.hob, self.hob]
        request = dict(version=1, scope="simulation", start=dict(reports=reports, actors=actors, seed=3, scoped=True))
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()
        reply = json.loads(self.proc.stdout.readline())
        try:
            state = r.start(copy.deepcopy(reports), copy.deepcopy(actors), 3, True)
            want = {"state": json.loads(json.dumps(state))}
        except ValueError as exc:
            want = {"error": str(exc)}
        except Exception as exc:  # the reference crashes: the port must refuse
            want = {"crash": type(exc).__name__}
        return reply, want

    def test_every_op_has_an_example_and_the_examples_are_valid(self):
        examples = EXAMPLES + DIRECT_CAST_ONLY
        self.assertEqual({e["op"] for e in examples}, set(abilities.OPS))
        for e in examples:
            with self.subTest(effect=e):
                abilities.validate_effect(e, self.hob["card"]["pools"])

    def test_valid_sustained_effects_start_on_the_kernel(self):
        for e in EXAMPLES:
            with self.subTest(effect=e):
                reply, want = self.both([e])
                self.assertIn("state", want)
                # Key order too: the start reply keeps the reference's mapping order.
                self.assertEqual(json.dumps(reply), json.dumps(want))
        reply, want = self.both(EXAMPLES)
        self.assertEqual(json.dumps(reply), json.dumps(want))

    def test_temporary_hit_point_pools_are_at_least_one_point(self):
        """abilities TEMP_HP: the lowest roll of "NdS+K" is N+K."""
        pool = {"op": "mod", "stat": "temp_hp", "value": 5, "group": "g", "until": "encounter"}
        for good in (1, "1d10+5", "2d4-1", "1d6+0"):
            with self.subTest(value=good):
                reply, want = self.both([dict(pool, value=good)])
                self.assertIn("state", want)
                self.assertEqual(json.dumps(reply), json.dumps(want))
        for bad in (0, -3, "-1d4", "1d4-6", "1d6-1", "2d4-2"):
            with self.subTest(value=bad):
                reply, want = self.both([dict(pool, value=bad)])
                self.assertEqual(want.get("error", "").split(": ")[-1], "temporary hit points are a positive pool")
                self.assertEqual(reply, {"error": want["error"]})
        reply, want = self.both([dict(pool, stack=True)])
        self.assertEqual(reply, {"error": want["error"]})

    def test_effects_the_reference_refuses_are_refused_with_its_message(self):
        cases = [
            (DIRECT_CAST_ONLY[0], "a weapon boon must be cast directly"),
            ({"op": "check", "dc": 10, "effects": DIRECT_CAST_ONLY}, "a weapon boon must be cast directly"),
            ({"op": "x"}, "unknown effect x"),
            ({"op": "heal", "value": 3, "bogus": 1}, "unknown effect fields {'bogus'}"),
            ({"op": "heal", "value": "x"}, "invalid dice x"),
            ({"op": "heal", "value": 3, "from_pool": "mana"}, "missing healing pool"),
            ({"op": "restore", "pool": "mana", "value": 1}, "missing pool mana"),
            ({"op": "mod", "stat": "nope", "value": 1}, "unknown modifier"),
            ({"op": "ability_damage", "target": "other", "ability": "luck", "value": 1}, "unknown ability"),
            ({"op": "ability_damage", "target": "other", "ability": "str", "value": -1},
             "expected integer 0..100000, got -1"),
            ({"op": "ability_damage", "target": "other", "ability": "str", "value": 1, "drain": 1}, "drain is true or false"),
            ({"op": "ability_damage", "target": "other", "ability": "str", "value": 2, "half": True},
             "half requires a numeric saved effect"),
            ({"op": "ability_heal", "ability": "all", "value": 2}, "healing every score heals every point"),
            ({"op": "ability_heal", "ability": "all", "kind": "x"}, "unknown effect fields {'kind'}"),
            ({"op": "mod", "stat": "ac", "value": 1, "bonus": "Bad"}, "invalid bonus type"),
            ({"op": "energy", "target": "other", "kind": "fire", "value": 3, "save": "luck", "dc": 1}, "invalid save"),
            ({"op": "energy", "target": "other", "kind": "fire", "value": 3, "save": "ref", "dc": 1.5},
             "expected integer -100000..100000, got 1.5"),
            ({"op": "check", "dc": 10, "effects": [{"op": "pass"}]}, "window-only effect cannot be nested"),
            ({"op": "profile", "accuracy": 1, "dice": "1d6", "offsets": []}, "invalid slots"),
            ({"op": "summon", "duration": 3, "count": "1d4-5"}, "invalid summon count"),
            ({"op": "mod", "stat": "dr", "value": 5, "dr_bypass": "magic or Mithral-Steel"},
             "unknown DR bypass 'mithral-steel'"),
            ({"op": "mod", "stat": "dr", "value": 5, "dr_bypass": "magic and  or good"}, "unknown DR bypass 'magic and'"),
            ({"op": "mod", "stat": "ac", "value": 5, "dr_bypass": "magic"}, "invalid DR bypass label"),
            ({"op": "mod", "stat": "overcome.silver", "value": -1}, "expected integer 0..100000, got -1"),
            ({"op": "profile", "accuracy": 4, "dice": "1d8", "overcomes": ["magic", "magic"]}, "invalid DR properties"),
            ({"op": "profile", "accuracy": 4, "dice": "1d8", "armor_divisor": 2.0}, "invalid armor divisor"),
            ({"op": "profile", "accuracy": 4, "dice": "1d8", "aligned_dice": []}, "aligned_dice is a non-empty list"),
            ({"op": "profile", "accuracy": 4, "dice": "1d8",
              "aligned_dice": [{"alignments": ["evil", "evil"], "value": "2d6"}]}, "invalid aligned dice"),
            ({"op": "profile", "accuracy": 4, "dice": "1d8", "damage_kind": "fire",
              "aligned_dice": [{"alignments": ["evil"], "value": "2d6"}]},
             "aligned dice join weapon damage; this profile has none"),
            ({"op": "mod", "stat": "aligned_d6.good", "value": -1}, "expected integer 0..100000, got -1"),
            ({"op": "profile", "accuracy": 4, "dice": "1d8", "extra_dice": {}}, "extra_dice is a non-empty list"),
            ({"op": "profile", "accuracy": 4, "dice": "1d8", "extra_dice": [{"value": "1d6+1", "per_multiplier": True}]},
             "invalid extra dice"),
            ({"op": "profile", "accuracy": 4, "dice": "1d8", "extra_dice": [{"value": "1d6", "living": 1}]},
             "invalid extra dice"),
            ({"op": "profile", "accuracy": 4, "dice": "1d8", "ray_cl": 3, "ranged": True, "touch": True,
              "extra_dice": [{"value": "1d6"}]}, "extra dice join weapon damage; this profile has none"),
            ({"op": "mod", "stat": "aligned_d6.neutral", "value": 1}, "unknown modifier"),
            ({"op": "profile", "accuracy": 4, "dice": "1d8", "armor_divisor": 2, "damage_kind": "fire"},
             "an armor divisor acts on DR; this profile skips it"),
            ({"op": "dot", "target": "other", "value": 1, "kind": "acid"},
             "damage over time requires rounds or an ending save"),
        ]
        for effect, message in cases:
            with self.subTest(effect=effect):
                reply, want = self.both([effect])
                self.assertIn("error", want)
                self.assertEqual(want["error"], message)
                self.assertEqual(reply, want)
        deep = {"op": "heal", "value": 1}
        for _ in range(6):
            deep = {"op": "check", "dc": 1, "effects": [deep]}
        reply, want = self.both([deep])
        self.assertEqual((reply, want["error"]), (want, "effects nested too deeply"))

    def test_the_kernel_refuses_only_where_the_reference_crashes(self):
        cases = [
            ([{"op": "heal"}], "start input missing key value", "crash"),
            ([{"value": 3}], "start input missing key op", "crash"),
            ([7], "start input effect is not a mapping", "crash"),
            ([{"op": "heal", "value": 3, "from_pool": []}], "start input pool name: unhashable value", "crash"),
            ([{"op": "heal", "value": 3, "b1": 1, "b2": 2}], SET_ORDER, "error"),
            ([{"op": "mod", "stat": "dr", "value": 5, "dr_bypass": "maßic"}],
             "start value a DR bypass label outside ASCII", "error"),
        ]
        for effects, reason, outcome in cases:
            with self.subTest(effects=effects):
                reply, want = self.both(effects)
                self.assertEqual(reply, {"unsupported": reason})
                self.assertIn(outcome, want)

    def test_mutated_effects_match_the_reference(self):
        rng = random.Random(20261209)
        pool = EXAMPLES
        names = sorted({k for e in pool for k in e} | {"bogus", "bogus2"})
        tally, messages, wrong = collections.Counter(), set(), []
        for effect in pool:
            for _ in range(12):
                effects = [mutate(rng, effect, pool, names)]
                try:
                    reply, want = self.both(effects)
                except RecursionError:
                    continue
                if "unsupported" in reply:
                    allowed = "crash" in want or ("error" in want and reply["unsupported"] == SET_ORDER)
                    allowed = allowed or reply["unsupported"] == "start value a DR bypass label outside ASCII"
                    tally["refused"] += 1
                    if not allowed:
                        wrong.append((effects, reply, want))
                elif json.dumps(reply) == json.dumps(want):
                    tally[next(iter(want))] += 1
                    messages.add(want.get("error"))
                else:
                    wrong.append((effects, reply, want))
        self.assertEqual(wrong[:3], [])
        # The sample exercises accepted effects, refusals and many messages.
        self.assertGreater(tally["state"], 20)
        self.assertGreater(tally["refused"], 40)
        self.assertGreater(len(messages), 60)


if __name__ == "__main__":
    unittest.main()
