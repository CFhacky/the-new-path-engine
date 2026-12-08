"""Milestone 6 policy settings ruled on 7 December 2026: caution, skill tiers,
familiarity and what Rilvyr may see of an opening.

Shared rules (M6 proposal, ratified): seeds 5000-5023, both fighters adaptive,
no driver declarations, one setting changed at a time with values fixed in
migration/owner_settings.py before any run, the first differing decision
compared with its recorded reasons, and win rates with a 95% interval.
"""

import collections, copy, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "migration"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import owner_settings as osx
import independent_choices as ic
import kernel_bridge as bridge
from test_native_combat import NATIVE, kernel

pit = ic.pit
SEEDS = dict(count=24, start=5000)


class Compared(unittest.TestCase):
    reports = {}

    @classmethod
    def compared(cls, name):
        if name not in cls.reports:
            cls.reports[name] = osx.compare(name, **SEEDS)
        return cls.reports[name]

    def assert_shared_rules(self, report):
        # Choices differ on some seeds, and every first difference carries a
        # recorded reason for each option on both sides, except a side whose
        # window has ended (no record).
        self.assertGreater(report["seeds_differing"], 0)
        for d in report["first_differences"]:
            for side in (d["base"], d["variant"]):
                if side is None:
                    continue
                self.assertEqual(set(side["reasons"]), set(side["legal"]), d["seed"])
                self.assertTrue(all(side["reasons"].values()), d["seed"])
                self.assertTrue(all(side["rejected"].values()), d["seed"])
        for side in report["wins"].values():
            for name in ic.ACTORS:
                low, high = side[name]["interval"]
                self.assertLessEqual(low, side[name]["wins"] / SEEDS["count"])
                self.assertGreaterEqual(high, side[name]["wins"] / SEEDS["count"])


class Caution(Compared):
    def test_rilvyr_presses_with_a_recorded_caution_reason(self):
        report = self.compared("caution")
        self.assert_shared_rules(report)
        for d in report["first_differences"]:
            base, variant = d["base"], d["variant"]
            self.assertEqual(variant["actor"], 1, d["seed"])
            self.assertEqual(variant["decision"], "swift", d["seed"])
            changed = {n for n in variant["legal"] if variant["reasons"][n] != base["reasons"][n]}
            self.assertTrue(changed, d["seed"])
            for n in changed:
                self.assertEqual(
                    variant["reasons"][n], "press before seeing the opponent idle (lower caution)"
                )
            # Guard is declined: whatever he takes is not the guard stance.
            self.assertNotEqual(variant["preferred"], "Enter Pearl", d["seed"])

    def test_the_ruled_setup_keeps_every_choice_explained_and_resolved(self):
        report = ic.audit(**SEEDS, **osx.RULED)
        self.assertNotIn("unexplained", report["resolution"])
        for name, a in report["actors"].items():
            self.assertEqual(a["driver_keys"], {}, name)
            self.assertEqual(a["unexplained_legal"], 0, name)
            self.assertEqual(a["unexplained_refusal"], 0, name)
        self.assertGreater(report["actors"]["Rilvyr"]["chosen"].get("swift: Enter Punishing", 0), 0)

    def test_neutral_caution_matches_no_setting(self):
        cards = pit.prepare("measured", "default")
        plain = ic.bout(cards, 5000, revision=2)
        neutral = ic.bout(cards, 5000, revision=2, caution={"Arik": 0, "Rilvyr": 0})
        self.assertEqual(osx.decisions(plain[1]), osx.decisions(neutral[1]))


class SkillTiers(Compared):
    def test_novice_takes_sheet_order_with_the_tier_as_reason(self):
        for name, actor in (("arik_novice", 0), ("rilvyr_novice", 1)):
            report = self.compared(name)
            self.assert_shared_rules(report)
            self.assertEqual(report["seeds_differing"], SEEDS["count"], name)
            for d in report["first_differences"]:
                variant = d["variant"]
                self.assertEqual(variant["actor"], actor, (name, d["seed"]))
                self.assertLessEqual(
                    set(variant["reasons"].values()), {"sheet order (novice tier)"}, (name, d["seed"])
                )
                if variant["legal"]:
                    self.assertEqual(variant["preferred"], variant["legal"][0])

    def test_novice_never_overrides_sheet_order(self):
        report = ic.audit(**SEEDS, skill=dict(osx.VETERANS, Rilvyr="novice"))
        self.assertEqual(report["actors"]["Rilvyr"]["overrode_sheet_order"], 0)
        veteran = ic.audit(**SEEDS, skill=osx.VETERANS)
        self.assertGreater(veteran["actors"]["Rilvyr"]["overrode_sheet_order"], 0)

    def test_middle_tier_drops_the_cautious_guard(self):
        report = self.compared("rilvyr_middle")
        self.assert_shared_rules(report)
        stances = {"Enter Pearl", "Enter Punishing"}
        for d in report["first_differences"]:
            base, variant = d["base"], d["variant"]
            self.assertEqual(variant["actor"], 1, d["seed"])
            changed = {n for n in variant["legal"] if variant["reasons"][n] != base["reasons"].get(n)}
            # Only the stance choice moves: the plain ranking has no guard
            # for an opponent not yet seen idle.
            self.assertTrue(changed and changed <= stances, (d["seed"], changed))

    def test_tiers_are_per_fighter(self):
        cards = pit.prepare("measured", "default")
        s = pit.setup(cards, 5, 5000, skill={"Arik": "veteran", "Rilvyr": "middle"})
        self.assertEqual((s["adaptive"], s["tactics_revision"]), ([0, 1], [2, 1]))
        s = pit.setup(cards, 5, 5000, skill={"Arik": "novice", "Rilvyr": "veteran"})
        self.assertEqual((s["adaptive"], s["tactics_revision"]), ([1], [1, 2]))
        with self.assertRaisesRegex(ValueError, "every fighter"):
            pit.setup(cards, 5, 5000, skill={"Arik": "veteran"})
        with self.assertRaisesRegex(ValueError, "unsupported tactical revision"):
            pit.setup(cards, 5, 5000, adaptive=[0], revision={"Arik": 3})
        with self.assertRaisesRegex(ValueError, "unsupported caution"):
            pit.setup(cards, 5, 5000, caution={"Rilvyr": -2})
        with self.assertRaisesRegex(ValueError, "unsupported caution"):
            pit.setup(cards, 5, 5000, caution={"Nobody": 0})


class Familiarity(Compared):
    def test_known_opponent_skips_the_inspection_with_the_existing_reason(self):
        # Hypothetical: the ruled default is no familiarity for either fighter.
        report = self.compared("familiarity")
        self.assertTrue(report["hypothetical"])
        self.assert_shared_rules(report)
        for d in report["first_differences"]:
            self.assertEqual(
                d["variant"]["reasons"]["Insightful Manipulator"],
                "inspection unavailable by policy or already complete",
            )

    def test_default_is_no_prior_knowledge(self):
        cards = pit.prepare("measured", "default")
        s = pit.setup(cards, 5, 5000, **osx.RULED)
        self.assertTrue(all("assessed" not in u for u in s["units"]))
        s = pit.setup(cards, 5, 5000, familiar={"Arik": ["Rilvyr"]})
        self.assertEqual(set(s["units"][0]["assessed"]), {"1"})
        self.assertNotIn("assessed", s["units"][1])
        with self.assertRaisesRegex(ValueError, "unknown familiar actor"):
            pit.setup(cards, 5, 5000, familiar={"Arik": ["Arik"]})


class OpeningVisibility(unittest.TestCase):
    """Rilvyr's opening eligibility uses only what he can see (ruling 8)."""

    def test_eligibility_does_not_read_the_opponent_sheet(self):
        # Without Arik's contest entry Rilvyr still tries the opening: he
        # cannot see the sheet. The attempt finds nothing, spends the
        # once-per-bout check without a roll, and his window chooses again.
        cards = copy.deepcopy(pit.prepare("measured", "default"))
        for c in cards:
            c["card"].pop("contests", None)
        report = collections.Counter()
        for seed in range(SEEDS["start"], SEEDS["start"] + 8):
            state, logs, _ = ic.bout(cards, seed)
            flat = [e for turn in logs for e in turn["events"]]
            for k, e in enumerate(flat):
                if "opening" not in e:
                    continue
                self.assertEqual(
                    e, dict(actor=1, opening="disarmed", recognized=False, absent=True, slot_spent=False)
                )
                report["attempts"] += 1
                after = flat[k + 1]
                self.assertEqual((after["decision"], after["actor"]), ("main", 1))
                self.assertEqual(after["rejected"]["Combat Familiarity"], "opening unavailable")
            self.assertNotIn("disarmed", [x for u in state["units"] for x in u.get("statuses", [])])
        self.assertEqual(report["attempts"], 8)


@unittest.skipUnless(NATIVE, "native kernel not built")
@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelMatchesNewSettings(unittest.TestCase):
    """The kernel ranks with caution and per-fighter tiers as the reference
    does: whole fights, stepped by both on the same dice, are identical.
    Familiarity needs no port: it pre-fills ``assessed``, which the kernel
    already reads."""

    def test_each_setting_replays(self):
        exe = kernel()
        cards = pit.prepare("measured", "default")
        seen = collections.Counter()
        for settings in (
            dict(caution={"Rilvyr": -1}),
            dict(caution={"Arik": -1, "Rilvyr": -1}),
            dict(skill={"Arik": "veteran", "Rilvyr": "middle"}),
            dict(skill={"Arik": "novice", "Rilvyr": "veteran"}),
        ):
            for seed in range(5000, 5004):
                start = pit.setup(cards, 5, seed, adaptive=[0, 1], revision=2, trace=True, **settings)
                walk, plans, dice = copy.deepcopy(start), [], []
                while not walk["winner"] and walk["index"] < 60:
                    plan = pit.choose(pit.r.Turn(copy.deepcopy(walk)), "measured", [])
                    walk, log = pit.r.step(walk, plan)
                    plans.append(plan)
                    dice += log["dice"]
                taped = dict(copy.deepcopy(start), tape=[list(d) for d in dice], cursor=0)
                python, native = copy.deepcopy(taped), copy.deepcopy(taped)
                with self.subTest(settings=settings, seed=seed), bridge.native(exe, "replay"):
                    for plan in plans:
                        python, a = pit.r.step(python, plan)
                        native, b = bridge.turn(native, plan)
                        self.assertEqual(ic.json.dumps(a, sort_keys=True), ic.json.dumps(b, sort_keys=True))
                        self.assertEqual(ic.json.dumps(python, sort_keys=True), ic.json.dumps(native, sort_keys=True))
                        for e in a["events"]:
                            for why in (e.get("reasons") or {}).values():
                                seen[why] += 1
        self.assertGreater(seen["press before seeing the opponent idle (lower caution)"], 0)
        self.assertGreater(seen["sheet order (novice tier)"], 0)

    def test_hidden_opening_replays(self):
        """Ruling 8: with no contest entry on the opponent the kernel, like the
        reference, attempts the opening, spends the check without a roll and
        lets the window choose again."""
        exe = kernel()
        cards = copy.deepcopy(pit.prepare("measured", "default"))
        for c in cards:
            c["card"].pop("contests", None)
        absent = 0
        for seed in range(5000, 5008):
            start = pit.setup(cards, 5, seed, adaptive=[0, 1], revision=2, trace=True)
            walk, plans, dice = copy.deepcopy(start), [], []
            while not walk["winner"] and walk["index"] < 60:
                plan = pit.choose(pit.r.Turn(copy.deepcopy(walk)), "measured", [])
                walk, log = pit.r.step(walk, plan)
                plans.append(plan)
                dice += log["dice"]
            taped = dict(copy.deepcopy(start), tape=[list(d) for d in dice], cursor=0)
            python, native = copy.deepcopy(taped), copy.deepcopy(taped)
            with self.subTest(seed=seed), bridge.native(exe, "replay"):
                for plan in plans:
                    python, a = pit.r.step(python, plan)
                    native, b = bridge.turn(native, plan)
                    self.assertEqual(ic.json.dumps(a, sort_keys=True), ic.json.dumps(b, sort_keys=True))
                    self.assertEqual(ic.json.dumps(python, sort_keys=True), ic.json.dumps(native, sort_keys=True))
                    absent += sum(1 for e in a["events"] if e.get("absent"))
        self.assertGreater(absent, 0)


if __name__ == "__main__":
    unittest.main()
