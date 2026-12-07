"""Shared sensing on independent control sheets (SRD 3.5).

Hearing uses the SRD Invisibility Listen table. Awareness, direction,
pinpointed position and sight stay distinct. Special senses apply only when the
creature has the named sense.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "roster")]
import characters, roster as r, sensing  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def sheet(name, **changes):
    raw = json.loads((CONTROLS / f"{name}.json").read_text(encoding="utf8"))
    raw.update(changes)
    for key in [k for k, v in changes.items() if v is None]:
        raw.pop(key)
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / f"{name}.json"
        path.write_text(json.dumps(raw), encoding="utf8")
        report = characters.compile_files([path])
    assert report["ready"], report["errors"]
    return report


EVOKER, HOB, RAT = sheet("evoker"), sheet("hobgoblin-warrior"), sheet("dire-rat")


def scene(seed, actors, reports, order, zones=None, hearing=True):
    state = r.start(reports, actors, seed, scoped=True, zones=zones)
    state["order"] = order
    for u in state["units"]:
        u["native"]["hp"] = 60
    if hearing:
        state["hearing"] = True
    return state


def listening(seed, hob_move, hob_at=(40, 0, 0), zones=None, evoker=EVOKER, **hob):
    """The invisible hobgoblin acts, then the evoker's free Listen check."""
    state = scene(seed, [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
                         dict(id="Hob", team="b", position=list(hob_at), speed=30,
                              invisible=True, **hob)],
                  [evoker, HOB], [1, 0], zones)
    state, _ = r.step(state, dict(move=hob_move, main="pass") if hob_move else dict(main="pass"))
    after, log = r.step(state, {})
    return state, after, log, [e for e in log["events"] if "listen" in e]


class Hearing(unittest.TestCase):
    def test_listen_records_every_part_of_the_dc(self):
        results = set()
        for seed in range(30):
            _, after, log, checks = listening(seed, [30, 0, 0])
            self.assertEqual(len(checks), 1)
            e = checks[0]
            self.assertEqual((e["row"], e["move_silently"]["bonus"]), ("moving at half speed", 3))
            self.assertEqual(e["base_dc"], e["move_silently"]["total"])
            self.assertEqual((e["distance_mod"], e["obstacle_mod"], e["obstacles"]), (3, 0, []))
            self.assertEqual(e["dc"], e["base_dc"] + 3)
            self.assertEqual((e["bonus"], e["listen_total"]), (0, e["roll"]))
            self.assertEqual(e["result"], "detected" if e["roll"] >= e["dc"] else "not heard")
            self.assertEqual(log["dice"][:2], [[20, e["move_silently"]["face"]], [20, e["roll"]]])
            view = r.awareness(after, "Evoker")
            if e["result"] == "detected":
                # Awareness and direction, not a position.
                self.assertEqual(view["direction"], {"Hob": [1.0, 0.0, 0.0]})
                self.assertEqual((view["pinpointed"], view["unlocated"]), ({}, []))
                with self.assertRaisesRegex(ValueError, "target unavailable"):
                    r.step(after, dict(main="Magic Missile", target="Hob"))
            else:
                self.assertEqual(view["direction"], {})
                self.assertNotIn("Hob", after["actors"][0].get("known", []))
            results.add(e["result"])
        self.assertEqual(results, {"detected", "not heard"})

    def test_movement_rows(self):
        _, _, _, (full,) = listening(3, [10, 0, 0])  # 30 ft: full speed
        self.assertEqual(full["row"], "moving at full speed")
        self.assertEqual(full["base_dc"], full["move_silently"]["total"] - 4)
        _, _, log, checks = listening(3, None)  # holding still: no table row, no sound
        self.assertEqual(checks, [])
        self.assertEqual(log["dice"], [])
        _, _, _, checks = listening(3, [30, 0, 0], audible=False)
        self.assertEqual(checks, [])

    def test_obstacles(self):
        door = [dict(min=[20, -5, 0], max=[21, 5, 10], tags=["door"])]
        _, _, _, (e,) = listening(5, [30, 0, 0], zones=door)
        self.assertEqual((e["obstacles"], e["obstacle_mod"]), (["door"], 5))
        wall = [dict(min=[20, -5, 0], max=[21, 5, 10], tags=["solid", "stone wall"])]
        _, _, _, (e,) = listening(5, [30, 0, 0], zones=wall)
        self.assertEqual((e["obstacles"], e["obstacle_mod"]), (["stone wall"], 15))
        self.assertEqual(e["dc"], e["base_dc"] + 3 + 15)

    def test_combat_noise_can_pinpoint(self):
        """The rat hears the invisible hobgoblin fight: DC 0 + 2 for 25 ft."""
        outcomes = {}
        for seed in range(60):
            state = scene(seed, [
                dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
                dict(id="Hob", team="b", position=[5, 0, 0], speed=30, invisible=True),
                dict(id="Rat", team="a", position=[30, 0, 0], speed=40),
            ], [EVOKER, HOB, RAT], [1, 2, 0])
            state, _ = r.step(state, dict(main="Longsword", target="Evoker"))
            after, log = r.step(state, dict(main="pass"))
            (e,) = [x for x in log["events"] if "listen" in x]
            self.assertEqual((e["row"], e["move_silently"], e["base_dc"], e["dc"]),
                             ("in combat or speaking", None, 0, 2))
            expected = ("pinpointed" if e["listen_total"] >= 22 else "detected")
            self.assertEqual(e["result"], expected)
            view = r.awareness(after, "Rat")
            if expected == "pinpointed":
                self.assertEqual(view["pinpointed"], {"Hob": [5, 0, 0]})
                # A fix does not survive the hobgoblin moving.
                moved = after
                moved, _ = r.step(moved, dict(main="pass"))  # evoker
                moved, _ = r.step(moved, dict(move=[5, 10, 0], main="pass"))  # hob
                self.assertNotIn("Hob", r.awareness(moved, "Rat")["pinpointed"])
            else:
                self.assertEqual((view["pinpointed"], list(view["direction"])), ({}, ["Hob"]))
            outcomes[expected] = True
        self.assertEqual(set(outcomes), {"pinpointed", "detected"})

    def test_missing_skill_is_unresolved(self):
        mute = sheet("evoker", skills=None)
        _, _, log, (e,) = listening(2, [30, 0, 0], evoker=mute)
        self.assertEqual((e["result"], e["missing"]), ("unresolved", "Listen"))
        self.assertEqual(log["dice"], [])

    def test_hearing_is_off_unless_the_scene_enables_it(self):
        state = scene(1, [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
                          dict(id="Hob", team="b", position=[40, 0, 0], speed=30, invisible=True)],
                      [EVOKER, HOB], [1, 0], hearing=False)
        state, _ = r.step(state, dict(move=[30, 0, 0], main="pass"))
        after, log = r.step(state, {})
        self.assertFalse(any("listen" in e for e in log["events"]))
        self.assertNotIn("activity", after)


class PinpointWithoutSight(unittest.TestCase):
    def struck(self):
        for seed in range(40):
            state = scene(seed, [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
                                 dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                      invisible=True)], [EVOKER, HOB], [1, 0], hearing=False)
            state, log = r.step(state, {})
            hit = next(e for e in log["events"] if "attacker" in e)
            if hit["hit_chassis"] and not hit.get("defended") and not hit["confirmed_crit"]:
                return state
        self.fail("no seed produced a plain hit")

    def test_sight_actions_refuse_a_pinpoint(self):
        state = self.struck()
        self.assertEqual(r.awareness(state, "Evoker")["pinpointed"], {"Hob": [5, 0, 0]})
        with self.assertRaisesRegex(ValueError, "requires sight of the target"):
            r.step(state, dict(main="Magic Missile", target="Hob"))
        # An attack roll may use the pinpoint, with total concealment.
        r.step(state, dict(main="Quarterstaff", target="Hob"))


class SpecialSenses(unittest.TestCase):
    def duel(self, seed, senses=None, hob_at=(20, 0, 0), sheet_=EVOKER, observer=None):
        evoker = dict(id="Evoker", team="a", position=[0, 0, 0], speed=30)
        if senses:
            evoker["senses"] = senses
        return scene(seed, [evoker, dict(id="Hob", team="b", position=list(hob_at), speed=30,
                                         invisible=True)], [sheet_, HOB], [1, 0], hearing=False)

    def test_blindsense_pinpoints_without_sight(self):
        state = self.duel(1, dict(blindsense=dict(range=30)))
        view = r.awareness(state, "Evoker")
        self.assertEqual((view["located"].get("Hob"), view["pinpointed"]),
                         (None, {"Hob": [20, 0, 0]}))
        with self.assertRaisesRegex(ValueError, "requires sight of the target"):
            r.step(dict(state, order=[0, 1]), dict(main="Magic Missile", target="Hob"))
        far = self.duel(1, dict(blindsense=dict(range=10)))
        self.assertEqual(r.awareness(far, "Evoker")["pinpointed"], {})
        wall = r.start([EVOKER, HOB], [
            dict(id="Evoker", team="a", position=[0, 0, 0], senses=dict(blindsense=dict(range=30))),
            dict(id="Hob", team="b", position=[20, 0, 0], invisible=True)], 1, scoped=True,
            zones=[dict(min=[9, -5, 0], max=[10, 5, 10], tags=["solid"])])
        self.assertEqual(r.awareness(wall, "Evoker")["pinpointed"], {})

    def test_blindsight_overcomes_invisibility(self):
        state = self.duel(1, dict(blindsight=dict(range=30)))
        self.assertIn("Hob", r.awareness(state, "Evoker")["located"])
        # As in Temple+, blindsight has no line-of-effect test.
        walled = r.start([EVOKER, HOB], [
            dict(id="Evoker", team="a", position=[0, 0, 0], senses=dict(blindsight=dict(range=30))),
            dict(id="Hob", team="b", position=[20, 0, 0], invisible=True)], 1, scoped=True,
            zones=[dict(min=[9, -5, 0], max=[10, 5, 10], tags=["barrier"])])
        self.assertIn("Hob", r.awareness(walled, "Evoker")["located"])
        _, log = r.step(dict(state, order=[0, 1]), dict(main="Magic Missile", target="Hob"))
        self.assertTrue(any(e.get("ability") == "Magic Missile" for e in log["events"]))

    def test_tremorsense_needs_ground_and_movement(self):
        state = self.duel(1, dict(tremorsense=dict(range=30)))
        self.assertEqual(r.awareness(state, "Evoker")["pinpointed"], {})  # hob has not acted
        state, _ = r.step(state, dict(move=[15, 0, 0], main="pass"))
        self.assertEqual(r.awareness(state, "Evoker")["pinpointed"], {"Hob": [15, 0, 0]})
        flying = self.duel(1, dict(tremorsense=dict(range=30)), hob_at=(20, 0, 10))
        flying["actors"][1]["fly"] = 30
        flying, _ = r.step(flying, dict(move=[15, 0, 10], main="pass"))
        self.assertEqual(r.awareness(flying, "Evoker")["pinpointed"], {})

    def test_scent_gives_presence_direction_and_adjacent_pinpoint(self):
        def rat(seed, hob_at):
            return scene(seed, [dict(id="Rat", team="a", position=[0, 0, 0], speed=40),
                                dict(id="Hob", team="b", position=list(hob_at), speed=30,
                                     invisible=True)], [RAT, HOB], [0, 1], hearing=False)

        after, log = r.step(rat(1, (20, 0, 0)), dict(main="pass"))
        self.assertIn(dict(actor=0, sensed="Hob", sense="scent", located=False,
                           source=RAT["card"]["senses"]["scent"]["source"]), log["events"])
        view = r.awareness(after, "Rat")
        self.assertEqual((view["unlocated"], view["direction"], view["pinpointed"]), (["Hob"], {}, {}))
        after, _ = r.step(rat(1, (20, 0, 0)), dict(note_scent=True, main="pass"))
        self.assertEqual(r.awareness(after, "Rat")["direction"], {"Hob": [1.0, 0.0, 0.0]})
        with self.assertRaisesRegex(ValueError, "move action"):
            r.step(rat(1, (20, 0, 0)), dict(note_scent=True, move=[5, 0, 0]))
        far, log = r.step(rat(1, (40, 0, 0)), dict(main="pass"))
        self.assertFalse(any("sensed" in e for e in log["events"]))
        self.assertEqual(r.awareness(rat(1, (5, 0, 0)), "Rat")["pinpointed"], {"Hob": [5, 0, 0]})
        # Without the sense, nothing is noticed.
        with self.assertRaisesRegex(ValueError, "no scent"):
            r.step(self.duel(1), dict(note_scent=True))

    def test_unpublished_senses_need_a_source_and_a_stated_reach(self):
        for bad, message in (
            (dict(spiritual=dict(range=100)), "unsourced sense spiritual"),
            (dict(spiritual=dict(range=100, source="x")), "must state what it determines"),
            (dict(blindsight=dict()), "needs a range"),
        ):
            with self.assertRaisesRegex(ValueError, message):
                self.duel(1, bad)
        state = self.duel(1, dict(spiritual=dict(range=100, source="fixture: test sense",
                                                 determines="presence")))
        after, log = r.step(dict(state, order=[0, 1]), dict(main="pass"))
        self.assertEqual(r.awareness(after, "Evoker")["unlocated"], ["Hob"])


class Receipts(unittest.TestCase):
    def test_pins_cover_the_sourced_spans(self):
        pins = json.loads(sensing.PINS.read_text(encoding="utf8"))
        self.assertEqual(set(pins), set(sensing.SPANS))

    @unittest.skipUnless(os.environ.get("NEW_PATH_SRD_PAGE"), "saved SRD page not supplied")
    def test_saved_srd_page_matches_the_pins(self):
        pins = json.loads(sensing.PINS.read_text(encoding="utf8"))
        self.assertEqual(sensing.receipts(os.environ["NEW_PATH_SRD_PAGE"]), pins)


@unittest.skipUnless(os.environ.get("NEW_PATH_RETSU_JOURNAL"), "private Retsu journal not supplied")
class RetsuRecordedState(unittest.TestCase):
    def test_replay_keeps_the_recorded_knowledge(self):
        import rehearsal

        state, _, _ = rehearsal.setup(Path(os.environ["NEW_PATH_RETSU_JOURNAL"]))
        self.assertNotIn("hearing", state)
        retsu = next(x for x in state["actors"] if x["id"] == "Retsu")
        self.assertNotIn("senses", retsu)
        view = r.awareness(state, "Retsu")
        self.assertEqual((view["unlocated"], view["pinpointed"], view["direction"]),
                         (["Aspect"], {}, {}))


if __name__ == "__main__":
    unittest.main()


class RetsuFreshSense(unittest.TestCase):
    """Owner ruling, 7 December 2026: presence plus direction, 60 ft, walls
    do not block it, and no targeted attack from this sense alone."""

    def duel(self, hob_at=(40, 0, 0), zones=None):
        sys.path.insert(0, str(ROOT / "examples" / "roster"))
        import retsu_fresh

        retsu = dict(id="Retsu", team="a", position=[0, 0, 0], speed=30, senses=retsu_fresh.spiritual_sense())
        hob = dict(id="Hob", team="b", position=list(hob_at), speed=30, invisible=True)
        return scene(1, [retsu, hob], [EVOKER, HOB], [1, 0], zones=zones, hearing=False), retsu_fresh

    def test_direction_without_location_or_targeting(self):
        state, _ = self.duel()
        state, log = r.step(state, dict(main="pass"))  # the hob's turn; hers starts next
        state, log = r.step(state, dict(main="pass"))
        view = r.awareness(state, "Retsu")
        self.assertEqual(view["pinpointed"], {})
        self.assertIn("Hob", view["direction"])
        with self.assertRaisesRegex(ValueError, "target unavailable|no perceived target"):
            r.step(dict(state, order=[0, 1], index=0), dict(main="Magic Missile", target="Hob"))
        seen, _ = self.duel()
        seen["actors"][1]["invisible"] = False
        r.step(dict(seen, order=[0, 1], index=0), dict(main="Magic Missile", target="Hob"))

    def test_range_and_walls(self):
        far, _ = self.duel(hob_at=(70, 0, 0))
        far, _ = r.step(far, dict(main="pass"))
        far, _ = r.step(far, dict(main="pass"))
        self.assertNotIn("Hob", r.awareness(far, "Retsu")["direction"])
        walled, _ = self.duel(zones=[dict(min=[19, -5, 0], max=[20, 5, 10], tags=["solid", "barrier"])])
        walled, _ = r.step(walled, dict(main="pass"))
        walled, _ = r.step(walled, dict(main="pass"))
        self.assertIn("Hob", r.awareness(walled, "Retsu")["direction"])

    def test_historical_replay_is_refused(self):
        _, retsu_fresh = self.duel()
        with self.assertRaisesRegex(ValueError, "historical replay"):
            retsu_fresh.fresh(dict(actors=[dict(id="Retsu")], tape=[]))
        out = retsu_fresh.fresh(dict(actors=[dict(id="Retsu")]))
        self.assertEqual(out["actors"][0]["senses"]["spiritual"]["determines"], "direction")

