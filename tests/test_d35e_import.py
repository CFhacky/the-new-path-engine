"""The vendored D35E packs and their deterministic conversion to engine rules."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]

import characters  # noqa: E402
import combat_spells  # noqa: E402
import abilities as a  # noqa: E402
import d35e_import as d  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def refusal(step, state, plan):
    """The refusal reason and whether the state was left untouched."""
    before, cursor = dumps(state), state.get("cursor")
    try:
        step(state, plan)
    except ValueError as exc:
        reason = str(exc)
    else:
        reason = None
    return reason, dumps(state) == before and state.get("cursor") == cursor


class Vendor(unittest.TestCase):
    def test_every_pack_matches_the_pinned_upstream(self):
        meta = d.upstream()
        self.assertEqual(meta["commit"], "a8012b8fd4fb899114a1c4be57fcc764ce1c44fa")
        self.assertTrue((d.VENDOR / "UPSTREAM-README.md").is_file())
        self.assertTrue((d.ROOT / "vendor" / "d35e" / "OGL.txt").is_file())
        for name in meta["packs"]:
            rows = d.pack(name.removesuffix(".db"))
            self.assertIsInstance(rows, tuple, name)
        self.assertEqual(len(d.pack("spells")), 674)
        self.assertEqual(len(d.pack("bestiary")), 645)
        for path in d.PACKS.iterdir():
            self.assertLess(path.stat().st_size, 50 * 1024 * 1024, path.name)

    def test_vendor_build_reassembles_foundry_documents(self):
        """d35e_vendor turns one-file-per-document packs into NeDB lines:
        embedded items inline (ids keyed under another actor resolved),
        system renamed data, folders dropped."""
        import tempfile
        import d35e_vendor

        docs = {
            "A_1.json": {"_id": "a1", "_key": "!actors!a1", "name": "A", "items": ["i1"], "system": {"x": 1}},
            "B_2.json": {"_id": "b2", "_key": "!actors!b2", "name": "B", "items": ["i1"], "system": {}},
            "Bite_3.json": {"_id": "i1", "_key": "!actors.items!a1.i1", "name": "Bite", "system": {"y": 2}},
            "F_4.json": {"_id": "f", "_key": "!folders!f", "name": "Folder"},
        }
        with tempfile.TemporaryDirectory() as folder:
            for name, doc in docs.items():
                (Path(folder) / name).write_text(json.dumps(doc), encoding="utf8")
            data, folders, shared = d35e_vendor.assemble(Path(folder))
        rows = [json.loads(line) for line in data.decode().splitlines()]
        self.assertEqual((folders, shared), (1, 1))
        self.assertEqual([r["name"] for r in rows], ["A", "B"])
        bite = {"_id": "i1", "_key": "!actors.items!a1.i1", "name": "Bite", "data": {"y": 2}}
        self.assertEqual(rows[0], {"_id": "a1", "_key": "!actors!a1", "name": "A", "items": [bite], "data": {"x": 1}})
        self.assertEqual(rows[1]["items"], [bite])


class Formulas(unittest.TestCase):
    def test_d35e_roll_syntax(self):
        env = d.environment(12)
        cases = {
            "(min(10, @cl))d6": "10d6",
            "4d8+min(20,@cl)": "4d8+12",
            "(@cl*2)d6": "24d6",
            "1d8+(min(@cl, 5))*@critMult": "1d8+5",
            "(min(5,floor(@cl/2)))d8": "5d8",
            "10*(min(15, @cl))": 120,
            "min(15,(@cl))d6": "12d6",
            "1d4+1": "1d4+1",
            "max(3,(@cl))": 12,
            "-2": -2,
        }
        for text, expected in cases.items():
            self.assertEqual(d.evaluate(text, env), expected, text)

    def test_refusals(self):
        env = d.environment(5)
        with self.assertRaises(d.Unsupported) as ctx:
            d.evaluate("1d6+@abilities.str.mod", env)
        self.assertEqual(ctx.exception.tag, "formula variable @abilities.str.mod")
        with self.assertRaises(d.Unsupported):
            d.evaluate("1d6+1d8", env)
        for bad in ("1d6*1d6", "2d", "min(1", "foo(2)"):
            with self.assertRaises(d.FormulaError, msg=bad):
                d.evaluate(bad, env)


class Conversion(unittest.TestCase):
    def test_fireball_is_a_burst_at_range(self):
        rule, receipt = d.compile_spell(
            "Fireball", 12, spell_level=3, concentration=15, cost={"slot1": 1}, dc=16
        )
        self.assertEqual(
            rule["effects"],
            [dict(op="energy", value="10d6", kind="fire", target="other", sr=True, cl=12,
                  save="ref", dc=16, half=True, radius=20, center="other", max_range=880)],
        )
        self.assertEqual(rule["time"], "main")
        self.assertTrue(rule["verbal"])
        self.assertEqual(receipt["source"], "vendor/d35e-community/packs/spells.db@a8012b8fd4fb")

    def test_agrees_with_the_existing_adapters(self):
        """Where an SRD adapter already exists the D35E conversion matches its
        effect, so the two sources cross-check each other."""
        for name in ("Cure Light Wounds", "Cure Serious Wounds", "Burning Hands",
                     "Cone of Cold", "Ray of Frost"):
            for level in (3, 9, 17):
                params = dict(level=level, spell_level=1, concentration=4, cost={"slot1": 1})
                if name in combat_spells.CONES:
                    params["dc"] = 15
                if name in combat_spells.RAYS:
                    params["attack"] = 5
                ours, _ = d.compile_spell(name, **params)
                theirs, _ = combat_spells.compile_spell(name, **params)
                a, b = ours["effects"][0], theirs["effects"][0]
                for key in ("op", "value", "kind", "cone", "save", "dc", "half", "sr", "cl",
                            "dice", "damage_kind", "max_range", "ray_cl", "touch", "ranged"):
                    self.assertEqual(a.get(key), b.get(key), (name, level, key))

    def test_every_entry_converts_or_names_its_gap(self):
        results = d.convert_spells()
        self.assertEqual(len(results), 674)
        converted = [x for x in results if x["status"] == "converted"]
        self.assertGreaterEqual(len(converted), 18)
        for x in results:
            if x["status"] != "converted":
                self.assertTrue(x["tag"], x["name"])

    def test_refuses_unrecorded_scaling(self):
        with self.assertRaises(ValueError):
            d.compile_spell("Scorching Ray", 7, spell_level=2, concentration=4,
                            cost={"slot1": 1}, attack=3)


def duel(sheet, seed):
    report = characters.compile_files([sheet])
    assert report["ready"], report["errors"]
    hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
    state = r.start(
        [report, hob],
        [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, living=True),
         dict(id="Hob", team="b", position=[10, 0, 0], speed=30, standard=["Longsword"],
              flat_footed=True,
              dodge_override=dict(value=0, label="spell fixture: target has no Dodge"))],
        seed, scoped=True,
    )
    state["order"] = [0, 1]
    for u in state["units"]:
        u["native"]["hp"] = 60
    state["units"][0]["native"]["hp"] = 6
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted spell compiles on a sheet and its first turn is the same
    on the Python reference and the kernel."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def converted(self, kind):
        for pack_name, convert in sorted(d.CONVERTERS.items()):
            if pack_name in ("bestiary", "conditions"):
                continue
            for item in convert():
                if item["status"] == "converted" and item.get("kind") == kind:
                    yield pack_name, item

    @staticmethod
    def scores(item):
        """Whether the entry changes an ability score: the hand control
        sheets carry no base scores, so both engines refuse it
        (tests/test_ability_scores.py plays them on bestiary cards)."""
        return any(e.get("stat") in a.MODS and e["stat"].removesuffix("_set") in a.ABILITIES
                   for e in item["rule"]["effects"])

    def same_turn(self, state, plan):
        _, live = r.step(copy.deepcopy(state), plan)
        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
        a, la = r.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            b, lb = bridge.turn(copy.deepcopy(state), plan)
        self.assertEqual(dumps(la), dumps(lb))
        self.assertEqual(dumps(a), dumps(b))
        return la

    def test_converted_spells_match_on_the_kernel(self):
        """The evoker casts each converted spell-type record at the hobgoblin."""
        base = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
        tmp = ROOT / "tests" / "_d35e_sheet.json"
        count = 0
        try:
            for pack_name, item in self.converted("spell"):
                label = "D35E " + item["name"]
                sheet = copy.deepcopy(base)
                sheet["abilities"][label] = {"d35e": item["name"], "pack": pack_name,
                                             "params": item["params"]}
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                if self.scores(item):
                    with self.subTest(pack=pack_name, spell=item["name"]):
                        state = duel(tmp, 0)
                        state["tape"], state["cursor"] = [], 0
                        ref = refusal(r.step, copy.deepcopy(state), {"main": label})
                        with bridge.native(self.exe, "replay"):
                            kern = refusal(bridge.turn, copy.deepcopy(state), {"main": label})
                        self.assertEqual(ref, ("missing base score", True))
                        self.assertEqual(kern, ref)
                    continue
                if any(e["op"] == "summon" for e in item["rule"]["effects"]):
                    # The duel declares no creature: both engines refuse the
                    # casting (tests/test_summon_converters.py fights them).
                    with self.subTest(pack=pack_name, spell=item["name"]):
                        state = duel(tmp, 0)
                        state["tape"], state["cursor"] = [], 0
                        ref = refusal(r.step, copy.deepcopy(state), {"main": label})
                        with bridge.native(self.exe, "replay"):
                            kern = refusal(bridge.turn, copy.deepcopy(state), {"main": label})
                        self.assertEqual(ref, ("no declared creature to summon", True))
                        self.assertEqual(kern, ref)
                    continue
                for seed in range(3):
                    with self.subTest(pack=pack_name, spell=item["name"], seed=seed):
                        log = self.same_turn(duel(tmp, seed), {"main": label})
                        self.assertTrue(any(e.get("ability") == label for e in log["events"]))
                count += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(count, 20)

    def test_modifiers_match_on_the_kernel(self):
        """Each converted feat, buff, item or class feature is held by both
        units: its modifiers bear on the hobgoblin's attack and the evoker's
        defense."""
        sheets = [json.loads((CONTROLS / n).read_text(encoding="utf8"))
                  for n in ("evoker.json", "hobgoblin-warrior.json")]
        tmp = [ROOT / "tests" / f"_d35e_unit{k}.json" for k in range(2)]
        count = 0
        try:
            for pack_name, item in self.converted("modifier"):
                for sheet, path in zip(sheets, tmp):
                    sheet = copy.deepcopy(sheet)
                    sheet["abilities"]["D35E " + item["name"]] = {
                        "d35e": item["name"], "pack": pack_name, "params": item["params"]}
                    path.write_text(json.dumps(sheet), encoding="utf8")
                reports = [characters.compile_files([p]) for p in tmp]
                for report in reports:
                    self.assertTrue(report["ready"], report["errors"])
                if self.scores(item):
                    # An initial rule applies at start, which only the reference
                    # runs (the kernel takes started states): refused there.
                    with self.subTest(pack=pack_name, entry=item["name"]),                             self.assertRaisesRegex(ValueError, "missing base score"):
                        a.unit(reports[0])
                    continue
                for seed in range(3):
                    with self.subTest(pack=pack_name, entry=item["name"], seed=seed):
                        state = r.start(
                            copy.deepcopy(reports),
                            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30,
                                  living=True,
                                  dodge_override=dict(value=0, label="fixture: no Dodge")),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"])],
                            seed, scoped=True,
                        )
                        state["order"] = [1, 0]
                        for u in state["units"]:
                            u["native"]["hp"] = 60
                            groups = {m["group"] for m in u["mods"]}
                            self.assertTrue(any(g.startswith("d35e.") for g in groups))
                        self.same_turn(state, {})
                count += 1
        finally:
            for p in tmp:
                p.unlink(missing_ok=True)
        self.assertGreaterEqual(count, 50)

    def test_attacks_and_weapons_match_on_the_kernel(self):
        """The hobgoblin swings each converted weapon or natural attack, with
        fixture attack +5 and damage +2, at the evoker."""
        base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        evoker = characters.compile_files([CONTROLS / "evoker.json"])
        tmp = ROOT / "tests" / "_d35e_wielder.json"
        count = 0
        try:
            for pack_name, item in self.converted("attack"):
                label = "D35E " + item["name"]
                sheet = copy.deepcopy(base)
                sheet["abilities"][label] = {"d35e": item["name"], "pack": pack_name,
                                             "params": item["params"]}
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], report["errors"])
                for seed in range(3):
                    with self.subTest(pack=pack_name, attack=item["name"], seed=seed):
                        state = r.start(
                            [copy.deepcopy(evoker), copy.deepcopy(report)],
                            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30,
                                  living=True),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"])],
                            seed, scoped=True,
                        )
                        state["order"] = [1, 0]
                        for u in state["units"]:
                            u["native"]["hp"] = 60
                        log = self.same_turn(state, {"main": label})
                        self.assertTrue(any(e.get("ability") == label for e in log["events"]))
                count += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(count, 50)


class Report(unittest.TestCase):
    def test_import_report_matches_the_converter(self):
        text = (ROOT / "migration" / "D35E_IMPORT.md").read_text(encoding="utf8")
        start = text.index("<!-- generated: python scripts/d35e_import.py --markdown -->")
        body = text[text.index("\n", start) + 1:text.index("<!-- end generated -->")]
        expected = d.markdown({name: f() for name, f in sorted(d.CONVERTERS.items())})
        self.assertEqual(body.rstrip("\n"), expected)


class TemplatedSummons(unittest.TestCase):
    def test_celestial_animal_takes_the_base_creatures_attacks(self):
        """The summon pack lists a celestial animal with its template items
        only: the attacks are the base creature's, the DR formula is worked
        out at its Hit Dice, and Smite Evil adds its Hit Dice against evil."""
        card, _ = d.creature_card("Celestial Bear, Black", defense=10, pack_name="summon")
        base, _ = d.creature_card("Bear, Black", defense=10)
        self.assertEqual(card["abilities"]["Bite"], base["abilities"]["Bite"])
        self.assertIn("Full Attack", card["abilities"])
        smite = card["abilities"]["Smite Evil"]
        self.assertEqual(smite["cost"], {"Smite Evil": 1})
        self.assertEqual(smite["effects"][0]["aligned_dice"], [dict(alignments=["evil"], value="3d1")])
        self.assertEqual(card["pools"]["Smite Evil"], {"max": 1, "reset": "day"})
        big, _ = d.creature_card("Celestial Elephant", defense=10, pack_name="summon")
        self.assertEqual((big["dr"], big["dr_bypass"]), (5, "magic"))
        self.assertEqual([d.ternary(f"({n} < 4 ? 0 : ({n} < 12 ? 5 : 10))") for n in (3, 8, 14)], [0, 5, 10])


class RecordsWithoutAttacks(unittest.TestCase):
    def test_ghoul_attacks_come_from_the_rsrd_and_paralyse(self):
        """The pack's Ghoul has no attack items: the bite and two claws are
        the PCGen RSRD's NATURALATTACKS, and each carries the Paralysis
        feat's Fortitude save (10 + half Hit Dice + Charisma: ghoul 12,
        ghast 15) for 1d4+1 rounds (3, the average)."""
        card, _ = d.creature_card("Ghoul", defense=10)
        bite = card["abilities"]["Bite"]["effects"][0]
        self.assertEqual((bite["accuracy"], bite["dice"], bite["bonus"]), (2, "1d6", 1))
        self.assertEqual(card["abilities"]["Claw"]["effects"][0]["dice"], "1d3")
        self.assertEqual(len(card["abilities"]["Full Attack"]["effects"]), 2)
        rider = dict(op="mod", target="other", stat="skip", value=1, turns=3, save="fort", dc=12,
                     condition="ghoul_paralysis")
        self.assertEqual(bite["on_hit"], [rider])
        ghast, _ = d.creature_card("Ghast", defense=10)
        ghast_rider = ghast["abilities"]["Bite"]["effects"][0]["on_hit"]
        self.assertEqual([dict(x, condition="ghoul_paralysis") for x in ghast_rider], [dict(rider, dc=15)])
        # "Elves have immunity to this paralysis": the rider's condition is
        # what an elf card's effect_immunities blocks (abilities.Turn.effect).
        self.assertEqual(bite["on_hit"][0]["condition"], "ghoul_paralysis")


class IncorporealTouch(unittest.TestCase):
    def test_wraith_touch_drains_constitution(self):
        """Monster Manual wraith: incorporeal touch +5 melee (1d4 plus 1d6
        Constitution drain, Fortitude DC 14), against touch AC, and 5
        temporary hit points for the wraith on each such hit."""
        card, _ = d.creature_card("Wraith", defense=10)
        for label in ("Incorporeal Touch", "Full Attack"):
            e = card["abilities"][label]["effects"][0]
            self.assertEqual((e["accuracy"], e["dice"], e["touch"]), (5, "1d4", True))
            self.assertEqual(e["on_hit"], [
                dict(op="ability_damage", target="other", ability="con", value="1d6", drain=True,
                     save="fort", dc=14, living=True),
                dict(op="mod", target="self", stat="temp_hp", value=5, turns=600,
                     group="d35e.constitution drain")])
        dread, _ = d.creature_card("Dread Wraith", defense=10)
        self.assertEqual(dread["abilities"]["Incorporeal Touch"]["effects"][0]["on_hit"][0]["dc"], 25)


class Modifiers(unittest.TestCase):
    def test_feat_changes_become_encounter_modifiers(self):
        rule, receipt = d.compile_modifier("feats", "Epic Reflexes")
        self.assertEqual(rule, dict(time="initial", effects=[
            dict(op="mod", stat="ref", value=4, group="d35e.epic reflexes.ref",
                 until="encounter")]))
        self.assertEqual(receipt["activation"], "passive")

    def test_buff_formulas_read_the_caster_level(self):
        rule, _ = d.compile_modifier("commonbuffs", "Barkskin", level=12)
        self.assertEqual(rule["effects"][0]["value"], 5)
        rule, _ = d.compile_modifier("commonbuffs", "Shield of Faith", level=12)
        self.assertEqual(rule["effects"][0]["value"], 4)

    def test_gaps_are_named(self):
        with self.assertRaises(d.Unsupported) as ctx:
            d.compile_modifier("feats", "Improved Initiative")
        self.assertEqual(ctx.exception.tag, "initiative modifier")
        with self.assertRaises(d.Unsupported) as ctx:
            d.compile_modifier("feats", "Cleave")
        self.assertEqual(ctx.exception.tag, d.PROSE)
        with self.assertRaises(d.Unsupported) as ctx:
            d.compile_modifier("feats", "Power Attack")
        self.assertEqual((ctx.exception.tag, ctx.exception.detail),
                         ("PCGen variable bonus", "PowerAttackMax"))

    def test_pcgen_bonus_fills_a_buff_d35e_lacks(self):
        """Foresight's D35E record links a common buff that does not exist;
        PCGen's TEMPBONUS gives +2 insight to Reflex and AC."""
        rule, receipt = d.compile_spell("Foresight", 17, spell_level=9, concentration=20,
                                        cost={"slot9": 1})
        self.assertEqual([(e["stat"], e["value"], e["turns"]) for e in rule["effects"]],
                         [("ref", 2, 1700), ("ac", 2, 1700)])
        self.assertEqual(receipt["pcgen"], "vendor/pcgen-rsrd (spells)@63468e8795d5")

    def test_pcgen_lst_merges_mod_lines(self):
        import pcgen_lst

        merged = pcgen_lst.parse([
            "SOURCELONG:x	SOURCESHORT:y",
            "Bless	TYPE:Divine	DESC:short",
            "Bless.MOD	TEMPBONUS:ANYPC|COMBAT|TOHIT|1|TYPE=Morale",
            "Bless.COPY=Bless II	DESC:copy",
            "Gone	TYPE:x",
            "Gone.FORGET",
        ])
        self.assertEqual(merged["Bless"], [("TYPE", "Divine"), ("DESC", "short"),
                                           ("TEMPBONUS", "ANYPC|COMBAT|TOHIT|1|TYPE=Morale")])
        self.assertEqual(merged["Bless II"][-1], ("DESC", "copy"))
        self.assertNotIn("Gone", merged)
        self.assertEqual(pcgen_lst.spell_changes("Bless"), [["1", "attack", "attack", "morale"]])
        self.assertEqual(pcgen_lst.spell_changes("Bull's Strength"),
                         [["4", "ability", "str", "enhancement"]])

    def test_arcanum_vendor_is_pinned(self):
        import hashlib

        meta = json.loads((d.ARCANUM / "UPSTREAM.json").read_text(encoding="utf8"))
        self.assertEqual(meta["commit"], "5bdf50cf8ed979b607985bc208f0a424c88170d7")
        for rel, digest in meta["files"].items():
            self.assertEqual(hashlib.sha256((d.ARCANUM / rel).read_bytes()).hexdigest(), digest, rel)
        self.assertEqual(len(d.arcanum_conditions()), 38)
        try:
            import arcanum_vendor
            derived = arcanum_vendor.conditions(d.ARCANUM / "condition")
        except ImportError:  # PyYAML is not a repository dependency
            return
        self.assertEqual(json.loads(json.dumps(derived)), d.arcanum_conditions())

    def test_arcanum_values_must_match_the_srd_text(self):
        """Arcanum codes Sickened as -2 AC; the SRD gives -2 on attacks, damage,
        saves and checks. The cross-check refuses it."""
        with self.assertRaises(d.Unsupported) as ctx:
            d.compile_condition("Sickened")
        self.assertEqual((ctx.exception.tag, ctx.exception.detail),
                         ("source: arcanum disagrees with SRD text", "combat.ac -2"))
        with self.assertRaises(d.Unsupported) as ctx:
            d.compile_condition("Shaken")
        # Shaken's skill and check penalties are engine stats now; its arcanum
        # record also lowers every ability score, which the engine does not model.
        self.assertEqual(ctx.exception.tag, "ability score modifier")
        tags = {r["name"]: r.get("tag") for r in d.convert_conditions()}
        self.assertEqual(tags["Blinded"], "loses Dexterity bonus to AC")
        self.assertEqual(sum(t is None for t in tags.values()), 12)

    def test_dazed_is_no_actions_with_defenses_kept(self):
        """arcanum sets "no actions" for Dazed, Petrified and Unconscious
        alike; only Dazed's journal says "no penalty to AC", so only it maps
        to the engine's dazed modifier."""
        rule, _ = d.compile_condition("Dazed")
        self.assertEqual(rule["effects"], [dict(op="mod", stat="dazed", value=1,
                                                group="arcanum.dazed.dazed", until="encounter")])
        for name in ("Petrified", "Unconscious"):
            with self.assertRaises(d.Unsupported) as ctx:
                d.compile_condition(name)
            self.assertEqual(ctx.exception.tag, "action restriction")

    def test_condition_names_bind_to_engine_state(self):
        scripts = "".join((ROOT / "scripts" / n).read_text(encoding="utf8")
                          for n in ("roster.py", "abilities.py"))
        kernel_src = (ROOT / "native" / "src" / "turn.rs").read_text(encoding="utf8")
        results = d.convert_conditions()
        self.assertEqual(len(results), 38)
        for x in results:
            if x["status"] == "converted" and x["rule"] is None:
                state = x["receipt"]["engine_state"]
                self.assertIn('"' + state + '"', scripts, x["name"])
                self.assertIn('"' + state + '"', kernel_src, x["name"])



class Bestiary(unittest.TestCase):
    def test_creature_report_compiles_like_a_sheet(self):
        report = d.creature_report("Owlbear", defense=10, reviewed=True)
        self.assertTrue(report["ready"], report["errors"])
        self.assertIn("Full Attack", report["card"]["abilities"])
        with self.assertRaises(KeyError):
            d.creature_report("No Such Creature", defense=10)

    def test_size_scaled_damage_follows_d35e(self):
        self.assertEqual([d.size_die(1, 8, o) for o in range(-4, 5)],
                         ["1d2", "1d3", "1d4", "1d6", "1d8", "2d6", "3d6", "4d6", "6d6"])
        self.assertEqual(d.size_natural_die(2, 2), "2d6")
        env = d.environment(1, extra={"size": 1})
        self.assertEqual(d.evaluate("sizeRoll(1, 10, @size, @critMult)", env), "2d8")

    def test_card_takes_totals_and_attacks_from_the_record(self):
        card, _ = d.creature_card("Owlbear", defense=10)
        self.assertFalse(card["reviewed"])
        self.assertEqual(card["defense"], 10)
        full = card["abilities"]["Full Attack"]
        self.assertTrue(full["full_round"])
        self.assertEqual([e["offsets"] for e in full["effects"]], [[0, 0], [0]])
        self.assertEqual(card["attributes"], dict(cha=10, con=21, dex=12, int=2, str=21, wis=12))
        self.assertEqual(card["hd"], 5)
        zombie, _ = d.creature_card("Human Commoner Zombie", defense=10)
        self.assertNotIn("con", zombie["attributes"])  # nonability, not 0
        self.assertIn("no Con score (nonability)", zombie["omitted"])
        devil, gaps = d.creature_card("Barbed Devil", defense=10)
        self.assertEqual(devil["resistance"], {"fire": "immune", "acid": 10, "cold": 10})
        # DR-bypass ruling (2026-12-09): one DR entry with a known label is kept.
        self.assertEqual((devil["dr"], devil["dr_bypass"]), (10, "good"))
        self.assertNotIn("damage reduction", gaps)
        with self.assertRaises(ValueError):
            d.creature_card("Owlbear", defense=None)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class BestiaryParity(unittest.TestCase):
    """Every converted creature's first attack, and its full attack, against
    the control hobgoblin: identical on the Python reference and the kernel.
    The hybrid defense 10 and the review flag are labelled fixture values."""

    def test_converted_creatures_match_on_the_kernel(self):
        exe = kernel()
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        # The control's Monster Manual scores, as fight.py gives them, so an
        # ability-draining touch has a score to drain.
        import translator_scores
        translator_scores.apply(hob)
        tmp = ROOT / "tests" / "_d35e_creature.json"
        turns = 0
        try:
            with bridge.native(exe, "replay"):
                for pack_name, item in [(p, i) for p in d.CREATURE_PACKS
                                        for i in d.convert_bestiary(p)]:
                    if item["status"] != "converted":
                        continue
                    card, _ = d.creature_card(item["name"], defense=10, pack_name=pack_name)
                    card["reviewed"] = True
                    tmp.write_text(json.dumps(card), encoding="utf8")
                    report = characters.compile_files([tmp])
                    self.assertTrue(report["ready"], (item["name"], report["errors"]))
                    labels = [next(iter(card["abilities"]))] + [
                        k for k, v in card["abilities"].items() if v.get("full_round")][:1]
                    for label in labels:
                        with self.subTest(creature=item["name"], attack=label):
                            state = r.start(
                                [report, copy.deepcopy(hob)],
                                [dict(id="Beast", team="a", position=[0, 0, 0], speed=30),
                                 dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                      standard=["Longsword"])],
                                0, scoped=True,
                            )
                            state["order"] = [0, 1]
                            state["units"][1]["native"]["hp"] = 200
                            plan = {"main": label}
                            _, live = r.step(copy.deepcopy(state), plan)
                            state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
                            a, la = r.step(copy.deepcopy(state), plan)
                            b, lb = bridge.turn(copy.deepcopy(state), plan)
                            self.assertEqual(dumps(la), dumps(lb))
                            self.assertEqual(dumps(a), dumps(b))
                            turns += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreater(turns, 1000)


if __name__ == "__main__":
    unittest.main()
