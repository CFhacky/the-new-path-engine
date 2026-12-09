"""PRC8 psionic power scripts converted to engine rules, and kernel parity."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "scripts" / "importers")]

import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
import prc8_psionics as p  # noqa: E402
from prc8_psionics_lib import interp, nwscript  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


class Reader(unittest.TestCase):
    def test_every_power_script_parses(self):
        scripts = {rec["script"] for rec in p.powers().values()}
        self.assertEqual(len(scripts), 200)
        for script in scripts:
            nwscript.parse_file(p.TRUNK / "psionics" / (script + ".nss"))

    def test_refuses_changed_vendor_bytes(self):
        with self.assertRaises(ValueError):
            p._verified("README.md.missing")
        self.assertEqual(len(p._verified("README.md")), (p.VENDOR / "README.md").stat().st_size)

    def test_expressions(self):
        prog = nwscript.parse("void main(){ int a = 3 + 4 * 2; int b = a / 2 > 4 ? 1 : 0; }")
        run = interp.Run(prog, {}, [])
        scope = {}
        for stmt in prog["functions"]["main"][2][1]:
            run.execute(stmt, [scope])
        self.assertEqual(scope, {"a": 11, "b": 1})


class Conversion(unittest.TestCase):
    def test_mind_thrust_augments_dice_and_dc(self):
        rule, receipt = p.compile_power("Mind Thrust", 7, power_level=1, concentration=10,
                                        dc=14, augment=[4])
        self.assertEqual(rule["effects"], [dict(
            op="energy", value="5d10", kind="untyped", target="other", condition="mind_affecting",
            sr=True, cl=7, save="will", dc=16, max_range=40)])
        self.assertEqual(rule["cost"], {"pp": 5})
        self.assertEqual(receipt["pp"], 5)
        self.assertTrue(receipt["source"].startswith(
            "vendor/prc8/nwn/nwnprc/trunk/psionics/psi_pow_mndthrst.nss@"))

    def test_energy_variants_follow_evaluate_energy(self):
        cold, _ = p.compile_power("Energy Ball", 9, power_level=4, concentration=9, dc=17,
                                  variant="Energy Ball, Cold")
        elec, _ = p.compile_power("Energy Ball", 9, power_level=4, concentration=9, dc=17,
                                  variant="Energy Ball, Electricity")
        sonic, _ = p.compile_power("Energy Ball", 9, power_level=4, concentration=9, dc=17,
                                   variant="Energy Ball, Sonic")
        self.assertEqual((cold["effects"][0]["save"], cold["effects"][0]["value"]),
                         ("fort", "7d6+7"))
        self.assertEqual((elec["effects"][0]["save"], elec["effects"][0]["dc"],
                          elec["effects"][0]["cl"]), ("ref", 19, 11))
        self.assertEqual(sonic["effects"][0]["value"], "7d6-7")
        self.assertEqual(cold["effects"][0]["radius"], 20)

    def test_ray_takes_power_resistance(self):
        rule, _ = p.compile_power("Energy Ray", 5, power_level=1, concentration=8, attack=4,
                                  augment=[3], variant="Energy Ray, Fire")
        e = rule["effects"][0]
        self.assertEqual((e["dice"], e["damage_kind"], e["ray_cl"]), ("4d6+4", "fire", 5))

    def test_cost_cap_and_contract(self):
        with self.assertRaises(ValueError):
            p.compile_power("Mind Thrust", 3, power_level=1, concentration=3, dc=14,
                            augment=[3])
        with self.assertRaises(ValueError):
            p.compile_power("Mind Thrust", 5, power_level=1, concentration=3)
        with self.assertRaises(ValueError):
            p.compile_power("Mind Thrust", 5, power_level=2, concentration=3, dc=14)

    def test_every_script_converts_or_names_its_gap(self):
        results = p.convert_all()
        self.assertEqual(len(results), 200)
        self.assertGreaterEqual(sum(x["status"] == "converted" for x in results), 23)
        for x in results:
            if x["status"] != "converted":
                self.assertTrue(x["tag"], x["name"])

    def test_dazed_names_the_real_blocker(self):
        """EffectDazed maps to the dazed modifier; what still blocks a power is
        named instead (Ego Whip's ability damage, Mental Disruption's burst)."""
        tags = {x["name"]: x.get("tag") for x in p.convert_all()}
        self.assertNotIn("needs primitive: daze condition", tags.values())
        self.assertEqual(tags["Ego Whip"], "idiom: unmodelled call ApplyAbilityDamage")
        self.assertEqual(tags["Mental Disruption"], "needs primitive: modifier over an area")

    def test_codex_binding(self):
        self.assertTrue(p.codex_converted("35", "power", "Expanded Psionics Handbook",
                                          "Mind Thrust"))
        self.assertFalse(p.codex_converted("35", "spell", "SRD 3.5", "Mind Thrust"))
        self.assertEqual(p.codex_gap("35", "power", "Expanded Psionics Handbook", "Vigor"),
                         "needs primitive: temporary hit points")

    def test_expand_sheet(self):
        sheet = {"abilities": {"MT": {"prc8_psionics": "Mind Thrust", "params": {
            "level": 5, "power_level": 1, "concentration": 8, "dc": 14}}}}
        out, receipts = p.expand(sheet)
        self.assertEqual(out["abilities"]["MT"]["effects"][0]["op"], "energy")
        self.assertEqual(receipts[0]["name"], "Mind Thrust")


def samples():
    """Every converted power at its sample cast, plus each other energy variant
    and an augmented cast where the power accepts one: spread across kinds."""
    out = []
    for x in p.convert_all():
        if x["status"] != "converted":
            continue
        rec = p.find(x["name"])
        params = dict(x["params"])
        out.append((x["name"], params))
        for v in rec["variants"][1:]:
            try:
                p.compile_power(x["name"], **dict(params, variant=v["label"]))
                out.append((x["name"], dict(params, variant=v["label"])))
            except (p.Unsupported, ValueError):
                pass
        aug = dict(params, level=params["level"] + 2, augment=[1])
        aug["concentration"] = aug["level"] + 3
        try:
            p.compile_power(x["name"], **aug)
            out.append((x["name"], aug))
        except (p.Unsupported, ValueError):
            pass
    return out


def duel(sheet, seed, castings, distance=10):
    report = characters.compile_files([sheet])
    assert report["ready"], report["errors"]
    report.setdefault("castings", {}).update(castings)
    hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
    state = r.start(
        [report, hob],
        [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, living=True),
         dict(id="Hob", team="b", position=[distance, 0, 0], speed=30, standard=["Longsword"],
              flat_footed=True,
              dodge_override=dict(value=0, label="power fixture: target has no Dodge"))],
        seed, scoped=True,
    )
    state["order"] = [0, 1]
    for u in state["units"]:
        u["native"]["hp"] = 60
    state["units"][0]["native"]["hp"] = 6
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """The evoker control, given a power point pool, manifests each sampled
    power at the hobgoblin; the turn is identical on both engines."""

    def test_converted_powers_match_on_the_kernel(self):
        exe = kernel()
        base = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
        base["pools"]["pp"] = {"max": 60, "reset": "day"}
        tmp = ROOT / "tests" / "_prc8_psionics_sheet.json"
        cases = samples()
        self.assertGreaterEqual(len(cases), 30)
        kinds = set()
        try:
            for name, params in cases:
                params = dict(params)
                level = params.pop("level")
                rule, receipt = p.compile_power(name, level, **params)
                kinds.add(p._kind(rule))
                label = "PRC8 " + name
                sheet = copy.deepcopy(base)
                sheet["abilities"][label] = rule
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                plan = {"swift": label} if rule["time"] == "swift" else {"main": label}
                for seed in range(3):
                    with self.subTest(power=name, params=params, seed=seed):
                        melee = any(e["op"] == "profile" and not e.get("ranged")
                                    for e in rule["effects"])
                        state = duel(tmp, seed, {label: p.casting(receipt)},
                                     5 if melee else 10)
                        _, live = r.step(copy.deepcopy(state), plan)
                        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
                        a, la = r.step(copy.deepcopy(state), plan)
                        with bridge.native(exe, "replay"):
                            b, lb = bridge.turn(copy.deepcopy(state), plan)
                        self.assertEqual(dumps(la), dumps(lb))
                        self.assertEqual(dumps(a), dumps(b))
                        self.assertTrue(any(e.get("ability") == label for e in la["events"]))
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(len(kinds), 6, kinds)
        print(f"PRC8 power parity: {len(cases)} casts x 3 seeds, kinds {sorted(kinds)}")


if __name__ == "__main__":
    unittest.main()
