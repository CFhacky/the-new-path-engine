"""Ability-score modifiers and their derived recompute, on both engines.

An ``{op: "mod", stat: <ability>, value: N}`` effect adds to a score and
``{op: "mod", stat: "<ability>_set", value: N}`` replaces it (D35E change
type "replace"). The card carries fused totals, so each derived value moves
by the delta of the ability modifier (D35E module/actor/entity.js
_addDynamicData modDiffs at the pinned commit): attack and damage from the
profile's recorded abilities, AC, Reflex and initiative from Dexterity, HP
per HD and Fortitude from Constitution, Will from Wisdom.

Each scene plays D35E bestiary cards (which carry ``attributes`` and ``hd``)
through ``roster.step`` and the kernel turn on one retained tape and compares
logs and states. A card without the base score (or HD for Constitution) a
modifier needs is refused alike as "missing base score".
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a, characters, d35e_import as d, kernel_bridge as bridge, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, refusal  # noqa: E402

SEEDS = range(8)
BULL = {"time": "main", "effects": [{"op": "mod", "stat": "str", "value": 4, "until": "encounter"}]}
WEAKEN = {"time": "main", "effects": [
    {"op": "mod", "stat": "con", "value": -6, "target": "other", "until": "start", "turns": 2}]}
CLUMSY = {"time": "main", "effects": [
    {"op": "mod", "stat": "dex", "value": -6, "target": "other", "until": "encounter"},
    {"op": "mod", "stat": "wis", "value": -4, "target": "other", "until": "encounter"}]}
PARALYZE = {"time": "main", "effects": [
    {"op": "mod", "stat": "dex_set", "value": 0, "target": "other", "until": "encounter"}]}
ENDURE = {"time": "initial", "effects": [
    {"op": "mod", "stat": "con", "value": 4, "group": "endure", "until": "encounter"}]}


def compile_card(card):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "card.json"
        path.write_text(json.dumps(card), encoding="utf8")
        return characters.compile_files([path])


def owlbear(extra=None, change=None):
    card, _ = d.creature_card("Owlbear", defense=10)
    card["reviewed"] = True
    card["abilities"].update(copy.deepcopy(extra or {}))
    if change:
        change(card)
    return compile_card(card)


def rename(card):
    card["name"] = "Owlbear B"


def scene(seed, first, second):
    actors = [dict(id="A", team="a", position=[0, 0, 0]), dict(id="B", team="b", position=[5, 0, 0])]
    state = r.start([first, second], actors, seed, scoped=True)
    state["order"] = [0, 1]
    return state


def taped(state, plans):
    sim, dice, plans = copy.deepcopy(state), [], list(plans)
    while sim["winner"] is None and plans:
        sim, log = r.step(sim, plans.pop(0))
        dice += log["dice"]
    out = copy.deepcopy(state)
    out["tape"], out["cursor"] = [list(x) for x in dice], 0
    return out


class Derivation(unittest.TestCase):
    def test_score_modifier_and_replacement(self):
        card = {"attributes": {"dex": 14, "str": 21}}
        self.assertEqual(a.score_modifier(0), -5)
        self.assertEqual(a.score_modifier(1), -5)
        self.assertEqual(a.score_modifier(21), 5)
        mods = [dict(stat="dex_set", value=0, group="p", until="encounter", expiry=0)]
        self.assertEqual(a.ability_delta(card, mods, "dex"), -7)
        mods.append(dict(stat="dex", value=4, group="cat", until="encounter", expiry=1))
        self.assertEqual(a.effective_score(card, mods, "dex"), 4)
        self.assertEqual(a.ability_delta(card, [], "cha"), 0)
        with self.assertRaisesRegex(ValueError, "missing base score"):
            a.ability_delta(card, [dict(stat="cha", value=2, group="x", until="start", expiry=1)], "cha")

    def test_damage_multiplier_follows_d35e(self):
        # module/item/entity.js:2616-2619: floor(mod * mult), a negative mod unmultiplied.
        self.assertEqual(a.ability_damage(5, 3), 7)
        self.assertEqual(a.ability_damage(5, 1), 2)
        self.assertEqual(a.ability_damage(-2, 3), -2)
        self.assertEqual(a.ability_damage(5, -2), -5)

    def test_dex_ac_rule(self):
        # entity.js:1991-2003: capped while kept, only a negative while lost.
        self.assertEqual(a.dex_ac_term({"max_dex": 3}, 5, False), 3)
        self.assertEqual(a.dex_ac_term({}, 5, True), 0)
        self.assertEqual(a.dex_ac_term({}, -5, True), -5)

    def test_initial_constitution_moves_hp_and_initiative(self):
        plain = owlbear()
        endure = owlbear({"Endure": ENDURE})
        unit = a.unit(endure)
        # Con 21 -> 25: +2 modifier x 5 HD.
        self.assertEqual(unit["native"]["max_hp"], plain["card"]["max_hp"] + 10)
        self.assertEqual(unit["native"]["hp"], plain["card"]["hp"] + 10)
        self.assertEqual(unit["con_hp"], 10)
        quick = owlbear({"Quick": {"time": "initial", "effects": [
            {"op": "mod", "stat": "dex", "value": 4, "until": "encounter"}]}})
        self.assertEqual(a.initiative(quick, a.unit(quick)), plain["card"]["initiative"] + 2)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelAbilityScores(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        a_, b, out = copy.deepcopy(state), copy.deepcopy(state), []
        with bridge.native(self.exe, "replay"):
            for plan in plans:
                if a_["winner"] is not None:
                    break
                a_, la = r.step(a_, plan)
                b, lb = bridge.turn(b, plan)
                self.assertEqual(dumps(la), dumps(lb))
                self.assertEqual(dumps(a_), dumps(b))
                out.append((a_, la))
        self.assertEqual(b["cursor"], len(state["tape"]))
        return out

    def play(self, seed, first, second, opening):
        plans = [{"main": opening}] + [{}] * 30
        state = taped(scene(seed, first, second), plans)
        return self.parity(state, plans)

    def test_strength_raises_attack_and_damage(self):
        card = owlbear()["card"]
        bite, claw = (card["abilities"][k]["effects"][0] for k in ("Bite", "Claw"))
        # Natural attacks roll damage at x1 primary, x0.5 secondary (D35E
        # rollDamage, module/item/entity.js:2601-2607): Bite 1d8+5, Claw 1d6+2.
        self.assertEqual((bite["bonus"], bite["ability_terms"]["halves"]), (5, 2))
        self.assertEqual((claw["bonus"], claw["ability_terms"]["halves"]), (2, 1))
        hits = {"Owlbear": [], "Owlbear B": []}
        for seed in SEEDS:
            with self.subTest(seed=seed):
                played = self.play(seed, owlbear({"Bull": BULL}), owlbear(change=rename), "Bull")
                after = played[0][0]
                self.assertEqual(after["units"][0]["mods"][-1]["stat"], "str")
                turn = r.Turn(copy.deepcopy(after))
                # Str 21 -> 25 (modifier 5 -> 7): Bite +2 damage, Claw +1.
                self.assertEqual(turn.ability_damage(0, bite), 2)
                self.assertEqual(turn.ability_damage(0, claw), 1)
                self.assertEqual(turn.ability_damage(1, bite), 0)
                for _, log in played[1:]:
                    for e in log["events"]:
                        if e.get("attacker") in hits:
                            hits[e["attacker"]].append(e)
        # +2 to hit on the Bite (+9) and Claw (+4) of the buffed side only.
        own = {e["to_hit_mod"] for e in hits["Owlbear"]}
        other = {e["to_hit_mod"] for e in hits["Owlbear B"]}
        self.assertTrue(own and own <= {6, 11}, own)
        self.assertTrue(other and other <= {4, 9}, other)
        for name, low, high in (("Owlbear", 8, 15), ("Owlbear B", 6, 13)):
            raw = [e["raw_damage_before_dr"] for e in hits[name]
                   if e["to_hit_mod"] in (9, 11) and "raw_damage_before_dr" in e
                   and not e.get("confirmed_crit")]
            self.assertTrue(raw and all(low <= x <= high for x in raw), (name, raw))

    def contests(self, seed, strength, rules, plans):
        """Both engines on one tape; Owlbear A first takes Bull's Strength
        (``strength`` 4) or the same mod at 0."""
        bull = copy.deepcopy(BULL)
        bull["effects"][0]["value"] = strength
        first = owlbear(dict(rules, Bull=bull))
        second = owlbear({"Escape": {"time": "main", "held": True, "effects": [{"op": "release"}]}},
                         change=rename)
        state = taped(scene(seed, first, second), plans)
        return self.parity(state, plans)

    def test_strength_moves_trip_and_hold_attacker(self):
        """D35E adds modDiffs.str to the attacker's CMB and to CMD
        (module/actor/entity.js:3041-3043): the trip and hold total, and the
        holder's escape DC, move with the attacker's Strength."""
        trip = {"time": "main", "effects": [{"op": "trip", "target": "other", "bonus": 4,
                                             "follow": {"op": "energy", "target": "other",
                                                        "kind": "fire", "value": 1}}]}
        hold = {"time": "main", "effects": [{"op": "hold", "target": "other", "bonus": 30,
                                             "escape": 15, "recharge": "1d4",
                                             "pulse": {"op": "energy", "target": "other",
                                                       "kind": "fire", "value": 1}}]}
        escapes = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Bull"}, {}, {"main": "Trip"}]
                totals = []
                for strength in (0, 4):
                    played = self.contests(seed, strength, {"Trip": trip}, plans)
                    totals.append([e["total"] for _, log in played for e in log["events"]
                                   if e.get("contest") == "trip"])
                self.assertEqual(len(totals[0]), 1)
                self.assertEqual(totals[1][0] - totals[0][0], 2)
                plans = [{"main": "Bull"}, {}, {"main": "Hold"}, {"main": "Escape"}]
                held = []
                for strength in (0, 4):
                    played = self.contests(seed, strength, {"Hold": hold}, plans)
                    events = [e for _, log in played for e in log["events"]]
                    held.append(([e["total"] for e in events if e.get("contest") == "hold"],
                                 [e["dc"] for e in events if "escape" in e and "dc" in e]))
                self.assertEqual(held[1][0][0] - held[0][0][0], 2)
                if held[0][1] and held[1][1]:
                    self.assertEqual((held[0][1][0], held[1][1][0]), (15, 17))
                    escapes += 1
        self.assertGreater(escapes, 0)

    def test_constitution_penalty_drains_and_restores_hp(self):
        seen = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                played = self.play(seed, owlbear({"Weaken": WEAKEN}), owlbear(), "Weaken")
                before = scene(seed, owlbear({"Weaken": WEAKEN}), owlbear())["units"][1]["native"]
                after = played[0][0]["units"][1]
                # Con 21 -> 15: -3 modifier x 5 HD = -15 maximum HP.
                self.assertEqual(after["con_hp"], -15)
                self.assertEqual(after["native"]["max_hp"], before["max_hp"] - 15)
                for state, _ in played[1:]:
                    unit = state["units"][1]
                    if "con_hp" not in unit:
                        self.assertEqual(unit["native"]["max_hp"], before["max_hp"])
                        seen += 1
                        break
        self.assertGreater(seen, 0)

    def test_dexterity_and_wisdom_penalties(self):
        for seed in SEEDS:
            with self.subTest(seed=seed):
                played = self.play(seed, owlbear({"Clumsy": CLUMSY}), owlbear(change=rename), "Clumsy")
                hits = [e for _, log in played for e in log["events"] if e.get("attacker") == "Owlbear"]
                # Dex 12 -> 6: modifier +1 -> -2, AC 15 -> 12 against the clumsy defender.
                self.assertTrue(hits and all(e["target_ac"] == 12 for e in hits))

    def test_saves_take_their_ability_delta(self):
        # Con -6 (Fort -3), Dex -6 (Ref -3), Wis -4 (Will -2) before each save.
        rule = {"time": "main", "effects": [
            {"op": "mod", "stat": k, "value": v, "target": "other", "until": "encounter"}
            for k, v in (("con", -6), ("dex", -6), ("wis", -4))] + [
            {"op": "energy", "kind": "fire", "value": "1d4", "target": "other", "save": k, "dc": 15}
            for k in ("fort", "ref", "will")]}
        for seed in SEEDS:
            with self.subTest(seed=seed):
                played = self.play(seed, owlbear({"Hex": rule}), owlbear(change=rename), "Hex")
                saves = {e["save"]: e["bonus"] for e in played[0][1]["events"] if "save" in e}
                self.assertEqual(saves, {"fort": 6, "ref": 2, "will": 0})

    def test_set_dexterity_zero(self):
        for seed in SEEDS:
            with self.subTest(seed=seed):
                played = self.play(seed, owlbear({"Paralyze": PARALYZE}), owlbear(change=rename), "Paralyze")
                hits = [e for _, log in played for e in log["events"] if e.get("attacker") == "Owlbear"]
                # Dex 0: modifier -5, a delta of -6 to AC 15.
                self.assertTrue(hits and all(e["target_ac"] == 9 for e in hits))
                unit = played[0][0]["units"][1]
                self.assertEqual(unit["mods"][-1], dict(stat="dex_set", value=0, group="dex_set",
                                                        until="encounter", expiry=1))

    def test_initial_constitution_parity(self):
        for seed in SEEDS:
            with self.subTest(seed=seed):
                state = taped(scene(seed, owlbear({"Endure": ENDURE}), owlbear()), [{}] * 30)
                self.parity(state, [{}] * 30)

    def test_converted_d35e_score_entries_play_alike(self):
        """Every D35E entry the converters now emit as an ability-score mod
        runs on bestiary cards (which carry the base scores) the same in both
        engines: a spell is cast at the other Owlbear, a modifier is held from
        initiative and the first turns are played."""
        played = 0
        for pack_name, convert in sorted(d.CONVERTERS.items()):
            if pack_name in ("bestiary", "conditions"):
                continue
            for item in convert():
                if item["status"] != "converted" or not item.get("rule") or not any(
                        e.get("op") == "mod" and e["stat"].removesuffix("_set") in a.ABILITIES
                        for e in item["rule"]["effects"]):
                    continue
                label = "D35E " + item["name"]
                pools = {k: {"max": 9, "reset": "day"} for k in item["rule"].get("cost", {})}

                def add(card, item=item, pack_name=pack_name, label=label, pools=pools):
                    card["abilities"][label] = {"d35e": item["name"], "pack": pack_name,
                                                "params": item["params"]}
                    card.setdefault("pools", {}).update(pools)

                spell = item["kind"] == "spell"
                plans = ([{"main": label}] if spell else []) + [{}] * 3
                for seed in range(3):
                    with self.subTest(pack=pack_name, entry=item["name"], seed=seed):
                        state = taped(scene(seed, owlbear(change=add), owlbear(change=rename)), plans)
                        out = self.parity(state, plans)
                        groups = {m["group"] for u in out[0][0]["units"] for m in u["mods"]}
                        if spell:
                            self.assertTrue(any(e.get("ability") == label for e in out[0][1]["events"]))
                        else:
                            self.assertTrue(any(g.startswith("d35e.") for g in groups), groups)
                played += 1
        self.assertGreaterEqual(played, 40)

    def refused(self, state, plan, reason):
        state = taped(state, [])
        ref = refusal(r.step, copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            kern = refusal(bridge.turn, copy.deepcopy(state), plan)
        self.assertEqual(ref, (reason, True))
        self.assertEqual(kern, ref)

    def test_missing_base_score_refused_alike(self):
        def no_str(card):
            del card["attributes"]["str"]

        def no_hd(card):
            del card["hd"]

        self.refused(scene(0, owlbear({"Bull": BULL}, no_str), owlbear()), {"main": "Bull"},
                     "missing base score")
        self.refused(scene(0, owlbear({"Weaken": WEAKEN}), owlbear(change=no_hd)), {"main": "Weaken"},
                     "missing base score")
        with self.assertRaisesRegex(ValueError, "missing base score"):
            scene(0, owlbear({"Endure": ENDURE}, no_hd), owlbear())

    def test_profile_without_damage_ability_refused_alike(self):
        def bare(card):
            for rule in card["abilities"].values():
                for e in rule["effects"]:
                    e.pop("ability_terms", None)

        state = scene(0, owlbear({"Bull": BULL}, bare), owlbear())
        state, _ = r.step(state, {"main": "Bull"})
        state["index"] = 0
        self.refused(state, {"main": "Bite"}, "missing damage ability")


if __name__ == "__main__":
    unittest.main()
