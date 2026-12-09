"""PRC8 Tome of Battle scripts and their deterministic conversion to engine rules."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts" / "importers"), str(ROOT / "tests")]

import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import prc8_tob as t  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from prc8_tob_lib import nwscript  # noqa: E402
from prc8_tob_lib.interpret import Interpreter, Unsupported  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
PARAMS = dict(initiator_level=9, attack=7, dice="1d8", bonus=4, critical=19, multiplier=2,
              abilities=dict(str=3, dex=1, con=2, int=0, wis=2, cha=1))


def dumps(x):
    return json.dumps(x, sort_keys=True)


def walk(source, **params):
    return Interpreter(nwscript.parse(source), dict(PARAMS, **params), t.includes()).run()


class Vendor(unittest.TestCase):
    def test_sources_are_pinned(self):
        self.assertEqual(t.upstream()["commit"], "0942a8bc1e1a329801bba28310e2b0af211a3c1a")
        self.assertGreaterEqual(len(t.index()), 200)
        for record in t.index().values():
            self.assertIn(record["type"], set(t.TYPES.values()))

    def test_every_maneuver_script_parses_or_is_a_named_source_gap(self):
        for record in t.index().values():
            try:
                t.program(record["script"])
            except Unsupported as exc:
                self.assertTrue(exc.category.startswith("source:"), record["name"])


class Idioms(unittest.TestCase):
    """Each idiom mapping on a minimal script."""

    def test_strike_with_bonus_dice(self):
        (e,) = walk('void main(){ object o = PRCGetSpellTargetObject();'
                    ' PerformAttack(o, OBJECT_SELF, EffectVisualEffect(1), 0.0, 2, d6(4),'
                    ' GetWeaponDamageType(GetItemInSlot(INVENTORY_SLOT_RIGHTHAND)), "h", "m"); }')
        self.assertEqual(e, dict(op="profile", accuracy=9, dice="1d8", bonus=4, critical=19,
                                 multiplier=2, riders=[dict(kind="physical", value="4d6")]))

    def test_save_rider_on_hit_uses_the_script_dc(self):
        (e,) = walk('void main(){ object o = PRCGetSpellTargetObject(); effect n;'
                    ' PerformAttack(o, OBJECT_SELF, n, 0.0, 0, 0, 0, "h", "m");'
                    ' if (GetLocalInt(o, "PRCCombat_StruckByAttack")) {'
                    '  int nDC = 13 + GetAbilityModifier(ABILITY_STRENGTH, OBJECT_SELF);'
                    '  if (!PRCMySavingThrow(SAVING_THROW_FORT, o, nDC))'
                    '   SPApplyEffectToObject(DURATION_TYPE_TEMPORARY, EffectStunned(), o, 6.0); } }')
        self.assertEqual(e["on_hit"], [
            dict(op="mod", stat="skip", value=1, until="end", target="other", group="stun.skip",
                 save="fort", dc=16),
            dict(op="mod", stat="ac", value=-2, until="end", target="other", group="stun.ac",
                 save="fort", dc=16)])

    def test_reflex_half_area_damage(self):
        (e,) = walk('void main(){ int nDC = 15; object o = MyFirstObjectInShape(SHAPE_SPHERE,'
                    ' FeetToMeters(20.0), GetLocation(OBJECT_SELF));'
                    ' while (GetIsObjectValid(o)) { if (o != OBJECT_SELF && GetIsEnemy(o, OBJECT_SELF)) {'
                    '  int d = PRCGetReflexAdjustedDamage(d6(5), o, nDC, SAVING_THROW_TYPE_FIRE);'
                    '  if (d > 0) SPApplyEffectToObject(DURATION_TYPE_INSTANT, EffectDamage(d, DAMAGE_TYPE_FIRE), o); }'
                    ' o = MyNextObjectInShape(SHAPE_SPHERE, FeetToMeters(20.0), GetLocation(OBJECT_SELF)); } }')
        self.assertEqual(e, dict(op="energy", kind="fire", target="other", save="ref", dc=15,
                                 half=True, value="5d6", radius=20, center="self"))

    def test_optional_extras_default_off(self):
        source = ('void main(){ int nDC = 10; if (HasBladeMeditationForDiscipline(OBJECT_SELF, 1)) nDC++;'
                  ' if (GetLocalInt(OBJECT_SELF, "DesertFire")) nDC += 5;'
                  ' object o = PRCGetSpellTargetObject();'
                  ' if (!PRCMySavingThrow(SAVING_THROW_WILL, o, nDC))'
                  '  SPApplyEffectToObject(DURATION_TYPE_TEMPORARY, EffectAttackDecrease(2), o, 12.0); }')
        self.assertEqual(walk(source)[0]["dc"], 10)
        self.assertEqual(walk(source, blade_meditation=True)[0]["dc"], 11)

    def test_refusals_name_the_idiom(self):
        cases = {
            'void main(){ if (GetAlignmentGoodEvil(PRCGetSpellTargetObject()) == ALIGNMENT_EVIL)'
            ' SPApplyEffectToObject(DURATION_TYPE_INSTANT, EffectDamage(d6()), PRCGetSpellTargetObject()); }':
                "needs primitive: alignment condition",
            'void main(){ SetLocalInt(OBJECT_SELF, "X", 1); }': "source: flag read by another script",
            'void main(){ SPApplyEffectToObject(DURATION_TYPE_PERMANENT,'
            ' EffectMovementSpeedIncrease(50), OBJECT_SELF); }': "needs primitive: speed modifier",
            'void main(){ object o = PRCGetSpellTargetObject(); PerformAttack(o, OBJECT_SELF, EffectVisualEffect(1));'
            ' if (GetLocalInt(o, "PRCCombat_StruckByAttack")) {} else'
            ' SPApplyEffectToObject(DURATION_TYPE_INSTANT, EffectHeal(5), OBJECT_SELF); }':
                "needs primitive: effect on a miss",
        }
        for source, category in cases.items():
            with self.subTest(category):
                with self.assertRaises(Unsupported) as ctx:
                    walk(source)
                self.assertEqual(ctx.exception.category, category)


class Codex(unittest.TestCase):
    def test_every_codex_row_converts_or_names_its_gap(self):
        rows = t.codex_summary()
        self.assertEqual(len(rows), 208)
        for row in rows:
            if row["status"] == "unsupported":
                self.assertTrue(row["tag"].startswith(("source:", "needs ", "engine")), row)
                self.assertTrue(t.codex_gap("35", "maneuver", "Tome of Battle", row["name"]))
            elif row["status"] == "converted":
                self.assertTrue(t.codex_converted("35", "maneuver", "Tome of Battle", row["name"]))

    def test_existing_adapters_keep_priority(self):
        for name in ("Zephyr Dance", "Emerald Razor", "Punishing Stance", "Iron Heart Surge"):
            self.assertFalse(t.codex_converted("35", "maneuver", "Tome of Battle", name))
            self.assertIsNone(t.codex_gap("35", "maneuver", "Tome of Battle", name))

    def test_agrees_with_the_hand_adapter(self):
        """Zephyr Dance has a reviewed adapter; the PRC8 counter idiom
        reaches the same rule from the script."""
        import transcribed
        rule, _ = t.compile_maneuver("Zephyr Dance", **PARAMS)
        self.assertEqual(rule, transcribed.maneuver("Zephyr Dance"))

    def test_other_families_are_not_claimed(self):
        self.assertFalse(t.codex_converted("35", "spell", "Tome of Battle", "Wyrm's Flame"))
        self.assertIsNone(t.codex_gap("35", "feat", "Tome of Battle", "Wyrm's Flame"))

    def test_report_matches_the_converter(self):
        text = (ROOT / "migration" / "IMPORT_prc8_tob.md").read_text(encoding="utf8")
        start = text.index("<!-- generated: python scripts/importers/prc8_tob.py --markdown -->")
        body = text[text.index("\n", start) + 1:text.index("<!-- end generated -->")]
        self.assertEqual(body.rstrip("\n"), t.markdown())

    def test_compile_receipt_pins_the_script(self):
        rule, receipt = t.compile_maneuver("Wyrm's Flame", **dict(PARAMS, initiator_level=15))
        self.assertEqual(rule["effects"][0]["cone"], 30)
        self.assertEqual(rule["effects"][0]["dc"], 20)        # 18 + Wis 2
        self.assertEqual(len(receipt["sha256"]), 64)
        with self.assertRaises(ValueError):
            t.compile_maneuver("Wyrm's Flame", **dict(PARAMS, initiator_level=13))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted maneuver, compiled onto the hobgoblin control, plays its
    turn identically on the Python reference and the kernel."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def same_turn(self, state, plan):
        _, live = r.step(copy.deepcopy(state), plan)
        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
        a, la = r.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            b, lb = bridge.turn(copy.deepcopy(state), plan)
        self.assertEqual(dumps(la), dumps(lb))
        self.assertEqual(dumps(a), dumps(b))
        return la

    def test_converted_maneuvers_match_on_the_kernel(self):
        base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        evoker = characters.compile_files([CONTROLS / "evoker.json"])
        tmp = ROOT / "tests" / "_prc8_tob_initiator.json"
        converted = [x for x in t.convert_all() if x["status"] == "converted"]
        kinds = set()
        try:
            for item in converted:
                label = "PRC8 " + item["name"]
                sheet = copy.deepcopy(base)
                sheet["abilities"][label] = item["rule"]
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], report["errors"])
                time = item["rule"]["time"]
                plan = ({"main": label} if time == "main" else
                        {"swift": label, "main": "Longsword"} if time == "swift" else {})
                for seed in range(3):
                    with self.subTest(maneuver=item["name"], seed=seed):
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
                        log = self.same_turn(state, plan)
                        if time in ("main", "swift"):
                            self.assertTrue(any(e.get("ability") == label for e in log["events"]),
                                            item["name"])
                kinds.add(item["kind"])
        finally:
            tmp.unlink(missing_ok=True)
        tested = {t.norm(x["name"]) for x in converted}
        rows = {t.norm(x["name"]) for x in t.codex_summary() if x["status"] == "converted"}
        self.assertLessEqual(rows, tested)       # every Codex row counted was played
        self.assertGreaterEqual(len(converted), 10)


if __name__ == "__main__":
    unittest.main()
