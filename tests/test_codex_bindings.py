import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

from test_characters import EX, card, cli
from scripts import prepare_party, rule_sources
import roster


class CodexBindings(unittest.TestCase):
    def test_party_binds_a_named_feature_then_runs_without_the_codex(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            row = next(
                row
                for row in rule_sources.registry()
                if row["fam"] == "spell" and row["name"] == "Cure Light Wounds"
            )
            export = {key: row[key] for key in ("fam", "name", "sys", "book", "page", "full")}
            (root / "codex.json").write_text(json.dumps([export]), encoding="utf8")
            sheet = card("Caster")["sources"][0]
            sheet.update(
                features=["Cure Light Wounds"],
                pools={"slot": {"max": 1}},
                parameters={
                    "Cure Light Wounds": dict(
                        level=1, spell_level=1, concentration=5, cost={"slot": 1}
                    )
                },
            )
            (root / "actor.json").write_text(json.dumps(sheet), encoding="utf8")
            (root / "party.json").write_text(
                json.dumps(
                    dict(
                        references="codex.json",
                        bind_codex=True,
                        characters=[dict(id="caster", sources=["actor.json"])],
                    )
                ),
                encoding="utf8",
            )
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(prepare_party.prepare(root / "party.json", root / "ready"))
            (root / "codex.json").unlink()
            saved = root / "ready/caster.json"
            compiled = json.loads(saved.read_text(encoding="utf8"))
            self.assertEqual(compiled["codex_bindings"][0]["status"], "bound")
            self.assertNotIn(export["full"], saved.read_text(encoding="utf8"))
            caster = cli.load(saved)
            target = card("Target")
            actors = [
                dict(id="Caster", team="a", position=[0, 0, 0], living=True),
                dict(id="Target", team="b", position=[5, 0, 0]),
            ]
            state = roster.start([caster, target], actors, 15, scoped=True)
            state["order"] = [0, 1]
            state["units"][0]["native"]["hp"] = 10
            after, log = roster.step(state, dict(main="Cure Light Wounds"))
            self.assertGreater(after["units"][0]["native"]["hp"], 10)
            self.assertEqual(after["units"][0]["left"]["slot"], 0)
            self.assertTrue(any(e.get("effect") == "heal" for e in log["events"]))

    def test_existing_sheet_definition_is_reported_and_preserved(self):
        raw = card("Fighter")["sources"][0]
        raw["abilities"]["Guard"] = dict(
            template="Wall of Blades", params={"opposed_roll": "1d20+9"}
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "actor.json"
            path.write_text(json.dumps(raw), encoding="utf8")
            before = cli.compile_files([path])
            after = cli.compile_files([path], references="registry", bind_codex=True)
        self.assertEqual(after["rules"], before["rules"])
        self.assertEqual(after["codex_bindings"][0]["status"], "existing rule retained")
        self.assertEqual(after["codex_bindings"][0]["label"], "Guard")

    @unittest.skipUnless(
        os.environ.get("NEW_PATH_CODEX_EXPORT"), "private Windows Codex unavailable"
    )
    def test_windows_export_binds_rilvyrs_existing_focus(self):
        from scripts import characters
        from test_characters import a

        catalog = characters.open_references(Path(os.environ["NEW_PATH_CODEX_EXPORT"]))
        original_path = EX / "rilvyr.json"
        native = EX / "rilvyr-native.json"
        original = characters.compile_files([original_path, native])
        raw = json.loads(original_path.read_text(encoding="utf8"))
        raw["features"] = ["Iron Heart Focus"]
        del raw["abilities"]["Iron Heart Focus"]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rilvyr.json"
            path.write_text(json.dumps(raw), encoding="utf8")
            report = characters.compile_files([path, native], references=catalog, bind_codex=True)
        self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(report["rules"]["Iron Heart Focus"], original["rules"]["Iron Heart Focus"])
        result = next(b for b in report["codex_bindings"] if b["label"] == "Iron Heart Focus")
        self.assertEqual(result["status"], "bound")
        arik = characters.compile_files([EX / "arik.json"])
        actors = [
            dict(id="Arik", team="a", position=[0, 0, 0]),
            dict(id="Rilvyr", team="b", position=[5, 0, 0]),
        ]
        state = roster.start([arik, report], actors, 23, scoped=True)
        state.update(order=[0, 1], tape=[[20, 1], [20, 20]])
        turn = roster.Turn(state)
        turn.bind(0, 1)
        with a.f.using_dice(turn.die):
            self.assertTrue(turn.save(1, "will", 20))
        self.assertEqual(state["cursor"], 2)
        self.assertIn("Iron Heart Focus", turn.u[1]["spent"])

    def test_changed_or_ambiguous_source_is_not_bound(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "actor.json"
            ref = root / "codex.json"
            raw = card("Caster")["sources"][0]
            raw["features"] = ["Ray of Frost"]
            path.write_text(json.dumps(raw), encoding="utf8")
            row = dict(name="Ray of Frost", sys="35", fam="spell", book="SRD 3.5", full="changed")
            for rows, expected in (
                ([row], "missing or changed pinned text"),
                ([row, row], "ambiguous source"),
            ):
                ref.write_text(json.dumps(rows), encoding="utf8")
                report = cli.compile_files([path], references=ref, bind_codex=True)
                self.assertFalse(report["ready"])
                self.assertEqual(report["codex_bindings"][0]["status"], expected)
                self.assertNotIn("Ray of Frost", report["rules"])
