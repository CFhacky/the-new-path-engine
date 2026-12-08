"""Hybrid Dodge basis and the executable fingerprint of compiled sheets.

A converted 3.5 sheet with no Dodge keeps it unresolved. The resolver asks for
it only when Dodge is the defense needed: a missing rating, an explicit zero
and a defense suppressed by combat state are distinct cases. Equivalent sheets
in LF and CRLF compile to the same executable state; raw file hashes stay as
provenance.
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts")]
import characters, combat_log as cl, roster as r  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def compile_raw(name, **changes):
    raw = json.loads((CONTROLS / f"{name}.json").read_text(encoding="utf8"))
    raw.update(changes)
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / f"{name}.json"
        path.write_text(json.dumps(raw), encoding="utf8")
        report = characters.compile_files([path])
    assert report["ready"], report["errors"]
    return report


def ray(hob, *, seed=4, **hob_actor):
    evoker = compile_raw("evoker")
    state = r.start(
        [evoker, hob],
        [dict(id="Evoker", team="a", position=[0, 0, 0]),
         dict(id="Hob", team="b", position=[20, 0, 0], **hob_actor)],
        seed, scoped=True,
    )
    state["order"] = [0, 1]
    state["units"][1]["native"]["hp"] = 1000
    state["trace_choices"] = True  # records the defense options on each strike
    return state


def hits(build, plan):
    """Ray outcomes over seeds that reach the defense step: (strike, error)."""
    for seed in range(40):
        try:
            _, log = r.step(build(seed), plan)
        except ValueError as exc:
            yield None, str(exc)
            continue
        strike = next(e for e in log["events"] if "attacker" in e)
        if strike["hit_chassis"] and not strike["confirmed_crit"]:
            yield strike, None


class Basis(unittest.TestCase):
    def test_compiler_records_where_dodge_comes_from(self):
        hob = compile_raw("hobgoblin-warrior")
        self.assertNotIn("dodge", hob["card"])
        self.assertEqual(hob["derived"]["dodge_basis"], "unresolved")
        self.assertTrue(any(n.startswith("Hybrid Dodge unresolved") for n in hob["notes"]))
        self.assertEqual(compile_raw("hobgoblin-warrior", dodge=0)["derived"]["dodge_basis"], "sheet")
        native = compile_raw("hobgoblin-warrior", speed=5.5)
        self.assertEqual((native["derived"]["dodge_basis"], native["card"]["dodge"]),
                         ("native derivation", 8))

    def test_override_must_be_labelled(self):
        hob = compile_raw("hobgoblin-warrior")
        for bad in (dict(value=3), dict(value=3, label=" "), dict(value=-1, label="x")):
            with self.assertRaisesRegex(ValueError, "dodge_override needs"):
                ray(hob, dodge_override=bad)


class Resolution(unittest.TestCase):
    def test_missing_dodge_blocks_only_where_dodge_is_needed(self):
        hob = compile_raw("hobgoblin-warrior")
        state = ray(hob)
        blocked = [err for _, err in hits(lambda n: ray(hob, seed=n), dict(main="Ray of Frost"))
                   if err]
        self.assertTrue(blocked)
        self.assertTrue(all(e == "hybrid Dodge unresolved for Hobgoblin Warrior" for e in blocked))
        frozen = copy.deepcopy(state)
        try:
            r.step(state, dict(main="Ray of Frost"))
        except ValueError:
            pass
        self.assertEqual(state, frozen)
        # In melee the sheet's Parry answers and Dodge stays unresolved.
        duel = r.start([hob, copy.deepcopy(hob)],
                       [dict(id="A", team="a", position=[0, 0, 0]),
                        dict(id="B", team="b", position=[5, 0, 0])], 3, scoped=True)
        duel["trace_choices"] = True
        for u in duel["units"]:
            u["native"]["hp"] = 1000
        seen = False
        for _ in range(12):
            duel, log = r.step(duel, {})
            for e in log["events"]:
                if e.get("defense_rolled"):
                    self.assertEqual(e["active_defense"], "Parry")
                    self.assertEqual(e["defense_options"]["dodge"], "unresolved")
                    seen = True
            if duel["winner"]:
                break
        self.assertTrue(seen)

    def test_explicit_zero_and_labelled_override_resolve(self):
        for hob, actor, basis in (
            (compile_raw("hobgoblin-warrior", dodge=0), {}, None),
            (compile_raw("hobgoblin-warrior"),
             dict(dodge_override=dict(value=0, label="test: no Dodge")), "fixture override: test: no Dodge"),
        ):
            strikes = [s for s, err in hits(lambda n: ray(hob, seed=n, **actor),
                                            dict(main="Ray of Frost"))]
            self.assertTrue(strikes)
            for s in strikes:
                self.assertEqual(s["defense_options"]["dodge"], 0)
                self.assertEqual(s["defense_target"], 0)
                self.assertEqual(s["defense_options"].get("dodge_basis"), basis)

    def test_suppressed_defense_needs_no_dodge(self):
        hob = compile_raw("hobgoblin-warrior")
        def build(seed):
            state = ray(hob, seed=seed)
            state["units"][1]["native"]["incapacitated"] = True
            state["units"][1]["native"]["critical_expires_after_own_turn"] = 5
            return state

        strikes = [s for s, err in hits(build, dict(main="Ray of Frost"))]
        self.assertTrue(strikes and all(s is not None for s in strikes))
        for s in strikes:
            self.assertFalse(s["defense_rolled"])
            self.assertIn("suppression", s["defense_note"])


class Fingerprint(unittest.TestCase):
    def copies(self, mutate=None):
        out = {}
        self._dirs = getattr(self, "_dirs", [])
        for tag, eol in (("lf", "\n"), ("crlf", "\r\n")):
            d = tempfile.TemporaryDirectory()
            self._dirs.append(d)
            for f in CONTROLS.glob("*.json"):
                text = f.read_bytes().decode("utf8").replace("\r\n", "\n")
                if mutate:
                    text = mutate(f.name, text)
                (Path(d.name) / f.name).write_bytes(text.replace("\n", eol).encode("utf8"))
            out[tag] = Path(d.name)
        return out

    def tearDown(self):
        for d in getattr(self, "_dirs", []):
            d.cleanup()

    def test_line_endings_share_the_executable_fingerprint(self):
        dirs = self.copies()
        lf, crlf = (cl.control_state(cl.INTERRUPT, dirs[k]) for k in ("lf", "crlf"))
        self.assertEqual(cl.digest(lf), cl.digest(crlf))
        self.assertNotEqual(cl.provenance(lf), cl.provenance(crlf))  # raw hashes kept
        trace, _, _ = cl.record(copy.deepcopy(lf), cl.interrupt_planner(), setup=dict(cl.INTERRUPT), step=cl.r.step)
        for state in (lf, crlf):
            result = cl.replay(trace, state, step=cl.r.step)
            self.assertFalse(result["diverged"], result)
            self.assertEqual(result["events"], sum(len(a["events"]) for a in trace["attempts"]
                                                   if a["kind"] == "turn"))
        self.assertTrue(cl.replay(trace, crlf, step=cl.r.step).get("raw_inputs_differ"))
        committed = json.loads((ROOT / "migration" / "combat_log" / "interrupt-7.trace.json")
                               .read_text(encoding="utf8"))
        for state in (lf, crlf):
            self.assertFalse(cl.replay(committed, state, step=cl.r.step)["diverged"])

    def test_real_stat_or_rule_change_still_diverges(self):
        committed = json.loads((ROOT / "migration" / "combat_log" / "interrupt-7.trace.json")
                               .read_text(encoding="utf8"))
        for old, new in (('"ac": 15', '"ac": 16'), ('"accuracy": 2', '"accuracy": 3')):
            with self.subTest(change=new):
                dirs = self.copies(lambda name, text: text.replace(old, new)
                                   if name == "hobgoblin-warrior.json" else text)
                for tag in ("lf", "crlf"):
                    result = cl.replay(committed, cl.control_state(cl.INTERRUPT, dirs[tag]), step=cl.r.step)
                    self.assertEqual((result["diverged"], result["at"]), (True, "initial state"))


if __name__ == "__main__":
    unittest.main()
