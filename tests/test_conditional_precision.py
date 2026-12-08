"""Conditional precision damage: the profile key ``precision_when``.

SRD 3.5 sneak attack deals its extra precision dice only when the target is
denied its Dexterity bonus to AC against the attacker, or is flanked by the
attacker; Uncanny Dodge keeps the Dexterity bonus while flat-footed (the
compiled ``dex_denial_loss: 0`` binding). ``precision_when:
"denied_or_flanked"`` is the only legal value. Denial is the strike's own AC
determination (``abilities.Turn.dex_denied``, the window's ``loses_dodge``);
the flank is ``roster.Turn.flanking_pair`` as Battle Cunning reads it.
Critical-immune targets take no precision. A withheld gate draws no dice, so
the reference and the kernel consume the same tape.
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

GATE = "denied_or_flanked"


def strike(**extra):
    return {"Strike": dict(time="main", effects=[dict(op="profile", accuracy=30, dice="1d6", **extra)])}


def rogue(**extra):
    return card("Rogue", abilities=strike(**extra))


def mark(**changes):
    return card("Mark", hp=400, **changes)


def scene(attacker, defender, seed, flat_footed=False, stunned=False):
    target = dict(id="Mark", team="b", position=[5, 0, 0])
    if flat_footed:
        target["flat_footed"] = True
    state = r.start([attacker, defender], [dict(id="Rogue", team="a", position=[0, 0, 0]), target],
                    seed, scoped=True)
    state["order"] = [0, 1]
    if stunned:
        state["units"][1]["mods"].append(
            dict(stat="skip", value=1, group="stun.skip", until="end", expiry=5))
    return state


def strike_event(log):
    return next(e for e in log["events"] if e.get("attacker") == "Rogue")


def precision_riders(log):
    return [x for x in strike_event(log)["riders"] if x["kind"] == "precision"]


# Each case: (defender changes, scene flags, plan extras, precision expected
# [, extra profile keys]).
RANGED = dict(ranged=True, max_range=60)
CASES = {
    "flat-footed": (dict(), dict(flat_footed=True), {}, True),
    "uncanny dodge flat-footed": (dict(dex_denial_loss=0), dict(flat_footed=True), {}, False),
    "uncanny dodge flanked": (dict(dex_denial_loss=0), dict(flat_footed=True), dict(flanking="Mark"), True),
    "flanked": (dict(), {}, dict(flanking="Mark"), True),
    "stunned": (dict(dex_denial_loss=2), dict(stunned=True), {}, True),
    "plain": (dict(), {}, {}, False),
    "critical immune flat-footed": (dict(traits={"critical_immune": True}), dict(flat_footed=True),
                                    dict(flanking="Mark"), False),
    # Flanking is melee only (SRD Combat); a ranged strike counts only denial.
    "ranged flanked": (dict(dodge=8), {}, dict(flanking="Mark"), False, RANGED),
    "ranged flat-footed": (dict(dodge=8), dict(flat_footed=True), {}, True, RANGED),
    "ranged uncanny dodge flanked": (dict(dodge=8, dex_denial_loss=0), dict(flat_footed=True),
                                     dict(flanking="Mark"), False, RANGED),
    "touch flanked": (dict(touch=10), {}, dict(flanking="Mark"), True, dict(touch=True)),
    "touch plain": (dict(touch=10), {}, {}, False, dict(touch=True)),
    # The best-pair alternate roll is gated the same way.
    "best pair plain": (dict(), {}, {}, False, dict(best_pair=True)),
    "best pair flanked": (dict(), {}, dict(flanking="Mark"), True, dict(best_pair=True)),
}


def gated(name):
    profile = dict(CASES[name][4]) if len(CASES[name]) > 4 else {}
    return rogue(precision="4d6", precision_when=GATE, **profile)


class Validation(unittest.TestCase):
    def test_accepts_the_gate(self):
        report = rogue(precision="4d6", precision_when=GATE)
        self.assertEqual(report["rules"]["Strike"]["effects"][0]["precision_when"], GATE)

    def test_rejects_any_other_value(self):
        for value in ("denied", "flanked", "", None, True, 1):
            effect = dict(op="profile", accuracy=30, dice="1d6", precision="4d6", precision_when=value)
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "precision_when must be denied_or_flanked"):
                    abilities.validate_effect(effect, {})
                report = rogue(precision="4d6", precision_when=value)
                self.assertFalse(report["ready"])
                self.assertIn("Strike: precision_when must be denied_or_flanked", report["errors"])


class Reference(unittest.TestCase):
    def run_case(self, name, seed):
        changes, flags, extras = CASES[name][:3]
        state = scene(gated(name), mark(**changes), seed, **flags)
        _, log = r.step(state, dict(main="Strike", **extras))
        return log

    def hits(self, name):
        """Logs of seeds whose opening Strike lands."""
        out = []
        for seed in range(12):
            log = self.run_case(name, seed)
            if strike_event(log)["hit_chassis"] and not strike_event(log).get("defended"):
                out.append((seed, log))
        self.assertTrue(out, name)
        return out

    def test_each_case(self):
        for name, case in CASES.items():
            expected = case[3]
            for seed, log in self.hits(name):
                with self.subTest(name, seed=seed):
                    self.assertEqual(bool(precision_riders(log)), expected)

    def test_withheld_precision_draws_no_dice(self):
        """A plain target: the same tape as the profile without precision."""
        for seed in range(8):
            with self.subTest(seed=seed):
                gated = r.step(scene(rogue(precision="4d6", precision_when=GATE), mark(), seed),
                               dict(main="Strike"))[1]
                bare = r.step(scene(rogue(), mark(), seed), dict(main="Strike"))[1]
                self.assertEqual(gated["dice"], bare["dice"])
                self.assertEqual(strike_event(gated)["damage_dealt"], strike_event(bare)["damage_dealt"])

    def test_ungated_precision_is_unchanged(self):
        """Without the key a plain target still takes precision, as before."""
        for seed, log in self.hits("plain"):
            state = scene(rogue(precision="4d6"), mark(), seed)
            _, ungated = r.step(state, dict(main="Strike"))
            with self.subTest(seed=seed):
                self.assertTrue(precision_riders(ungated))

    def test_best_pair_withheld_draws_no_dice(self):
        """Both best-pair rolls skip the precision dice on a plain target."""
        for seed in range(8):
            with self.subTest(seed=seed):
                pair = r.step(scene(gated("best pair plain"), mark(), seed), dict(main="Strike"))[1]
                bare = r.step(scene(rogue(best_pair=True), mark(), seed), dict(main="Strike"))[1]
                self.assertEqual(pair["dice"], bare["dice"])
                pairs = [x["damage_pairs"] for x in pair["events"] if "damage_pairs" in x]
                self.assertTrue(all(p[0][1] == 0 and p[1][1] == 0 for p in pairs))

    def test_flat_footed_rolls_four_more_dice(self):
        for seed, log in self.hits("flat-footed"):
            bare = r.step(scene(rogue(), mark(), seed, flat_footed=True), dict(main="Strike"))[1]
            with self.subTest(seed=seed):
                self.assertEqual(len(log["dice"]), len(bare["dice"]) + 4)


try:
    import kernel_bridge as bridge
    from test_native_combat import NATIVE, kernel
except ImportError:  # pragma: no cover
    NATIVE = False


def dumps(x):
    return json.dumps(x, sort_keys=True)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Kernel(unittest.TestCase):
    """r.step and bridge.turn on the same retained dice, applied and withheld."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_turns_match(self):
        seen = {True: 0, False: 0}
        for name, (changes, flags, extras, expected, *_) in CASES.items():
            for seed in range(6):
                state = scene(gated(name), mark(**changes), seed, **flags)
                plans = [dict(main="Strike", **extras), {}, dict(main="Strike")]
                sim, dice = copy.deepcopy(state), []
                for plan in plans:
                    sim, log = r.step(sim, plan)
                    dice += log["dice"]
                taped = dict(copy.deepcopy(state), tape=[list(d) for d in dice], cursor=0)
                python, native = copy.deepcopy(taped), copy.deepcopy(taped)
                with self.subTest(name, seed=seed), bridge.native(self.exe, "replay"):
                    for n, plan in enumerate(plans):
                        python, a = r.step(python, plan)
                        native, b = bridge.turn(native, plan)
                        self.assertEqual(dumps(a), dumps(b))
                        self.assertEqual(dumps(python), dumps(native))
                        if n == 0 and strike_event(a)["hit_chassis"] and not strike_event(a).get("defended"):
                            seen[bool(precision_riders(a))] += 1
                            self.assertEqual(bool(precision_riders(a)), expected)
                    self.assertEqual(native["cursor"], len(taped["tape"]))
        self.assertGreater(seen[True], 0)
        self.assertGreater(seen[False], 0)

    def test_kernel_refuses_another_gate(self):
        state = scene(rogue(precision="4d6", precision_when=GATE), mark(), 0)
        state["sheets"][0]["rules"]["Strike"]["effects"][0]["precision_when"] = "flanked"
        with bridge.native(self.exe, "simulation"), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(state, dict(main="Strike"))
        self.assertEqual(str(caught.exception), "precision_when on Strike")


if __name__ == "__main__":
    unittest.main()
