"""Alignment on creature cards and alignment-keyed effects.

A card may record its alignment, ``"alignment": "chaotic_evil"``: one of the
nine names of OpenTemple's Alignment enum (vendor/opentemple/Core/Systems/D20/
Alignment.cs:14-22), lower-cased, or 5e's "unaligned". A card whose source
gives none has none. A sheet's own alignment field ("LE", "lawful evil") is
read into those names (sheets.card_alignment).

The creature-type gate's matches (``only``, ``except``, ``by_type`` branches)
also take ``"alignments"``: any of lawful, chaotic, good, evil, the four flags
OpenTemple's spell scripts test (AlignmentExtensions.cs:33-51). A match holds
when each of its parts holds: its creature type part (any listed type or
subtype) and its alignment part (any listed flag set). So
``{"types": ["outsider"], "alignments": ["evil"]}`` is an evil outsider, the
arm HolySmite.cs:44-60 rolls 1d6 per caster level for.

* Holy Smite (OpenTemple Scripts/Spells/HolySmite.cs:33-110): good targets
  are unaffected (``except``), an evil outsider and an evil creature take
  different dice (``by_type`` in that order). Its neutral arm (half damage,
  quarter on a save) and its blinding rider are not in these fixtures.
* A holy weapon (OpenTemple Core/Systems/D20/Conditions/ItemEffects.cs:
  1571-1586): +2d6 on a hit when the victim's alignment has the evil flag, a
  profile ``by_type`` branch chosen before the attack roll.

A target card without ``alignment``, or "unaligned", is neutral on both axes:
it sets none of the four flags, so it takes the neutral arm (as true_neutral)
on the reference and the kernel alike. A card without ``type`` is not asked
for one by an alignment-only filter.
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

HUMAN = {"type": "humanoid", "subtypes": ["human"]}
OUTSIDER = {"type": "outsider", "subtypes": ["extraplanar"]}
TARGETS = {
    "evil outsider": (OUTSIDER, "chaotic_evil"),
    "good outsider": (OUTSIDER, "lawful_good"),
    "evil human": (HUMAN, "neutral_evil"),
    "good human": (HUMAN, "neutral_good"),
    "neutral human": (HUMAN, "true_neutral"),
    "lawful human": (HUMAN, "lawful_neutral"),
}

# Holy Smite at caster level 8 (HolySmite.cs:36-39): 4d8, 8d6 to an evil
# outsider, Will half; good creatures unaffected (:44-46, :103-110).
SMITE = dict(op="energy", target="other", kind="untyped", value="4d8", save="will", dc=16,
             half=True, sr=True, cl=8, only=dict(alignments=["evil"]),
             by_type=[dict(types=["outsider"], alignments=["evil"],
                           effect=dict(op="energy", target="other", kind="untyped", value="8d6",
                                       save="will", dc=16, half=True, sr=True, cl=8))])
# The same choice phrased the other way: everything but good.
SMITE_EXCEPT = dict(SMITE, only=None)
SMITE_EXCEPT.pop("only")
SMITE_EXCEPT["except"] = dict(alignments=["good"])
# Order's Wrath's opposite pair (OrdersWrath.cs: lawful unaffected, chaotic hit).
WRATH = dict(op="energy", target="other", kind="untyped", value="4d8", save="will", dc=16,
             half=True, only=dict(alignments=["chaotic"]))
# Alignment and type both named: a filter that names only the type does not
# need an alignment, and one naming only the alignment does not need a type.
TYPE_ONLY = dict(op="energy", target="other", kind="fire", value="1d6", only=dict(types=["outsider"]))
RAY = dict(op="profile", accuracy=8, dice="1d8", bonus=2, fury=False)
HOLY = dict(RAY, by_type=[dict(alignments=["evil"],
                               effect=dict(RAY, riders=[dict(kind="untyped", value="2d6")]))])

SPELLS = dict(Smite=SMITE, SmiteExcept=SMITE_EXCEPT, Wrath=WRATH, Holy=HOLY)


def caster(*effects, **changes):
    abilities_ = {f"Cast{n}": dict(time="main", effects=[e]) for n, e in enumerate(effects)}
    return card("Caster", abilities=abilities_, sr=0, saves=dict(fort=2, ref=2, will=2), **changes)


def foe(name, kind=None, alignment=None, **changes):
    if kind is not None:
        changes["type"] = kind
    if alignment is not None:
        changes["alignment"] = alignment
    return card(name, hp=90, sr=0, touch=12, dodge=8, saves=dict(fort=2, ref=2, will=2), **changes)


def duel(effect, target, seed):
    kind, alignment = TARGETS[target] if isinstance(target, str) else target
    state = r.start([caster(effect, type=HUMAN, alignment="lawful_good"), foe("Foe", kind, alignment)],
                    [dict(id="Caster", team="a", position=[0, 0, 0]),
                     dict(id="Foe", team="b", position=[5, 0, 0])], seed, scoped=True)
    state["order"] = [0, 1]
    return state


def events(log, key):
    return [e for e in log["events"] if key in e]


def dumps(x):
    return json.dumps(x, sort_keys=True)


class Validation(unittest.TestCase):
    def test_card_alignment(self):
        self.assertTrue(foe("A", HUMAN, "chaotic_evil")["ready"])
        for good in abilities.ALIGNMENTS:
            abilities.validate_alignment(good)
        for bad in ("CE", "Chaotic Evil", "evil", "neutral", "", None, ["chaotic", "evil"]):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "invalid alignment"):
                abilities.validate_alignment(bad)

    def test_effect_shapes(self):
        for e in SPELLS.values():
            abilities.validate_effect(copy.deepcopy(e), {})
        for bad in (dict(WRATH, only=dict(alignments=["neutral"])),
                    dict(WRATH, only=dict(alignments="chaotic")),
                    dict(WRATH, only=dict(alignments=[])),
                    dict(WRATH, only=dict(alignment=["chaotic"]))):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "invalid creature type match"):
                abilities.validate_effect(bad, {})


class Reference(unittest.TestCase):
    def cast(self, spell, target, seed):
        return r.step(duel(SPELLS[spell], target, seed), dict(main="Cast0"))

    def test_good_unaffected(self):
        for seed in range(5):
            for spell, key in (("Smite", "only"), ("SmiteExcept", "except")):
                for target in ("good outsider", "good human"):
                    _, log = self.cast(spell, target, seed)
                    self.assertEqual(events(log, "unaffected"), [dict(actor=1, unaffected=key)])
                    self.assertEqual(log["dice"], [])

    def test_evil_outsider_branch_needs_both_parts(self):
        for seed in range(5):
            _, log = self.cast("Smite", "evil outsider", seed)
            self.assertEqual(events(log, "by_type"), [dict(actor=1, by_type=0)])
            _, log = self.cast("Smite", "evil human", seed)
            self.assertFalse(events(log, "by_type"))
            self.assertFalse(events(log, "unaffected"))
            # Spell resistance d20, the Will save d20, then 4d8.
            self.assertEqual(len(log["dice"]), 6)
            _, log = self.cast("SmiteExcept", "neutral human", seed)
            self.assertFalse(events(log, "unaffected") + events(log, "by_type"))

    def test_axis(self):
        for seed in range(3):
            _, log = self.cast("Wrath", "lawful human", seed)
            self.assertEqual(events(log, "unaffected"), [dict(actor=1, unaffected="only")])
            _, log = self.cast("Wrath", "neutral human", seed)
            self.assertEqual(events(log, "unaffected"), [dict(actor=1, unaffected="only")])
            _, log = self.cast("Wrath", (HUMAN, "chaotic_good"), seed)
            self.assertFalse(events(log, "unaffected"))

    def test_holy_weapon_rider(self):
        hit = 0
        for seed in range(12):
            state, log = self.cast("Holy", "evil human", seed)
            self.assertEqual(events(log, "by_type"), [dict(actor=1, by_type=0)])
            _, plain = self.cast("Holy", "good human", seed)
            self.assertFalse(events(plain, "by_type"))
            hit += state["units"][1]["native"]["hp"] < 90
            self.assertGreaterEqual(len(log["dice"]), len(plain["dice"]))
        self.assertTrue(hit)

    def test_no_alignment_and_unaligned_are_neutral(self):
        for spell in SPELLS:
            for seed in range(3):
                _, neutral = self.cast(spell, (HUMAN, "true_neutral"), seed)
                for alignment in (None, "unaligned"):
                    with self.subTest(spell, alignment=alignment, seed=seed):
                        _, log = self.cast(spell, (HUMAN, alignment), seed)
                        self.assertEqual(dumps(log["events"]), dumps(neutral["events"]))

    def test_sheet_alignment_fields(self):
        import sheets
        for text, want in (("LE", "lawful_evil"), ("lawful evil", "lawful_evil"),
                           ("Always neutral", "true_neutral"), ("unaligned", "unaligned"),
                           ("chaotic_good", "chaotic_good"), ("any alignment", None)):
            self.assertEqual(sheets.card_alignment(text), want, text)
        import characters
        ed = ROOT / "examples" / "characters" / "editions"
        for stem, layout in (("pf1-hobgoblin", "pf1-statblock"), ("srd51-hobgoblin", "srd51-creature")):
            report = characters.compile_files([ed / f"{stem}.json"], ed / f"{stem}.overlay.json",
                                              ed / f"{layout}.layout.json")
            self.assertEqual(report["card"]["alignment"], "lawful_evil", stem)

    def test_parts_asked_for_separately(self):
        # An alignment-only filter does not need a type; a type-only one
        # does not need an alignment.
        r.step(duel(WRATH, (None, "chaotic_evil"), 0), dict(main="Cast0"))
        r.step(duel(TYPE_ONLY, (OUTSIDER, None), 0), dict(main="Cast0"))
        with self.assertRaisesRegex(ValueError, "creature type filter needs the target's creature type"):
            r.step(duel(SMITE, (None, "chaotic_evil"), 0), dict(main="Cast0"))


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
            for target in TARGETS:
                for seed in range(4):
                    with self.subTest(spell, target=target, seed=seed):
                        log = self.same(duel(effect, target, seed), dict(main="Cast0"))
                        seen.update(k for e in log["events"] for k in ("unaffected", "by_type") if k in e)
        self.assertEqual(seen, {"unaffected", "by_type"})
        self.same(duel(WRATH, (None, "chaotic_evil"), 1), dict(main="Cast0"))
        self.same(duel(TYPE_ONLY, (OUTSIDER, None), 1), dict(main="Cast0"))

    def test_no_alignment_and_unaligned_match(self):
        """A target without an alignment, or unaligned, takes the neutral arm
        on both engines."""
        for spell, effect in SPELLS.items():
            for target in ((HUMAN, None), (HUMAN, "unaligned"), (OUTSIDER, None)):
                for seed in range(4):
                    with self.subTest(spell, target=target, seed=seed):
                        log = self.same(duel(effect, target, seed), dict(main="Cast0"))
                        self.assertFalse(events(log, "by_type"))

    def test_refusals_alike(self):
        for spell, target, text in (
                ("Smite", (None, "chaotic_evil"), "creature type filter needs the target's creature type"),):
            state = duel(SPELLS[spell], target, 0)
            with self.subTest(spell, target=target), bridge.native(self.exe):
                with self.assertRaises(ValueError) as python:
                    r.step(copy.deepcopy(state), dict(main="Cast0"))
                with self.assertRaises(ValueError) as native:
                    bridge.turn(copy.deepcopy(state), dict(main="Cast0"))
                self.assertEqual(str(python.exception), str(native.exception))
                self.assertEqual(str(native.exception), text)


if __name__ == "__main__":
    unittest.main()
