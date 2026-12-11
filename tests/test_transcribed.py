import copy, json, unittest
from unittest.mock import patch
from test_openings import fixture
from test_characters import a, s, EX
import transcribed as t


class Transcriptions(unittest.TestCase):
    def test_scaling(self):
        c = dict(classes=dict(monk=11, rogue=7, warlock=2), attributes=dict(wis=18))
        pools, d = t.stunning_fist(c, monk_bonus=True)
        self.assertEqual((pools["stun_daily"]["max"], d["dc"]), (13, 24))
        self.assertEqual(pools["stun_daily"]["reset"], "day")
        self.assertEqual(pools["stun_round"]["reset"], "round")
        self.assertEqual(
            pools["stun_daily"]["reset_source"],
            pools["stun_round"]["reset_source"],
        )
        c.update(classes=dict(monk=5), attributes=dict(wis=15))
        pools, d = t.stunning_fist(c, monk_bonus=True)
        self.assertEqual((pools["stun_daily"]["max"], d["dc"]), (5, 14))
        c.update(classes=dict(fighter=12), bab=12, attributes=dict(wis=14, dex=13), features=[])
        with self.assertRaises(ValueError):
            t.stunning_fist(c, monk_bonus=False)
        c["features"].append("Improved Unarmed Strike")
        self.assertEqual(t.stunning_fist(c, monk_bonus=False)[0]["stun_daily"]["max"], 3)

    def test_import(self):
        read = lambda n: json.loads((EX / (n + ".json")).read_text())
        c = read("rilvyr")
        c["abilities"]["Iron Heart Focus"] = dict(transcription="Iron Heart Focus")
        r = a.validate(s.compile_sheet([c, read("rilvyr-native")]))
        self.assertTrue(r["ready"], r["errors"])
        self.assertEqual(r["rules"]["Iron Heart Focus"]["effects"], [dict(op="reroll")])
        self.assertEqual(r["transcriptions"][0]["page"], 68)

    def test_declaration_import(self):
        c = json.loads((EX / "arik.json").read_text())
        c["abilities"]["Test"] = dict(
            time="main",
            effects=[
                dict(
                    op="profile",
                    accuracy=20,
                    dice="1d6",
                    declare=dict(transcription="Stunning Fist", monk_bonus=True),
                )
            ],
        )
        c["policy"].append("Test")
        r = a.validate(s.compile_sheet(c))
        self.assertTrue(r["ready"], r["errors"])
        self.assertEqual(r["rules"]["Test"]["effects"][0]["declare"]["dc"], 24)
        self.assertEqual(r["card"]["pools"]["stun_daily"]["max"], 13)
        c["system"] = "pf2"
        before = copy.deepcopy(c)
        with self.assertRaises(ValueError):
            t.expand(c)
        self.assertEqual(c, before)

    def test_immune(self):
        for kind in ("critical", "stun"):
            turn = fixture("monk")
            turn.i = 0
            if kind == "critical":
                turn.d[1].critical_immune = True
            else:
                turn.c[1]["effect_immunities"] = ["stun"]
            with patch.object(
                a.f, "resolve_strike", return_value=dict(damage_dealt=1, hit_chassis=True)
            ), patch.object(turn, "save") as save:
                turn.fire(0, "main", "Monk Ordinary")
            save.assert_not_called()
            self.assertEqual(turn.u[0]["left"]["stun_daily"], 12)
            self.assertIn("immune", [e.get("result") for e in turn.events])
            self.assertFalse(turn.disabled(1))

    def test_drift(self):
        original = t.sources()["Iron Heart Focus"]
        changed = dict(original, page=999)
        with patch.object(t, "registry", return_value=[changed]):
            with self.assertRaisesRegex(ValueError, "changed transcription"):
                t.sources.__wrapped__()


class Discovery(unittest.TestCase):
    def test_local(self):
        import sys, tempfile, zipfile
        from pathlib import Path
        root_dir = str(Path(__file__).resolve().parents[1])
        if root_dir not in sys.path:
            sys.path.insert(0, root_dir)
        from scripts.harvest.find_compilations import scan

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "engine_data.json").write_text(
                json.dumps(
                    [
                        dict(sys="Pathfinder 2e", fam="feat", name="private"),
                        dict(sys="D&D 4e", fam="power", name="private"),
                    ]
                )
            )
            with zipfile.ZipFile(root / "books.zip", "w") as z:
                z.writestr("PF1e/catalog.md", "private")
            rows = list(scan(root))
            self.assertIn({"pf2": 1, "4e": 1}, [x.get("counts") for x in rows])
            self.assertNotIn("private", str(rows))
            self.assertEqual(len(rows), 2)
