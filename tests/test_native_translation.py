"""Input sheet to first legal turn, per input kind (Milestone 5).

Each case starts from the sheet files under ``examples/characters``, compiles
them with the ordinary compiler, checks the conversion report and readiness,
and plays the translated actor's first turn in the shared roster against the
MM1 hobgoblin control. Where Rust is available, every turn up to and including
that one also runs on the kernel turn with the same dice and must match the
Python reference in events, dice, costs, next state and cursor.

Sequenced as the roadmap asks: native hybrid first.
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import characters, conversion, kernel_bridge as bridge, prepare_party, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

EX = ROOT / "examples" / "characters"
HOB = characters.compile_files([EX / "controls" / "hobgoblin-warrior.json"])
SEEDS = range(8)
ACTORS = [
    dict(id="X", team="a", position=[0, 0, 0]),
    dict(id="H", team="b", position=[5, 0, 0]),
]


def dumps(x):
    return json.dumps(x, sort_keys=True)


def until_first_turn(compiled, seed):
    """Every turn up to the translated actor's first: [(state, plan, next, log)]."""
    state, after, log = conversion.first_turn([compiled, HOB], ACTORS, seed, step=r.step)
    turns = [(state, after, log)]
    while log["actor"] != 0 and after["winner"] is None:
        state = after
        after, log = r.step(copy.deepcopy(state), {})
        turns.append((state, after, log))
    return turns


def taped(state, log):
    s = copy.deepcopy(state)
    s["tape"], s["cursor"] = [list(f) for f in log["dice"]], 0
    return s


class PathChecks:
    """Shared checks; each test case names its sources and expectations."""

    sources = ()
    overlay = layout = None
    systems = ()
    kernel_unsupported = None

    @classmethod
    def overlay_file(cls):
        return None

    @classmethod
    def setUpClass(cls):
        start = perf_counter()
        cls.compiled = characters.compile_files(
            [EX / p for p in cls.sources],
            EX / cls.overlay if cls.overlay else cls.overlay_file(),
            EX / cls.layout if cls.layout else None,
        )
        cls.report = conversion.report(cls.compiled)
        cls.turns = {s: until_first_turn(cls.compiled, s) for s in SEEDS}
        cls.seconds = (perf_counter() - start) / len(SEEDS)

    def test_compiles_ready_from_the_input_sheets(self):
        self.assertTrue(self.compiled["ready"], self.compiled["errors"])
        self.assertEqual(self.report["input_systems"], list(self.systems))
        self.assertEqual(
            [x["file"] for x in self.report["inputs"]], [Path(p).name for p in self.sources]
        )
        self.assertTrue(self.report["executable"])

    def test_conversion_report_accounts_for_every_input_field(self):
        for i, source in enumerate(self.compiled["sources"]):
            listed = {f["field"] for f in self.report["fields"] if f["input"] == i and "stage" not in f}
            self.assertLessEqual(set(conversion.edition_import.normalize(source)), listed)
        dispositions = {f["disposition"] for f in self.report["fields"]}
        self.assertLessEqual(
            dispositions, {"compiled", "record only", "overridden", "unresolved", "unsupported"}
        )
        self.assertEqual(
            self.report["unsupported"],
            [f for f in self.report["fields"] if f["disposition"] == "unsupported"],
        )
        # Every scope exclusion on the sheet is listed as unresolved.
        excluded = [u["item"] for u in self.report["unresolved"] if u["kind"] == "excluded by scope"]
        self.assertEqual(excluded, self.compiled["card"].get("omitted", []))

    def test_first_turn_is_a_legal_declared_action(self):
        reached = 0
        for seed, turns in self.turns.items():
            _, after, log = turns[-1]
            if log["actor"] != 0:
                # Struck down before acting: the opponent won first.
                self.assertEqual(after["winner"], "b", seed)
                continue
            reached += 1
            self.assertFalse(log["skipped"], seed)
            used = {e["ability"] for e in log["events"] if "ability" in e}
            self.assertTrue(used & set(self.compiled["rules"]), (seed, used))
        self.assertGreaterEqual(reached, len(SEEDS) - 2)
        self.assertLess(self.seconds, 30)

    @unittest.skipUnless(NATIVE, "Rust unavailable")
    def test_kernel_takes_the_same_first_turn(self):
        exe = kernel()
        for seed, turns in self.turns.items():
            for state, after, log in turns:
                s = taped(state, log)
                reference = r.step(copy.deepcopy(s), {})
                with bridge.native(exe, "replay"):
                    if self.kernel_unsupported:
                        # Outside the kernel's slice: refused by name, never a fallback.
                        with self.assertRaises(bridge.Unsupported) as ctx:
                            bridge.turn(copy.deepcopy(s), {})
                        self.assertIn(self.kernel_unsupported, str(ctx.exception))
                        continue
                    native = bridge.turn(copy.deepcopy(s), {})
                self.assertEqual(dumps(native), dumps(reference), seed)
                self.assertEqual(native[0]["cursor"], len(s["tape"]), seed)


class NativeHybrid(PathChecks, unittest.TestCase):
    """Rilvyr: the dated 3.5 sheet merged with his native GURPS supplement."""

    sources = ("rilvyr.json", "rilvyr-native.json")
    systems = ("35", "gurps4")

    def test_native_values_stay_native(self):
        card = self.compiled["card"]
        self.assertEqual(card["system"], "hybrid")
        self.assertEqual(card["native_hp"], 20)
        self.assertEqual(card["native_skills"], {"Broadsword": 23})
        native = [f for f in self.report["fields"] if f["input"] == 1]
        self.assertEqual({f["disposition"] for f in native}, {"compiled"})
        # The GURPS skill has only an inverse band in d20 terms; it stays a
        # listed candidate, never a converted total.
        self.assertIn(
            dict(kind="inverse range", item="native_skill_totals", detail={"Broadsword": [33, None]}),
            self.report["unresolved"],
        )



class Dnd35Monster(PathChecks, unittest.TestCase):
    """The MM1 hobgoblin warrior, with SHA-256 receipts of its stat block."""

    sources = ("controls/hobgoblin-warrior.json",)
    systems = ("35",)

    def test_scope_exclusions_and_dodge_stay_unresolved(self):
        kinds = {(u["kind"], u["item"]) for u in self.report["unresolved"]}
        self.assertIn(("excluded by scope", "Javelin +2 ranged (1d6+1)"), kinds)
        self.assertTrue(any(k == "review note" and "Dodge unresolved" in i for k, i in kinds))
        self.assertEqual(self.report["unsupported"], [])


class Dnd35Animal(PathChecks, unittest.TestCase):
    """The MM1 dire rat, with its disease and scent kept in declared scope."""

    sources = ("controls/dire-rat.json",)
    systems = ("35",)


class Dnd35Caster(PathChecks, unittest.TestCase):
    """The constructed 1st-level evoker control and its SRD spell castings."""

    sources = ("controls/evoker.json",)
    systems = ("35",)

    def test_castings_compile_from_the_sheet(self):
        self.assertTrue(self.compiled["castings"])


class Dnd35Character(PathChecks, unittest.TestCase):
    """Arik's dated level-20 3.5 sheet."""

    sources = ("arik.json",)
    systems = ("35",)

    def test_monk_progression_is_compiled(self):
        self.assertEqual(self.compiled["card"]["classes"], {"monk": 11, "rogue": 7, "warlock": 2})
        self.assertIn("monk_progression", self.compiled)



class Gurps4Native(unittest.TestCase):
    """Rilvyr's native GURPS 4e sheet on its own: refused until reviewed."""

    @classmethod
    def setUpClass(cls):
        cls.compiled = characters.compile_files([EX / "rilvyr-native.json"])
        cls.report = conversion.report(cls.compiled)

    def test_report_lists_every_missing_fused_value(self):
        self.assertFalse(self.report["ready"])
        blocking = {u["item"] for u in self.report["unresolved"] if u["kind"] == "blocking"}
        for key in ("hp", "max_hp", "ac", "dr", "initiative", "bab"):
            self.assertIn("missing fused " + key, blocking)
        self.assertIn("supply a reviewed fused overlay for this edition", blocking)
        self.assertIn("no executable main action", blocking)
        awaiting = {f["field"] for f in self.report["fields"] if f["disposition"] == "unresolved"}
        self.assertEqual(awaiting, {"hp", "repeat"})
        # GURPS attributes give d20 candidate ranges only, never totals.
        ranges = {u["item"]: u["detail"] for u in self.report["unresolved"] if u["kind"] == "inverse range"}
        self.assertEqual(ranges["dex"], [24, 25])
        self.assertNotIn("bab", self.compiled["card"])

    def test_roster_refuses_the_unreviewed_sheet(self):
        with self.assertRaisesRegex(ValueError, "unresolved sheet"):
            conversion.first_turn([self.compiled, HOB], ACTORS, step=r.step)
        with self.assertRaises(ValueError):
            r.start([self.compiled, HOB], ACTORS, 0, scoped=True)


# Test-only fused values: they exercise the path once a reviewer supplies the
# fused layer. They are not a conversion of Rilvyr's GURPS numbers and settle
# no ruling; the open question is in GM_RULINGS_REQUIRED.md.
TEST_ONLY_FUSED = dict(
    reviewed=True,
    scope="Test-only fused values. Not a conversion and not a ruling.",
    hp=40, max_hp=40, ac=15, touch=11, dr=0, sr=0, initiative=2, bab=5,
    saves=dict(fort=4, ref=4, will=4),
    abilities=dict(Broadsword=dict(time="main", effects=[dict(
        op="profile", accuracy=8, dice="1d8", bonus=3, critical=19, power_category="one_hand",
    )])),
)


class Gurps4WithFusedOverlay(PathChecks, unittest.TestCase):
    """The same GURPS sheet with a test-only reviewed fused overlay."""

    sources = ("rilvyr-native.json",)
    systems = ("gurps4",)

    @classmethod
    def overlay_file(cls):
        cls.folder = tempfile.TemporaryDirectory()
        path = Path(cls.folder.name) / "fused.json"
        path.write_text(json.dumps(TEST_ONLY_FUSED), encoding="utf8")
        return path

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_native_values_are_kept_beside_the_fused_layer(self):
        card = self.compiled["card"]
        self.assertEqual(card["system"], "gurps4")
        self.assertEqual((card["hp"], card["native_hp"]), (40, 20))
        fields = {f["field"]: f for f in self.report["fields"]}
        self.assertEqual(fields["hp"]["disposition"], "overridden")
        # Nothing in the overlay maps the GURPS Rapid Strike repeat.
        self.assertEqual(fields["repeat"]["disposition"], "unresolved")


class Dnd5eSynthetic(PathChecks, unittest.TestCase):
    """The synthetic 5e export, layout and reviewed overlay. No real 5e sheet exists."""

    sources = ("foreign/source.json",)
    overlay = "foreign/overlay.json"
    layout = "foreign/layout.json"
    systems = ("5e",)
    kernel_unsupported = None

    def test_fields_outside_the_layout_are_unsupported(self):
        self.assertIn(
            dict(input=0, stage="export", field="edition", disposition="unsupported", detail="not read by the layout"),
            self.report["unsupported"],
        )


class Pf1Bestiary(PathChecks, unittest.TestCase):
    """The Pathfinder 1e Bestiary hobgoblin: an Open Game Content stat block."""

    sources = ("editions/pf1-hobgoblin.json",)
    overlay = "editions/pf1-hobgoblin.overlay.json"
    layout = "editions/pf1-statblock.layout.json"
    systems = ("pf1",)

    def test_totals_are_carried_unchanged(self):
        card = self.compiled["card"]
        self.assertEqual(
            [card[k] for k in ("hp", "ac", "touch", "initiative", "bab")], [17, 16, 12, 2, 1]
        )
        self.assertEqual(card["saves"], dict(fort=5, ref=2, will=1))

    def test_combat_maneuvers_and_skills_are_unsupported(self):
        unread = {f["field"] for f in self.report["unsupported"] if f.get("stage") == "export"}
        self.assertLessEqual({"cmb", "cmd", "skills", "feats", "ranged"}, unread)


class Dnd5eSrd(PathChecks, unittest.TestCase):
    """The D&D 5e SRD 5.1 hobgoblin, as the public 5e SRD API exports it."""

    sources = ("editions/srd51-hobgoblin.json",)
    overlay = "editions/srd51-hobgoblin.overlay.json"
    layout = "editions/srd51-creature.layout.json"
    systems = ("5e",)

    def test_totals_are_rebuilt_not_copied(self):
        card = self.compiled["card"]
        self.assertEqual([card[k] for k in ("hp", "ac", "touch", "bab")], [11, 18, 11, 1])
        accuracy = card["abilities"]["Longsword"]["effects"][0]["accuracy"]
        self.assertEqual(accuracy, 2)  # 3.5 BAB + Str; the export's +3 includes 5e proficiency
        self.assertEqual(self.compiled["suggestions"]["source.proficiency"], 2)

    def test_martial_advantage_is_unresolved(self):
        self.assertIn("Martial Advantage", json.dumps(self.report["unresolved"]))
        unread = {f["field"] for f in self.report["unsupported"] if f.get("stage") == "export"}
        self.assertLessEqual({"actions", "special_abilities", "senses"}, unread)


class Pf2Foundry(PathChecks, unittest.TestCase):
    """The Pathfinder 2e hobgoblin soldier, as the Foundry pf2e system pack stores it."""

    sources = ("editions/pf2-hobgoblin-soldier.json",)
    overlay = "editions/pf2-hobgoblin-soldier.overlay.json"
    layout = "editions/pf2-foundry-npc.layout.json"
    systems = ("pf2",)

    def test_level_based_totals_are_rebuilt_not_copied(self):
        card, suggestions = self.compiled["card"], self.compiled["suggestions"]
        self.assertEqual([card[k] for k in ("hp", "ac", "touch", "bab")], [10, 20, 13, 1])
        self.assertEqual(card["saves"], dict(fort=2, ref=3, will=2))
        self.assertEqual(card["abilities"]["Longsword"]["effects"][0]["accuracy"], 4)
        self.assertEqual(suggestions["source.level"], 1)

    def test_reactions_and_three_action_features_are_unresolved(self):
        unresolved = json.dumps(self.report["unresolved"])
        for name in ("Formation", "Reactive Strike", "Shield Block"):
            self.assertIn(name, unresolved)
        unread = {f["field"] for f in self.report["unsupported"] if f.get("stage") == "export"}
        self.assertIn("items", unread)



class PreparedParty(unittest.TestCase):
    """The party manifest to a readiness index, conversion reports and a turn."""

    def test_index_carries_the_conversion_report_and_cards_play(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "ready"
            self.assertTrue(prepare_party.prepare(EX / "party.json", out))
            index = json.loads((out / "index.json").read_text(encoding="utf8"))
            self.assertEqual([x["id"] for x in index], ["arik", "rilvyr"])
            for record in index:
                self.assertTrue(record["ready"])
                report = json.loads(
                    (out / (record["id"] + ".conversion.json")).read_text(encoding="utf8")
                )
                self.assertEqual(record["unresolved"], len(report["unresolved"]))
                self.assertEqual(record["unsupported"], [f["field"] for f in report["unsupported"]])
                self.assertEqual(
                    [u["item"] for u in report["unresolved"] if u["kind"] == "excluded by scope"],
                    record["excluded"],
                )
            # The prepared cards reload and take a first turn.
            cards = [characters.load(out / (x["id"] + ".json")) for x in index]
            _, after, log = conversion.first_turn(
                cards, [dict(ACTORS[0]), dict(ACTORS[1], id="R")], 0, step=r.step
            )
            self.assertFalse(log["skipped"])
            self.assertTrue(
                {e["ability"] for e in log["events"] if "ability" in e}
                & set(cards[log["actor"]]["rules"])
            )


if __name__ == "__main__":
    unittest.main()
