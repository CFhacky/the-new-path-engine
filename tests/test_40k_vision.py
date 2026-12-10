"""Source-pinned worn optics in retained roster checks and sight lines."""

import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]
import fight
import field_spells
import kernel_bridge as bridge
import roster
from importers import translated
from native_gate import kernel
from test_native_turn import refusal

THERMAL = ("tr-infra-red-goggles",) + tuple(
    f"tr-preysense-goggles-from-{book}-core-rulebook-wh40krp-gear"
    for book in ("black-crusade", "only-war", "rogue-trader")
)
PHOTO = ("tr-photo-visors-contacts", "tr-photo-visors-photo-contacts")
NIGHT = "night_visual_perception"


def zone(*tags):
    return dict(min=[-1, -5, -5], max=[75, 5, 5], tags=list(tags))


class TranslatedVision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def fixture(self, optic="", *, defending=False, distance=30, zones=(), tape=()):
        actors = ["hobgoblin", "troll"]
        if optic:
            actors[int(defending)] += "+" + optic
        state, _ = fight.build(actors[:1], actors[1:], 0, gap=distance)
        state.update(order=[0, 1], tape=list(tape), cursor=0, zones=list(zones))
        observer, target = state["actors"]
        state["fixes"] = {observer["id"]: {target["id"]: target["position"]}}
        return state

    def run_both(self, state, name):
        plan = {"main": name, "swift": "pass"}
        expected = roster.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            actual = bridge.turn(copy.deepcopy(state), plan)
        self.assertEqual(actual, expected)
        return actual

    def look(self, optic="", *, distance=30, zones=(), target=None, seen=True):
        state = self.fixture(optic, distance=distance, zones=zones)
        if target:
            state["actors"][1].update(target)
        rule = dict(
            time="main", needs_sight=True,
            effects=[dict(op="mod", target="other", stat="ac", value=0)],
        )
        fight._add_rule(state["sheets"][0], "Read target", rule, {})
        if seen:
            after, log = self.run_both(state, "Read target")
            self.assertEqual(after["cursor"], 0)
            self.assertIn("Read target", [e.get("ability") for e in log["events"]])
        else:
            plan = {"main": "Read target", "swift": "pass", "target": state["actors"][1]["id"]}
            expected = ("illegal main action Read target (requires sight of the target)", True)
            self.assertEqual(refusal(roster.step, state, plan), expected)
            with bridge.native(self.exe, "replay"):
                self.assertEqual(refusal(bridge.turn, state, plan), expected)

    def test_all_six_receipts_fit_and_grant_their_darkness_vision(self):
        for slug in THERMAL + tuple(optic + "-common" for optic in PHOTO):
            with self.subTest(optic=slug):
                item = fight.addable("tr-")[slug]
                key = translated.row_key(*item["receipt"]["source"].split("|", 2))
                self.assertTrue(translated.source_matches(key))
                self.look(slug, distance=60, zones=[zone("dark")])
                self.look(slug, distance=61, zones=[zone("dark")], seen=False)
        self.look(zones=[zone("dark")], seen=False)
        self.look(zones=[zone("dark"), zone("light")])

    def test_thermals_need_heat_and_neither_optic_bypasses_obstruction(self):
        _, darkness, _ = field_spells.compile_spell("Darkness", 3)
        self.look(THERMAL[0], zones=[zone("dark")], target={"thermal_signature": False}, seen=False)
        self.look(PHOTO[0] + "-common", zones=[zone("dark")], target={"thermal_signature": False})
        for optic in (THERMAL[0], PHOTO[0] + "-good"):
            self.look(optic, zones=[zone("dark")], target={"invisible": True}, seen=False)
            self.look(optic, zones=[zone("dark"), zone("fog")], seen=False)
            self.look(optic, zones=[zone(*darkness["tags"], "magical_darkness")], seen=False)
            wall = dict(min=[10, -2, -2], max=[12, 2, 2], tags=["opaque"])
            self.look(optic, zones=[zone("dark"), wall], seen=False)

    def test_only_ordinary_shadow_miss_chance_is_removed(self):
        _, darkness, _ = field_spells.compile_spell("Darkness", 3)
        for optic, retained, expected_miss_chance in (
            ("", [[20, 17], [100, 10]], 20),
            (THERMAL[0], [[20, 17], [6, 6], [6, 6], [6, 6], [8, 4]], None),
            (PHOTO[0] + "-common", [[20, 17], [6, 6], [6, 6], [6, 6], [8, 4]], None),
            (PHOTO[0] + "-good", [[20, 17], [100, 10]], 20),
        ):
            magical = optic.endswith("-good")
            tags = darkness["tags"] if magical else ("shadowy",)
            state = self.fixture(optic, distance=5, zones=[zone(*tags)], tape=retained)
            if magical:
                # Legacy actor darkvision can see this encounter area. The new
                # lens still cannot remove its magical concealment.
                state["actors"][0]["darkvision"] = 60
            _, log = self.run_both(state, "Longsword")
            event = next((e for e in log["events"] if "concealment" in e), {})
            self.assertEqual(event.get("concealment"), expected_miss_chance)

    def test_night_perception_bonus_does_not_raise_other_checks(self):
        optic = THERMAL[0] + "+" + THERMAL[1]
        for lens, bonus in ((optic, 20), (PHOTO[0] + "-good", 0), ("", 0)):
            for stat, kind in (("per", NIGHT), ("per", "day_visual_perception"),
                               ("per", "night_listening"), ("ag", NIGHT), ("per", None)):
                with self.subTest(lens=lens, stat=stat, kind=kind):
                    state = self.fixture(lens, tape=[[100, 45]])
                    report = state["sheets"][0]
                    report["card"]["characteristics"] = {"per": 32, "ag": 32}
                    test = dict(op="test", stat=stat, effects=[])
                    if kind:
                        test["kind"] = kind
                    fight._add_rule(report, "Perception test", dict(time="main", effects=[test]), {})
                    _, log = self.run_both(state, "Perception test")
                    event = next(e for e in log["events"] if "target_number" in e)
                    target = 32 + (bonus if stat == "per" and kind == NIGHT else 0)
                    self.assertEqual((event["target_number"], event["roll"]), (target, 45))
                    self.assertEqual(event["result"], "success" if 45 <= target else "failure")
        for op, head, dice, boost in (("check", {"dc": 15, "modifier": 2}, [[20, 9]], 4),
                                      ("native_check", {"skill": 11}, [[6, 4], [6, 4], [6, 4]], 2)):
            for context in (None, NIGHT):
                state = self.fixture(optic, tape=dice)
                test = dict(op=op, effects=[], **head)
                if context:
                    test["context"] = context
                fight._add_rule(state["sheets"][0], "Vision check", dict(time="main", effects=[test]), {})
                _, log = self.run_both(state, "Vision check")
                event = next(e for e in log["events"] if e.get("mode") == "check")
                self.assertEqual(event["modifier"], head.get("modifier", 0) + (boost if context else 0))
                self.assertEqual(event["success"], bool(context))

    def test_good_workmanship_ignores_only_the_photon_flash_payload(self):
        for visor in PHOTO:
            for grade, tag, immune in (("good", "photon_flash", True), ("common", "photon_flash", False),
                                       ("good", "dazzle", False)):
                with self.subTest(visor=visor, grade=grade, tag=tag):
                    state = self.fixture(f"{visor}-{grade}", defending=True, distance=5,
                                         tape=[] if immune else [[20, 5]])
                    rule = dict(time="main", effects=[
                        dict(op="mod", stat="dazed", target="other", value=1, condition=tag,
                             save="fort", dc=19),
                    ])
                    fight._add_rule(state["sheets"][0], "Tagged effect", rule, {})
                    after, log = self.run_both(state, "Tagged effect")
                    self.assertEqual(after["cursor"], 0 if immune else 1)
                    self.assertEqual(any(e.get("immune") == tag for e in log["events"]), immune)
                    self.assertEqual(any(m["stat"] == "dazed" for m in after["units"][1]["mods"]), not immune)


if __name__ == "__main__":
    unittest.main()
