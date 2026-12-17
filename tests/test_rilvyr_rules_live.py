"""Per-rule live coverage for every rule compiled for Rilvyr.

``pit.prepare`` compiles Rilvyr from his sheet, native supplement, acquisition
ledger and preparation. Over every mode (measured, open, bound), all 70
four-maneuver preparations under both stances, and the opt-in weapon-disarm
fixture, it yields the rules ``Completeness`` enumerates. Each rule maps in
``REGISTRY`` to one legal and one rejected live case. Maneuvers and stances
link the existing cases in ``test_rilvyr_repertoire_live``,
``test_qualification_tactics`` and ``test_repertoire``. The others are here.

A legal case fires the rule in the live resolver and asserts its effect and
any pool spent. A rejected case asserts the resolver's reason and that
Rilvyr's unit state, the open window and both hit-point totals are unchanged.
``scripts/rilvyr_rule_table.py`` renders the registry as
``migration/RILVYR_RULES.md``.
"""

import copy
import importlib
import itertools
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples/characters"), str(ROOT / "tests")]
import pit, roster as r  # noqa: E402
from test_rilvyr_repertoire_live import dice, snapshot  # noqa: E402

ARIK, RIL = 0, 1
MODES = ("measured", "open", "bound")
CARDS = {}


def cards(variant, school="P-WFGS"):
    key = (variant, school)
    if key not in CARDS:
        CARDS[key] = (
            pit.prepare("measured", school, weapon_disarm=True)
            if variant == "disarm"
            else pit.prepare(variant, school)
        )
    return CARDS[key]


def turn(variant="measured", school="P-WFGS", actor=RIL, gap=5, seed=1, round_=1):
    c = cards(variant, school)
    s = r.start(c, pit.actors(c, gap), seed, True)
    s.update(order=[actor, 1 - actor], adaptive=True, trace_choices=True)
    t = r.Turn(s)
    t.bind(actor, 1 - actor)
    t.swift = True
    t.moved = False
    t.round = round_
    return t


def attacks(t):
    return [e for e in t.events if e.get("attacker") == "Rilvyr"]


# name -> {variant, window, expenditure, reason, legal, rejected}
REGISTRY = {}


def register(name, variant, window, expenditure, reason, legal, rejected):
    REGISTRY[name] = dict(
        variant=variant,
        window=window,
        expenditure=expenditure,
        reason=reason,
        legal=legal,
        rejected=rejected,
    )


# Existing cases on the same compiled card.
REP = "test_rilvyr_repertoire_live.Entries"
QT = "test_qualification_tactics.Integration"
for name, window, expenditure, reason, legal, rejected in [
    ("Wall of Blades", "before", "one reaction; AC becomes max(current, 1d20+30)",
     "spent or cooling down", f"{REP}.test_wall_of_blades", f"{REP}.test_wall_of_blades"),
    ("Iron Heart Focus", "save", "one reaction; a failed save is rerolled",
     "spent or cooling down", f"{REP}.test_iron_heart_focus", f"{REP}.test_iron_heart_focus"),
    ("Moment of Perfect Mind", "pre_save", "one reaction; Concentration +31 replaces Will",
     "not Will", f"{REP}.test_moment_of_perfect_mind", f"{REP}.test_moment_of_perfect_mind"),
    ("Insightful Strike", "main", "none; damage 1d20+31 replaces weapon damage",
     "spent or cooling down", f"{REP}.test_insightful_strike", f"{REP}.test_insightful_strike"),
    ("Greater Insightful Strike", "main", "none; damage twice 1d20+31",
     "spent or cooling down", f"{REP}.test_greater_insightful_strike",
     f"{REP}.test_greater_insightful_strike"),
    ("Pearl of Black Doubt", "miss", "none; +2 AC per melee miss until his next turn",
     "effect already active", f"{REP}.test_pearl_of_black_doubt", f"{REP}.test_pearl_of_black_doubt"),
    ("Punishing Stance", "initial", "none; -2 AC, +1d6 physical on ordinary melee",
     "effect already active", f"{REP}.test_punishing_stance", f"{REP}.test_punishing_stance"),
    ("Iron Heart Surge", "main", "none; purges one declared group, +2 attack",
     "no qualifying condition",
     f"{QT}.test_surge_can_remove_a_declared_condition_without_removing_the_others",
     f"{QT}.test_surge_condition_and_recovery_gate"),
    ("Quicksilver Motion", "swift", "none; pays an extra move",
     "unreadied", f"{QT}.test_mobile_preparation_pays_for_extra_movement",
     "test_repertoire.Repertoire.test_live_resolver_accepts_readied_and_rejects_unreadied"),
]:
    register(name, "measured", window, expenditure, reason, legal, rejected)


class Case(unittest.TestCase):
    def fire(self, t, window, name):
        before = dict(t.u[RIL]["left"])
        with dice(t):
            self.assertTrue(t.fire(RIL, window, name))
        return {k: before[k] - v for k, v in t.u[RIL]["left"].items() if before[k] != v}

    def refuse(self, t, window, name, reason):
        state = snapshot(t)
        with dice(t):
            with self.assertRaisesRegex(
                ValueError, re.escape(f"illegal {window} action {name} ({reason})")
            ):
                t.fire(RIL, window, name)
        self.assertEqual(snapshot(t), state)


def case(name, variant, window, expenditure, reason):
    def wrap(cls):
        register(
            name, variant, window, expenditure, reason,
            f"{__name__}.{cls.__name__}.test_legal", f"{__name__}.{cls.__name__}.test_rejected",
        )
        return cls

    return wrap


@case("Ordinary", "measured", "main", "none; iterative attacks with the primary sword",
      "profile range")
class Ordinary(Case):
    def test_legal(self):
        t = turn()
        self.assertEqual(self.fire(t, "main", "Ordinary"), {})
        swings = attacks(t)
        self.assertEqual(len(swings), len(pit.a.f.bab_iteratives(t.c[RIL]["bab"])) + 1)

    def test_rejected(self):
        self.refuse(turn(gap=30), "main", "Ordinary", "profile range")


@case("Single", "measured", "main", "none; one standard attack", "profile range")
class Single(Case):
    def test_legal(self):
        t = turn()
        self.assertEqual(self.fire(t, "main", "Single"), {})
        self.assertEqual(len(attacks(t)), 1)

    def test_rejected(self):
        self.refuse(turn(gap=30), "main", "Single", "profile range")


@case("Reserve", "measured", "main", "none; iterative attacks with the reserve sword (manual)",
      "profile range")
class Reserve(Case):
    def test_legal(self):
        t = turn()
        self.assertEqual(self.fire(t, "main", "Reserve"), {})
        self.assertGreater(len(attacks(t)), 1)
        top = t.rules[RIL]["Reserve"]["effects"][0]["accuracy"] + t.mod(RIL, "accuracy")
        self.assertEqual(max(e["to_hit_mod"] for e in attacks(t)), top)

    def test_rejected(self):
        self.refuse(turn(gap=30), "main", "Reserve", "profile range")


@case("Combat Familiarity", "measured", "main",
      "none; the observed opening replaces the first iterative slot", "opening unavailable")
class CombatFamiliarity(Case):
    def test_legal(self):
        t = turn(round_=2)
        self.assertEqual(self.fire(t, "main", "Combat Familiarity"), {})
        opening = [e for e in t.events if e.get("opening") == "disarmed"]
        self.assertEqual(len(opening), 1)
        self.assertIn("Combat Familiarity", t.u[RIL]["observed"])
        # Observed once per encounter.
        t.rejection = None
        self.assertFalse(t.eligible(RIL, "Combat Familiarity"))
        self.assertEqual(t.rejection, "opening unavailable")

    def test_rejected(self):
        # Not before a complete round.
        self.refuse(turn(round_=1), "main", "Combat Familiarity", "opening unavailable")


@case("Speed", "measured", "initial",
      "none; haste +1 attack, AC and Reflex and one extra attack for 10 turns", "haste active")
class Speed(Case):
    def test_legal(self):
        t = turn()
        for stat in ("accuracy", "ac", "ref", "extra"):
            self.assertEqual(t.mod(RIL, stat) >= 1, True, stat)
        self.assertEqual(
            len(t.profile_offsets(RIL, dict(offsets="iterative"))),
            len(pit.a.f.bab_iteratives(t.c[RIL]["bab"])) + 1,
        )

    def test_rejected(self):
        self.refuse(turn(), "initial", "Speed", "haste active")


@case("Enter Punishing", "measured", "swift", "none; leaves Pearl, enters Punishing (-2 AC)",
      "effect already active")
class EnterPunishing(Case):
    def test_legal(self):
        t = turn()
        ac = t.mod(RIL, "ac")
        self.fire(t, "swift", "Enter Punishing")
        self.assertEqual(t.mod(RIL, "ac"), ac - 2)
        self.assertIn("punishing", [m["group"] for m in t.u[RIL]["mods"]])

    def test_rejected(self):
        self.refuse(turn(school="D-WFGI"), "swift", "Enter Punishing", "effect already active")


@case("Enter Pearl", "measured", "swift", "none; leaves Punishing", "required effect absent")
class EnterPearl(Case):
    def test_legal(self):
        t = turn(school="D-WFGI")
        self.assertIn("punishing", [m["group"] for m in t.u[RIL]["mods"]])
        self.fire(t, "swift", "Enter Pearl")
        self.assertNotIn("punishing", [m["group"] for m in t.u[RIL]["mods"]])

    def test_rejected(self):
        self.refuse(turn(), "swift", "Enter Pearl", "required effect absent")


@case("Recover", "measured", "swift", "none; recovers spent maneuvers and locks the prepared ones",
      "nothing spent")
class Recover(Case):
    def test_legal(self):
        t = turn()
        t.u[RIL]["spent"].append("Wall of Blades")
        self.assertFalse(t.pending_recovery)
        self.fire(t, "swift", "Recover")
        # The spent maneuvers return when the turn ends.
        self.assertTrue(t.pending_recovery)

    def test_rejected(self):
        self.refuse(turn(), "swift", "Recover", "nothing spent")


@case("Escape", "measured", "main", "none; an escape check against the hold", "not held")
class Escape(Case):
    def test_legal(self):
        t = turn()
        t.u[ARIK]["holding"] = dict(target=RIL, escape=18)
        t.u[RIL]["held_by"] = ARIK
        with patch.object(pit.a.f, "roll_d20", return_value=20):
            self.assertTrue(t.fire(RIL, "main", "Escape"))
        self.assertNotIn("held_by", t.u[RIL])
        self.assertNotIn("holding", t.u[ARIK])

    def test_rejected(self):
        self.refuse(turn(), "main", "Escape", "not held")


def spell_like(name):
    class SpellLike(Case):
        def test_legal(self):
            # Out of Arik's threat, so the provoked opportunity stays out of this case.
            t = turn(gap=30)
            self.assertEqual(self.fire(t, "main", name), {name: 1})

        def test_rejected(self):
            t = turn(gap=30)
            t.u[RIL]["left"][name] = 0
            self.refuse(t, "main", name, "insufficient resources")

    SpellLike.__name__ = SpellLike.__qualname__ = re.sub(r"\W+", "", name.title())
    return SpellLike


for _name in ("Dancing Lights", "Drow darkness", "Faerie Fire"):
    _cls = case(_name, "measured", "main", f"{_name} 1 (once per day); provokes",
                "insufficient resources")(spell_like(_name))
    globals()[_cls.__name__] = _cls


@case("Reserve single", "disarm", "main", "none; one attack with the reserve sword", "wrong form")
class ReserveSingle(Case):
    def test_legal(self):
        t = turn("disarm")
        t.u[RIL]["form"] = "reserve_sword"
        self.fire(t, "main", "Reserve single")
        self.assertEqual(len(attacks(t)), 1)

    def test_rejected(self):
        self.refuse(turn("disarm"), "main", "Reserve single", "wrong form")


def unarmed(name):
    class Unarmed(Case):
        def test_legal(self):
            t = turn("disarm")
            t.u[RIL]["form"] = "empty"
            self.fire(t, "main", name)
            (swing,) = attacks(t)
            self.assertEqual(swing["to_hit_mod"], 25 + t.mod(RIL, "accuracy"))

        def test_rejected(self):
            self.refuse(turn("disarm"), "main", name, "wrong form")

    Unarmed.__name__ = Unarmed.__qualname__ = (
        "UnarmedLethal" if "lethal" in name else "UnarmedRestrained"
    )
    return Unarmed


for _name in ("Unarmed strike (lethal)", "Unarmed strike (restrained)"):
    _cls = case(_name, "disarm", "main", "none; one unarmed attack in the empty form",
                "wrong form")(unarmed(_name))
    globals()[_cls.__name__] = _cls


@case("Weapon Disarm", "disarm", "main",
      "none; Improved Disarm contest against a held weapon (manual)",
      "disarm requires two equipped melee weapons in reach")
class WeaponDisarm(Case):
    def test_legal(self):
        t = turn("disarm")
        self.fire(t, "main", "Weapon Disarm")
        (attempt,) = [e for e in t.events if e.get("disarm") == "attempt"]
        self.assertEqual(attempt["target"], ARIK)
        # Improved Disarm's +4 is applied and its source is pinned.
        self.assertIn("improved_disarm", attempt)
        self.assertEqual(len(attempt["faces"]), 2)

    def test_rejected(self):
        t = turn("disarm")
        t.u[RIL]["form"] = "empty"
        self.refuse(t, "main", "Weapon Disarm", "disarm requires two equipped melee weapons in reach")


def compiled_rules():
    """Every rule pit.prepare compiles for Rilvyr, with its window."""
    names = {}
    for mode in MODES:
        for stance in ("P", "D"):
            for keys in itertools.combinations(pit.MANEUVERS, 4):
                for name, rule in cards(mode, stance + "-" + "".join(keys))[RIL]["rules"].items():
                    names.setdefault(name, set()).add(rule["time"])
    for name, rule in cards("disarm")[RIL]["rules"].items():
        names.setdefault(name, set()).add(rule["time"])
    return names


class Completeness(unittest.TestCase):
    def test_every_compiled_rule_has_a_legal_and_a_rejected_case(self):
        names = compiled_rules()
        self.assertEqual(sorted(set(names) - set(REGISTRY)), [])
        self.assertEqual(sorted(set(REGISTRY) - set(names)), [])
        for name, entry in REGISTRY.items():
            self.assertEqual(names[name], {entry["window"]}, name)
            for key in ("legal", "rejected"):
                module, cls, method = entry[key].rsplit(".", 2)
                self.assertTrue(
                    hasattr(getattr(importlib.import_module(module), cls), method), entry[key]
                )

    def test_generated_table_is_current(self):
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from scripts.fixtures import rilvyr_rule_table

        path = ROOT / "migration" / "RILVYR_RULES.md"
        self.assertEqual(path.read_text(encoding="utf8"), rilvyr_rule_table.render())


if __name__ == "__main__":
    unittest.main()
