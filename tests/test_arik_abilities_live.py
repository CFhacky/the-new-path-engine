"""Per-ability live coverage for Arik's compiled sheet.

Every rule ``pit.prepare`` compiles for Arik, in measured and bound modes, maps
to one legal live case and one rejected live case in ``REGISTRY``. A legal case
fires the rule in the live resolver and asserts its effect, window and pool
expenditure. A rejected case asserts the resolver's reason and that Arik's unit
state, Rilvyr's modifiers, the open window and both hit-point totals are left
unchanged. ``scripts/arik_ability_table.py`` renders the registry as
``migration/ARIK_ABILITIES.md``.
"""

import copy
import re
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples/characters")]
import pit, roster as r  # noqa: E402

ARIK, RIL = 0, 1
MODES = ("measured", "bound")
CARDS = {}
CONDUCTIVE = [dict(min=[-10, -10, -1], max=[10, 10, 1], tags=["conductive"])]
SILENT = [dict(min=[-100, -100, -1], max=[100, 100, 1], tags=["silent"])]


def cards(mode):
    if mode not in CARDS:
        CARDS[mode] = pit.prepare(mode, "default")
    return copy.deepcopy(CARDS[mode])


def compiled(mode):
    return cards(mode)[ARIK]["rules"]


def turn(mode, actor, form=None, gap=5, seed=3):
    c = cards(mode)
    s = r.start(c, pit.actors(c, gap), seed, True)
    s.update(order=[actor, 1 - actor], adaptive=True, trace_choices=True)
    t = r.Turn(s)
    t.bind(actor, 1 - actor)
    t.swift = True
    t.moved = False
    if form:
        t.u[ARIK]["form"] = form
    return t


@contextmanager
def dice(t):
    with pit.a.f.using_dice(t.die), pit.a.skill_check.using_dice(t.die):
        yield


def snapshot(t):
    return copy.deepcopy(
        dict(
            arik=t.u[ARIK],
            rilvyr_mods=t.u[RIL]["mods"],
            window=t.window,
            hp=(t.d[ARIK].hp, t.d[RIL].hp),
        )
    )


def debits(before, t):
    return {k: before[k] - v for k, v in t.u[ARIK]["left"].items() if before[k] != v}


def attacks(t):
    return sum(e.get("attacker") == "Arik" for e in t.events)


def groups(t, who):
    return [m.get("group", m["stat"]) for m in t.u[who]["mods"]]


# name -> {legal, rejected, reason, window, expenditure}
REGISTRY = {}
FORMS = {}


def register(name, mode, window, expenditure, reason, legal, rejected):
    REGISTRY[name] = dict(
        mode=mode,
        window=window,
        expenditure=expenditure,
        reason=reason,
        legal=legal,
        rejected=rejected,
    )


class Case(unittest.TestCase):
    def fire(self, t, window, name):
        before = dict(t.u[ARIK]["left"])
        with dice(t):
            self.assertTrue(t.fire(ARIK, window, name))
        return debits(before, t)

    def refuse(self, t, window, name, reason):
        state = snapshot(t)
        with dice(t):
            with self.assertRaisesRegex(
                ValueError, re.escape(f"illegal {window} action {name} ({reason})")
            ):
                t.fire(ARIK, window, name)
        self.assertEqual(snapshot(t), state)


def drain(t, *pools):
    for pool in pools:
        t.u[ARIK]["left"][pool] = 0


# Form families: routine, single, response, Sovereign and Perfect Parry
# compile once per Arik form. Each is legal in its own form; rejection is a
# wrong form or, where the rule spends a pool, the same pool empty.
def other_form(forms):
    return next(f for f in ("narrow", "talons", "storm", "monk") if f not in forms)


def family(name, rule):
    forms = rule.get("forms")
    w = rule["time"]
    if not forms or w not in ("main", "hurt", "opponent_end", "before"):
        return None
    suffix = name[len(forms[0]) + 1 :] if name.startswith(forms[0] + " ") else None
    if suffix not in ("routine", "single", "response", "Sovereign", "Perfect Parry"):
        return None
    return suffix


def family_cases():
    for mode in MODES:
        for name, rule in compiled(mode).items():
            kind = family(name, rule)
            if kind and name not in FORMS:
                FORMS[name] = (mode, kind, rule)
    for name, (mode, kind, rule) in sorted(FORMS.items()):
        form = rule["forms"][0]
        cost = rule.get("cost") or {}
        pool = next(iter(cost), None)
        actor = ARIK if rule["time"] == "main" else RIL

        def setup(t, kind=kind):
            if kind == "response":
                t.window.update(melee_contact=True)
            if kind == "Perfect Parry":
                t.window.update(would_hit=True, ac=20, melee_contact=True)

        def legal(self, name=name, mode=mode, kind=kind, rule=rule, form=form, actor=actor,
                  setup=setup, cost=cost):
            t = turn(mode, actor, form)
            setup(t)
            spent = self.fire(t, rule["time"], name)
            for key, value in cost.items():
                self.assertEqual(spent.get(key), value, key)
            if kind == "Perfect Parry":
                self.assertEqual(t.window["ac"], 24)
            else:
                self.assertGreaterEqual(attacks(t), 1)

        def rejected(self, name=name, mode=mode, rule=rule, form=form, actor=actor,
                     setup=setup, pool=pool):
            if pool:
                t = turn(mode, actor, form)
                setup(t)
                drain(t, pool)
                self.refuse(t, rule["time"], name, "insufficient resources")
            else:
                t = turn(mode, actor, other_form(rule["forms"]))
                setup(t)
                self.refuse(t, rule["time"], name, "wrong form")

        slug = re.sub(r"\W+", "_", name).strip("_").lower()
        setattr(FormFamilies, f"test_{slug}_legal", legal)
        setattr(FormFamilies, f"test_{slug}_rejected", rejected)
        expenditure = ", ".join(f"{k} {v}" for k, v in cost.items()) or "none"
        effect = "+4 AC against the incoming hit" if kind == "Perfect Parry" else "live attacks"
        register(
            name,
            mode,
            rule["time"],
            f"{expenditure}; {effect} in {form} form",
            "insufficient resources" if pool else "wrong form",
            f"FormFamilies.test_{slug}_legal",
            f"FormFamilies.test_{slug}_rejected",
        )


class FormFamilies(Case):
    pass


INDIVIDUAL = []


def individual(name, mode, window, expenditure, reason):
    def wrap(cls):
        slug = re.sub(r"\W+", "_", name).strip("_").lower()
        INDIVIDUAL.append(cls)
        register(
            name, mode, window, expenditure, reason, f"{cls.__name__}.test_legal",
            f"{cls.__name__}.test_rejected",
        )
        cls.slug = slug
        return cls

    return wrap


@individual("Stormheart", "measured", "initial", "none; haste extra attack for the encounter",
            "unavailable")
class Stormheart(Case):
    def test_legal(self):
        t = turn("measured", ARIK, "narrow")
        self.assertEqual(t.mod(ARIK, "extra"), 1)
        offsets = t.profile_offsets(ARIK, dict(offsets="iterative"))
        self.assertEqual(len(offsets), len(pit.a.f.bab_iteratives(t.c[ARIK]["bab"])) + 1)

    def test_rejected(self):
        self.refuse(turn("measured", ARIK), "main", "Stormheart", "unavailable")


@individual("Improved Evasion", "measured", "initial",
            "none; a made Reflex save against a half effect takes nothing", "unavailable")
class ImprovedEvasion(Case):
    def test_legal(self):
        t = turn("measured", RIL)
        self.assertEqual(t.mod(ARIK, "improved_evasion"), 1)
        hp = t.d[ARIK].hp
        with dice(t):
            t.effect(RIL, dict(op="energy", kind="fire", value="10d6", target="other",
                               save="ref", dc=-100, half=True))
        self.assertEqual(t.d[ARIK].hp, hp)
        self.assertIn(dict(actor=ARIK, effect="evasion", value=0), t.events)

    def test_rejected(self):
        self.refuse(turn("measured", ARIK), "main", "Improved Evasion", "unavailable")


@individual("Wholeness", "measured", "main", "healing 22; restores 22 hit points",
            "health threshold")
class Wholeness(Case):
    def test_legal(self):
        t = turn("measured", ARIK)
        t.d[ARIK].hp = 20
        self.assertEqual(self.fire(t, "main", "Wholeness"), {"healing": 22})
        self.assertEqual(t.d[ARIK].hp, 42)

    def test_rejected(self):
        self.refuse(turn("measured", ARIK), "main", "Wholeness", "health threshold")


@individual("Patient Defense", "measured", "swift", "none (the Node pays the ki); +4 AC",
            "swift unavailable")
class PatientDefense(Case):
    def test_legal(self):
        t = turn("measured", ARIK)
        ac = t.mod(ARIK, "ac")
        self.assertEqual(self.fire(t, "swift", "Patient Defense"), {})
        self.assertEqual(t.mod(ARIK, "ac"), ac + 4)

    def test_rejected(self):
        t = turn("measured", ARIK)
        t.swift = False
        self.refuse(t, "swift", "Patient Defense", "swift unavailable")


@individual("Afterimage", "measured", "hurt", "image 1; 50% miss chance until his next turn",
            "insufficient resources")
class Afterimage(Case):
    def test_legal(self):
        t = turn("measured", RIL)
        self.assertEqual(self.fire(t, "hurt", "Afterimage"), {"image": 1})
        self.assertEqual(t.mod(ARIK, "phase"), 50)

    def test_rejected(self):
        t = turn("measured", RIL)
        drain(t, "image")
        self.refuse(t, "hurt", "Afterimage", "insufficient resources")


@individual("Legendary Resistance", "measured", "save", "resistance 1; the save passes",
            "insufficient resources")
class LegendaryResistance(Case):
    def test_legal(self):
        t = turn("measured", RIL)
        self.assertEqual(self.fire(t, "save", "Legendary Resistance"), {"resistance": 1})
        self.assertTrue(t.window["pass"])

    def test_rejected(self):
        t = turn("measured", RIL)
        drain(t, "resistance")
        self.refuse(t, "save", "Legendary Resistance", "insufficient resources")


@individual("Good Fortune", "measured", "save", "luck 1; the save is rerolled",
            "insufficient resources")
class GoodFortune(Case):
    def test_legal(self):
        t = turn("measured", RIL)
        self.assertEqual(self.fire(t, "save", "Good Fortune"), {"luck": 1})
        self.assertTrue(t.window["reroll"])

    def test_rejected(self):
        t = turn("measured", RIL)
        drain(t, "luck")
        self.refuse(t, "save", "Good Fortune", "insufficient resources")


@individual("Dream Knowledge", "measured", "swift",
            "souls 1, calls 1; opens a dream call", "insufficient resources")
class DreamKnowledge(Case):
    def test_legal(self):
        t = turn("measured", ARIK, "storm")
        self.assertEqual(self.fire(t, "swift", "Dream Knowledge"), {"souls": 1, "calls": 1})
        self.assertTrue(t.u[ARIK]["dream"]["active"])

    def test_rejected(self):
        t = turn("measured", ARIK, "tempest")
        drain(t, "souls")
        self.refuse(t, "swift", "Dream Knowledge", "insufficient resources")


def dreaming(form):
    t = turn("measured", ARIK, form)
    with dice(t):
        t.fire(ARIK, "swift", "Dream Knowledge")
    return t


@individual("tempest Balor", "measured", "main",
            "balor 1, sovereign 1 and a Stunning Fist; 15 attacks after Dream Knowledge",
            "required effect absent")
class TempestBalor(Case):
    def test_legal(self):
        t = dreaming("tempest")
        spent = self.fire(t, "main", "tempest Balor")
        self.assertEqual((spent["balor"], spent["sovereign"]), (1, 1))
        self.assertEqual(attacks(t), 15)

    def test_rejected(self):
        self.refuse(turn("measured", ARIK, "tempest"), "main", "tempest Balor",
                    "required effect absent")


@individual("storm Balor", "measured", "main",
            "balor 1, sovereign 1; 5 attacks after Dream Knowledge", "required effect absent")
class StormBalor(Case):
    def test_legal(self):
        t = dreaming("storm")
        self.assertEqual(self.fire(t, "main", "storm Balor"), {"balor": 1, "sovereign": 1})
        self.assertEqual(attacks(t), 5)

    def test_rejected(self):
        self.refuse(turn("measured", ARIK, "storm"), "main", "storm Balor",
                    "required effect absent")


@individual("storm talons Balor", "measured", "main",
            "balor 1, sovereign 1 and a Stunning Fist; 8 Talon touch attacks after Dream Knowledge",
            "required effect absent")
class StormTalonsBalor(Case):
    """Owner ruling 8 December 2026: storm Balor comes from the body, not the blade."""

    def test_legal(self):
        t = dreaming("storm")
        t.u[ARIK]["form"] = "storm talons"
        # The Talon profile carries the Stunning Fist declaration.
        self.assertEqual(self.fire(t, "main", "storm talons Balor"),
                         {"balor": 1, "sovereign": 1, "stun_daily": 1, "stun_round": 1})
        self.assertEqual(attacks(t), 8)

    def test_rejected(self):
        self.refuse(turn("measured", ARIK, "storm talons"), "main", "storm talons Balor",
                    "required effect absent")


@individual("Lightning Arsenal at 30 ft", "measured", "main",
            "none; three ranged touch attacks within 160 ft", "profile range")
class LightningArsenal(Case):
    def test_legal(self):
        t = turn("measured", ARIK, gap=30)
        self.assertEqual(self.fire(t, "main", "Lightning Arsenal at 30 ft"), {})
        self.assertEqual(attacks(t), 3)

    def test_rejected(self):
        self.refuse(turn("measured", ARIK, gap=165), "main", "Lightning Arsenal at 30 ft",
                    "profile range")


@individual("Detonation on conductive ground", "measured", "main",
            "burst 1; 12d6 electricity on conductive ground", "terrain")
class Detonation(Case):
    name = "Detonation on conductive ground"

    def test_legal(self):
        t = turn("measured", ARIK)
        t.s["zones"] = CONDUCTIVE
        hp = t.d[RIL].hp
        self.assertEqual(self.fire(t, "main", self.name), {"burst": 1})
        self.assertLess(t.d[RIL].hp, hp)

    def test_rejected(self):
        self.refuse(turn("measured", ARIK), "main", self.name, "terrain")


@individual("Deflect", "measured", "before", "deflect 1; cancels an ordinary projectile",
            "requires ordinary projectile, awareness and free hand")
class Deflect(Case):
    def test_legal(self):
        t = turn("measured", RIL, "monk")
        t.window.update(ranged=True, deflectable=True, would_hit=True, ac=20)
        self.assertEqual(self.fire(t, "before", "Deflect"), {"deflect": 1})
        self.assertTrue(t.window["cancel"])

    def test_rejected(self):
        t = turn("measured", RIL, "monk")
        t.window.update(would_hit=True, ac=20, melee_contact=True)
        self.refuse(t, "before", "Deflect",
                    "requires ordinary projectile, awareness and free hand")


@individual("Assertion", "measured", "opponent_end",
            "command 1, sovereign 2; cosmic halt on a failed Will save", "insufficient resources")
class Assertion(Case):
    def test_legal(self):
        t = turn("measured", RIL)
        self.assertEqual(self.fire(t, "opponent_end", "Assertion"),
                         {"command": 1, "sovereign": 2})
        self.assertIn("cosmic-halt", groups(t, RIL))

    def test_rejected(self):
        t = turn("measured", RIL)
        drain(t, "command")
        self.refuse(t, "opponent_end", "Assertion", "insufficient resources")


@individual("Halt", "measured", "main", "command 1; cosmic halt on a failed Will save",
            "insufficient resources")
class Halt(Case):
    def test_legal(self):
        t = turn("measured", ARIK)
        self.assertEqual(self.fire(t, "main", "Halt"), {"command": 1})
        self.assertIn("cosmic-halt", groups(t, RIL))

    def test_rejected(self):
        t = turn("measured", ARIK)
        drain(t, "command")
        self.refuse(t, "main", "Halt", "insufficient resources")


@individual("Rebuke", "measured", "hurt", "pact 1; 2d10 fire, spell resistance checked",
            "verbal component suppressed")
class Rebuke(Case):
    def test_legal(self):
        t = turn("measured", RIL)
        t.window.update(melee_contact=True)
        self.assertEqual(self.fire(t, "hurt", "Rebuke"), {"pact": 1})
        self.assertTrue(any("sr" in e for e in t.events))

    def test_rejected(self):
        t = turn("measured", RIL)
        t.s["zones"] = SILENT
        self.refuse(t, "hurt", "Rebuke", "verbal component suppressed")


@individual("Pale Rebuke", "measured", "targeted", "none; reflects a tagged command",
            "no qualifying targeted effect")
class PaleRebuke(Case):
    def test_legal(self):
        t = turn("measured", RIL)
        t.window.update(reflect_tag="command")
        self.assertEqual(self.fire(t, "targeted", "Pale Rebuke"), {})
        self.assertTrue(t.window["reflected"])

    def test_rejected(self):
        self.refuse(turn("measured", RIL), "targeted", "Pale Rebuke",
                    "no qualifying targeted effect")


@individual("Insightful Manipulator", "measured", "swift",
            "none; inspects the target's resistances", "swift unavailable")
class InsightfulManipulator(Case):
    def test_legal(self):
        t = turn("measured", ARIK)
        self.assertEqual(self.fire(t, "swift", "Insightful Manipulator"), {})
        self.assertFalse(t.swift)

    def test_rejected(self):
        t = turn("measured", ARIK)
        t.swift = False
        self.refuse(t, "swift", "Insightful Manipulator", "swift unavailable")


@individual("Pact Command halt", "measured", "main",
            "pact 1; spoken command, Will save and spell resistance",
            "requires living listener and shared audible language")
class PactCommand(Case):
    def test_legal(self):
        t = turn("measured", ARIK)
        self.assertEqual(self.fire(t, "main", "Pact Command halt"), {"pact": 1})
        self.assertTrue(any("sr" in e for e in t.events))

    def test_rejected(self):
        t = turn("measured", ARIK)
        t.s["zones"] = SILENT
        self.refuse(t, "main", "Pact Command halt",
                    "requires living listener and shared audible language")


class Wings:
    pool = None

    def test_legal(self):
        t = turn("measured", ARIK)
        self.assertEqual(self.fire(t, "main", self.pool), {self.pool: 1})
        self.assertIn("wings", groups(t, ARIK))

    def test_rejected(self):
        t = turn("measured", ARIK)
        with dice(t):
            t.fire(ARIK, "main", self.pool)
        self.refuse(t, "main", self.pool, "effect already active")


@individual("Balor wings", "measured", "main", "Balor wings 1; 60 ft flight",
            "effect already active")
class BalorWings(Wings, Case):
    pool = "Balor wings"


@individual("Pauldron wings", "measured", "main", "Pauldron wings 1; flight",
            "effect already active")
class PauldronWings(Wings, Case):
    pool = "Pauldron wings"


@individual("Eldritch Blast", "measured", "main", "none; one ranged touch ray within 60 ft",
            "profile range")
class EldritchBlast(Case):
    def test_legal(self):
        t = turn("measured", ARIK, gap=30)
        self.assertEqual(self.fire(t, "main", "Eldritch Blast"), {})
        self.assertEqual(attacks(t), 1)

    def test_rejected(self):
        self.refuse(turn("measured", ARIK, gap=65), "main", "Eldritch Blast", "profile range")


@individual("Rend", "measured", "main", "rend 1; 4d8 physical and 4d8 electricity on a held target",
            "holding target")
class Rend(Case):
    def test_legal(self):
        t = turn("measured", ARIK, "talons")
        t.u[ARIK]["holding"] = dict(target=RIL, escape=18)
        t.u[RIL]["held_by"] = ARIK
        hp = t.d[RIL].hp
        self.assertEqual(self.fire(t, "main", "Rend"), {"rend": 1})
        self.assertLess(t.d[RIL].hp, hp)

    def test_rejected(self):
        self.refuse(turn("measured", ARIK, "talons"), "main", "Rend", "holding target")


class Attack:
    name = None
    form = None
    count = None
    spent = {}
    wrong = "narrow"

    def test_legal(self):
        t = turn("measured", ARIK, self.form)
        spent = self.fire(t, "main", self.name)
        for key, value in self.spent.items():
            self.assertEqual(spent.get(key), value, key)
        self.assertEqual(attacks(t), self.count)

    def test_rejected(self):
        self.refuse(turn("measured", ARIK, self.wrong), "main", self.name, "wrong form")


@individual("Grasp", "measured", "main", "Stunning Fist declaration; one Talon grasp",
            "wrong form")
class Grasp(Attack, Case):
    name, form, count = "Grasp", "talons", 1


@individual("Trip", "measured", "main", "none; touch attack, trip and follow-up", "wrong form")
class Trip(Attack, Case):
    name, form, count = "Trip", "talons", 1


@individual("Paired Narrow", "measured", "main", "Stunning Fist declaration; eight attacks",
            "wrong form")
class PairedNarrow(Attack, Case):
    name, form, count, wrong = "Paired Narrow", "narrow", 8, "talons"


@individual("Kicks and Talons", "measured", "main",
            "sovereign 1 and a Stunning Fist; eleven attacks", "wrong form")
class KicksAndTalons(Attack, Case):
    name, form, count, spent = "Kicks and Talons", "talons", 11, {"sovereign": 1}


class Concealment:
    name = None
    group = None

    def test_legal(self):
        t = turn("measured", ARIK)
        self.assertEqual(self.fire(t, "main", self.name), {})
        self.assertIn(self.group, groups(t, ARIK))

    def test_rejected(self):
        t = turn("measured", ARIK)
        t.u[ARIK]["mods"].append(dict(stat="skip", value=1, group="test.halt", until="end",
                                      expiry=99))
        self.refuse(t, "main", self.name, "turn suppressed by active effect")


for _name, _group, _cls in (
    ("Shadow Arts darkness", "darkness", "ShadowArtsDarkness"),
    ("Shadow Arts silence", "silence", "ShadowArtsSilence"),
    ("Shadow Arts passage", "pass without trace", "ShadowArtsPassage"),
    ("Darkness invocation", "darkness", "DarknessInvocation"),
):
    globals()[_cls] = individual(
        _name, "measured", "main", f"none (no use limit compiled); {_group}",
        "turn suppressed by active effect",
    )(type(_cls, (Concealment, Case), dict(name=_name, group=_group)))


@individual("Abyssal Sovereignty", "bound", "main", "authority 1; sovereignty",
            "insufficient resources")
class AbyssalSovereignty(Case):
    def test_legal(self):
        t = turn("bound", ARIK, "tempest")
        self.assertEqual(self.fire(t, "main", "Abyssal Sovereignty"), {"authority": 1})
        self.assertIn("sovereignty", groups(t, ARIK))

    def test_rejected(self):
        t = turn("bound", ARIK, "tempest")
        drain(t, "authority")
        self.refuse(t, "main", "Abyssal Sovereignty", "insufficient resources")


@individual("Command (halt)", "bound", "main", "pact 1; Will save and spell resistance",
            "insufficient resources")
class CommandHalt(Case):
    def test_legal(self):
        t = turn("bound", ARIK)
        self.assertEqual(self.fire(t, "main", "Command (halt)"), {"pact": 1})
        self.assertTrue(any("sr" in e for e in t.events))

    def test_rejected(self):
        t = turn("bound", ARIK)
        drain(t, "pact")
        self.refuse(t, "main", "Command (halt)", "insufficient resources")


class Wave:
    form = None
    spent = {}

    def test_legal(self):
        t = turn("bound", ARIK, self.form)
        self.assertEqual(self.fire(t, "main", f"{self.form} Wave (one action)"), self.spent)
        self.assertEqual(attacks(t), 6)

    def test_rejected(self):
        self.refuse(turn("bound", ARIK, "narrow"), "main", f"{self.form} Wave (one action)",
                    "wrong form")


@individual("tempest Wave (one action)", "bound", "main", "none; six attacks", "wrong form")
class TempestWave(Wave, Case):
    form = "tempest"


@individual("storm Wave (one action)", "bound", "main", "none; six attacks", "wrong form")
class StormWave(Wave, Case):
    form = "storm"


@individual("storm talons Wave (one action)", "bound", "main",
            "a Stunning Fist; six Talon touch attacks", "wrong form")
class StormTalonsWave(Wave, Case):
    """Owner ruling 8 December 2026: storm Wave comes from the body, not the blade.

    The Talon profile carries the Stunning Fist declaration."""

    form = "storm talons"
    spent = {"stun_daily": 1, "stun_round": 1}


family_cases()


class Completeness(unittest.TestCase):
    def test_every_compiled_rule_has_a_legal_and_a_rejected_case(self):
        names = set()
        for mode in MODES:
            names |= set(compiled(mode))
        self.assertEqual(sorted(names - set(REGISTRY)), [])
        self.assertEqual(sorted(set(REGISTRY) - names), [])
        module = sys.modules[__name__]
        for name, entry in REGISTRY.items():
            self.assertIn(name, compiled(entry["mode"]), name)
            self.assertEqual(compiled(entry["mode"])[name]["time"], entry["window"], name)
            for key in ("legal", "rejected"):
                cls, method = entry[key].split(".")
                self.assertTrue(hasattr(getattr(module, cls), method), entry[key])

    def test_generated_table_is_current(self):
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from scripts.fixtures import arik_ability_table

        path = ROOT / "migration" / "ARIK_ABILITIES.md"
        self.assertEqual(path.read_text(encoding="utf8"), arik_ability_table.render())


if __name__ == "__main__":
    unittest.main()
