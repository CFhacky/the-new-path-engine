import unittest
from unittest.mock import patch
import tempfile, json
from pathlib import Path
from test_characters import a, s, cli, card, setup, EX


class Catalog(unittest.TestCase):
    def test_lists(self):
        x = s.text_fields(
            "Feats: Evasion; Unknown (a, b)\nAdvantages | 129\nClass Features: Improved Evasion"
        )
        self.assertEqual(x["features"], ["Evasion", "Unknown (a, b)", "Improved Evasion"])
        self.assertFalse(card(features=x["features"])["ready"])
        self.assertTrue(card(features=["improved   EVASION"])["ready"])

    def test_external(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "shared.json"
            p.write_text(json.dumps({"library": {"Gift": a.BUILTINS["Evasion"]}}))
            q = Path(d) / "actor.json"
            raw = json.loads((EX / "arik.json").read_text())
            raw.pop("policy")
            raw["features"] = ["Gift"]
            q.write_text(json.dumps(raw))
            report = cli.compile_files([q], catalogs=[p])
            self.assertTrue(report["ready"], report["errors"])
            self.assertIn("Gift", report["rules"])
            with self.assertRaises(ValueError):
                cli.compile_files([q], catalogs=[p, p])
            p.unlink()
            q.write_text(json.dumps(report))
            self.assertTrue(cli.load(q)["ready"])

    def test_expiry(self):
        x = setup(card(features=["Haste (active)"], parameters={"haste_turns": 1}))
        self.assertEqual(a.Turn(x).mod(0, "ref"), 1)
        y, _ = a.step(x, {"main": "pass"})
        self.assertEqual(a.Turn(y).mod(0, "ref"), 0)
        self.assertEqual(a.Turn(x).mod(0, "extra"), 1)

    def test_evasion(self):
        for name, saved, loss in [
            ("Evasion", True, 0),
            ("Evasion", False, 11),
            ("Improved Evasion", False, 5),
            ("Improved Evasion", True, 0),
        ]:
            t = a.Turn(setup(card(features=[name])))
            with patch.object(t, "save", return_value=saved):
                t.effect(0, dict(op="energy", kind="cold", value=11, save="ref", dc=15, half=True))
            self.assertEqual(t.d[0].hp, 40 - loss)

    def test_pool_effects(self):
        x = card(pools={"ki": {"max": 4, "current": 1}})
        self.assertTrue(x["ready"], x["errors"])
        t = a.Turn(setup(x))
        t.effect(0, dict(op="restore", pool="ki", value=9))
        self.assertEqual(t.u[0]["left"]["ki"], 4)
        t.d[0].hp = 30
        t.effect(0, dict(op="heal", value=20, from_pool="ki"))
        self.assertEqual((t.d[0].hp, t.u[0]["left"]["ki"]), (34, 0))

    def test_opponent_window(self):
        x = setup(
            card(
                abilities={
                    "wait": dict(time="main", effects=[dict(op="heal", value=1)]),
                    "reply": dict(time="opponent_end", effects=[dict(op="heal", value=1)]),
                }
            )
        )
        for expected in [False, True]:
            x, log = a.step(x, {"main": "pass"})
            self.assertEqual(any(e.get("ability") == "reply" for e in log["events"]), expected)

    def test_flurry(self):
        r = cli.compile_files([EX / "arik.json"])
        x = setup(r, card("B", hp=500, ac=90, defense=0))
        _, log = a.step(x, {"main": "Greater Flurry"})
        self.assertEqual(sum("hit_chassis" in e for e in log["events"]), 7)

    def test_threshold(self):
        t = a.Turn(setup(cli.compile_files([EX / "arik.json"])))
        for hp, eligible in [(23, False), (22, True)]:
            t.d[0].hp = hp
            self.assertEqual(t.eligible(0, "Wholeness of Body"), eligible)

    def test_bad_initial(self):
        self.assertFalse(card(features=["Haste (active)"])["ready"])
        self.assertFalse(
            card(abilities={"bad": dict(time="initial", effects=[dict(op="heal", value=10)])})[
                "ready"
            ]
        )
