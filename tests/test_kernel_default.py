"""The kernel turn is the default step of every roster entry point.

Each entry point (``roster.py``, ``pit.py``, ``combat_log`` record, replay,
verify and sample, ``encounter_handoff.committed``, ``conversion.first_turn``
and ``examples/roster/replay.py``):

- fails closed with ``kernel_bridge.KernelMissing`` when the kernel
  executable is missing, before writing anything, and never runs the Python
  roster in its place;
- with the kernel present, runs its turns on the kernel (non-zero kernel
  transition counts) and reaches the Python reference's result, data for
  data;
- with the explicit rollback (``--python``, ``kernel=False`` or
  ``step=roster.step``) reproduces the Python reference, byte for byte where a
  committed artifact exists;
- lets a kernel ``kernel_bridge.Unsupported`` propagate, never falling back
  to the Python roster.
"""

import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "migration"),
                str(ROOT / "examples" / "characters"), str(ROOT / "examples" / "roster")]
import characters  # noqa: E402
import combat_log as cl  # noqa: E402
import conversion  # noqa: E402
import encounter_handoff as h  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import pit  # noqa: E402
import replay  # noqa: E402
import roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

SCENE = ROOT / "examples" / "roster" / "scene.json"
TRACES = ROOT / "migration" / "combat_log"
HOB = characters.compile_files([ROOT / "examples" / "characters" / "controls" / "hobgoblin-warrior.json"])
ACTORS = [dict(id="X", team="a", position=[0, 0, 0]), dict(id="H", team="b", position=[5, 0, 0])]
# A dark patch away from the fighters: harmless on Python, outside the kernel.
ZONES = [dict(min=[100, 100, 0], max=[110, 110, 10], tags=["dark"])]


def dumps(x):
    return json.dumps(x, sort_keys=True)


def trace(stem):
    return json.loads((TRACES / f"{stem}.trace.json").read_text(encoding="utf8"))


def kernel_at(path):
    return mock.patch.dict(os.environ, {bridge.KERNEL_ENV: str(path)})


def zoned_manifest(folder, name="zoned", invisible=False, field=False):
    data = json.loads(SCENE.read_text(encoding="utf8"))
    for actor in data["actors"]:
        actor["sheet"] = str(SCENE.parent / actor["sheet"])
    data["zones"] = ZONES
    if invisible:
        data["actors"][0]["invisible"] = True
    if field:
        # A field ability (roster.Turn.begin_effects' scene zone).
        data["actors"][0]["fields"] = {"pulse": {"half": [5, 5, 5], "rounds": 1, "tags": ["light"]}}
    path = Path(folder) / f"{name}.json"
    path.write_text(json.dumps(data), encoding="utf8")
    return path


class FailsClosed(unittest.TestCase):
    """No kernel executable: every default entry point raises, none falls back."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.folder, True)
        patch = kernel_at(Path(self.folder) / "no-such-kernel")
        patch.start()
        self.addCleanup(patch.stop)
        # Nothing may run the Python roster's turn in place of the kernel.
        for spy in (mock.patch.object(r, "step", side_effect=AssertionError("Python fallback")),
                    mock.patch.object(r.Turn, "run", side_effect=AssertionError("Python fallback"))):
            spy.start()
            self.addCleanup(spy.stop)

    def missing(self):
        return self.assertRaisesRegex(bridge.KernelMissing, "--python")

    def test_selector(self):
        with self.missing():
            bridge.executable()
        with self.missing(), bridge.session():
            pass
        with self.missing():
            bridge.default_step(cl.duel_state(cl.DUEL), {})
        self.assertIsInstance(bridge.KernelMissing("x"), OSError)

    def test_roster(self):
        with self.missing():
            r.run(SCENE, 60, 0, True)
        out = Path(self.folder) / "out.json"
        with self.missing():
            r.main([str(SCENE), "--scoped", "-o", str(out)])
        self.assertFalse(out.exists())

    def test_pit(self):
        cards = pit.prepare("measured", "default")
        with self.missing():
            pit.fight(cards, "measured", "default", 5, 0)
        out = Path(self.folder) / "pit"
        out.mkdir()
        with self.missing():
            pit.batch("measured", "default", 5, 1, 0, None, out)
        self.assertEqual(list(out.iterdir()), [])
        cli = Path(self.folder) / "cli"
        with self.missing():
            pit.main([str(cli), "--count", "1", "--cases", "measured:default:5"])
        self.assertFalse(cli.exists())

    def test_combat_log(self):
        with self.missing():
            cl.duel_sample()
        with self.missing():
            cl.record(cl.duel_state(cl.DUEL), cl.duel_planner, setup=dict(cl.DUEL))
        with self.missing():
            cl.replay(trace("duel-0"), cl.duel_state(cl.DUEL))
        with self.missing():
            cl.attempt(cl.duel_state(cl.DUEL), {}, 0)
        with self.missing():
            cl.main(["verify", str(TRACES / "duel-0.trace.json")])
        out = Path(self.folder) / "samples"
        with self.missing():
            cl.main(["sample", "--out-dir", str(out)])
        self.assertFalse(out.exists())

    def test_encounter_handoff(self):
        with self.missing():
            h.committed(trace("duel-0"))
        with self.missing():
            h.sample("duel-0")
        out = Path(self.folder) / "handoff.json"
        with self.missing(), contextlib.redirect_stdout(io.StringIO()) as shown:
            h.main(["export", str(TRACES / "duel-0.trace.json"), "--out", str(out)])
        self.assertFalse(out.exists())
        with self.missing(), contextlib.redirect_stdout(io.StringIO()) as printed:
            h.main(["export", str(TRACES / "duel-0.trace.json")])
        folder = Path(self.folder) / "handoff"
        with self.missing(), contextlib.redirect_stdout(io.StringIO()) as written:
            h.main(["sample", "--out-dir", str(folder)])
        self.assertFalse(folder.exists())
        self.assertEqual(shown.getvalue() + printed.getvalue() + written.getvalue(), "")

    def test_conversion(self):
        with self.missing():
            conversion.first_turn([HOB, copy.deepcopy(HOB)], ACTORS)

    def test_replay_fragments(self):
        with self.missing():
            replay.volley()
        with self.missing(), contextlib.redirect_stdout(io.StringIO()) as shown:
            replay.main([])
        self.assertEqual(shown.getvalue(), "")


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelDefault(unittest.TestCase):
    """The kernel present: kernel transitions, reference results, loud refusals."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def setUp(self):
        patch = kernel_at(self.exe)
        patch.start()
        self.addCleanup(patch.stop)

    def assertKernel(self, seen):
        self.assertGreater(sum(seen.values()), 0, "no kernel transitions")

    def test_roster(self):
        with bridge.counting() as seen:
            native = r.run(SCENE, 60, 0, True)
        self.assertKernel(seen)
        with bridge.counting() as seen:
            python = r.run(SCENE, 60, 0, True, python=True)
        self.assertEqual(sum(seen.values()), 0)
        self.assertEqual(dumps(native), dumps(python))
        with tempfile.TemporaryDirectory() as folder:
            outs = [Path(folder) / "k.json", Path(folder) / "p.json"]
            r.main([str(SCENE), "--scoped", "-o", str(outs[0])])
            r.main([str(SCENE), "--scoped", "--python", "-o", str(outs[1])])
            k, p = (json.loads(x.read_text(encoding="utf8")) for x in outs)
            self.assertEqual(dumps(k), dumps(p))
            self.assertEqual(outs[1].read_text(encoding="utf8"), json.dumps(python, indent=2))
            # Zoned scenes run on the kernel too, identically.
            zoned = zoned_manifest(folder)
            with bridge.counting() as seen:
                kernel = r.run(zoned, 60, 0, True)
            self.assertKernel(seen)
            self.assertEqual(dumps(kernel), dumps(r.run(zoned, 60, 0, True, python=True)))
            # An invisible actor replays on the kernel too.
            hidden = zoned_manifest(folder, "invisible", invisible=True)
            with bridge.counting() as seen:
                kernel = r.run(hidden, 60, 0, True)
            self.assertKernel(seen)
            self.assertEqual(dumps(kernel), dumps(r.run(hidden, 60, 0, True, python=True)))
            # A field ability lays its zone on the kernel too.
            fielded = zoned_manifest(folder, "fielded", field=True)
            with bridge.counting() as seen:
                kernel = r.run(fielded, 60, 0, True)
            self.assertKernel(seen)
            self.assertEqual(dumps(kernel), dumps(r.run(fielded, 60, 0, True, python=True)))
            # A kernel refusal propagates loudly; the Python roster never
            # runs in its place.
            with mock.patch.object(r, "step", side_effect=AssertionError("Python fallback")),                     mock.patch.object(bridge, "turn", side_effect=bridge.Unsupported("probe")),                     self.assertRaisesRegex(bridge.Unsupported, "probe"):
                r.run(fielded, 60, 0, True)

    def test_pit(self):
        cards = pit.prepare("measured", "default")
        with bridge.counting() as seen:
            native = pit.fight(cards, "measured", "default", 5, 0)
        self.assertKernel(seen)
        self.assertEqual(dumps(native), dumps(pit.fight(cards, "measured", "default", 5, 0, kernel=False)))
        self.assertEqual(dumps(pit.fight(cards, "measured", "default", 5, 0, zones=ZONES)),
                         dumps(pit.fight(cards, "measured", "default", 5, 0, zones=ZONES, kernel=False)))
        with tempfile.TemporaryDirectory() as folder:
            runs = {}
            for side, extra in (("kernel", []), ("python", ["--python"])):
                out = Path(folder) / side
                with bridge.counting() as seen:
                    pit.main([str(out), "--count", "2", "--cases", "measured:default:5", *extra])
                self.assertEqual(sum(seen.values()) > 0, side == "kernel", side)
                runs[side] = [json.loads(x) for x in (out / "summary.jsonl").read_text().splitlines()]
                runs[side].append(json.loads((out / "measured-default-5.json").read_text()))
            self.assertEqual(dumps(runs["kernel"]), dumps(runs["python"]))

    def test_combat_log_record_and_sample(self):
        committed = trace("duel-0")
        with bridge.counting() as seen:
            native, _, initial = cl.duel_sample()
        self.assertKernel(seen)
        python, _, _ = cl.duel_sample(step=r.step)
        self.assertEqual(dumps(native), dumps(python))
        # Provenance hashes the sheet file's bytes, which follow the
        # checkout's line endings; the rest is platform-independent.
        self.assertEqual(dumps(dict(python, provenance=None)), dumps(dict(committed, provenance=None)))
        with bridge.counting() as seen:
            entry, after = cl.attempt(copy.deepcopy(initial), {}, 0)
        self.assertKernel(seen)
        self.assertEqual(entry["kind"], "turn")
        with tempfile.TemporaryDirectory() as folder:
            for side, extra in (("kernel", []), ("python", ["--python"])):
                out = Path(folder) / side
                with bridge.counting() as seen, contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(cl.main(["sample", "--out-dir", str(out), *extra]), 0)
                self.assertEqual(sum(seen.values()) > 0, side == "kernel", side)
                for stem in cl.SAMPLES:
                    written = (out / f"{stem}.trace.json").read_text(encoding="utf8")
                    expected = (TRACES / f"{stem}.trace.json").read_text(encoding="utf8")
                    if side == "python":
                        # The rollback reproduces the committed traces exactly,
                        # apart from the raw file hashes in provenance, which
                        # follow the checkout's line endings (combat_log.PROVENANCE).
                        a, b = json.loads(written), json.loads(expected)
                        if a.get("provenance") == b.get("provenance"):
                            self.assertEqual(written, expected, stem)
                        else:
                            self.assertEqual(json.dumps(dict(a, provenance=None), indent=2),
                                             json.dumps(dict(b, provenance=None), indent=2), stem)
                    else:
                        # Equal as data; some trace mappings keep the
                        # kernel's key order (COMBAT_LOG.md: the committed
                        # traces are regenerated with --python).
                        self.assertEqual(dumps(dict(json.loads(written), provenance=None)),
                                         dumps(dict(json.loads(expected), provenance=None)), stem)
                    # Both sides render the committed log, line for line,
                    # apart from the path in the verify command.
                    log = (out / f"{stem}.md").read_text(encoding="utf8")
                    shown = (out / f"{stem}.trace.json").resolve()
                    shown = shown.relative_to(ROOT) if shown.is_relative_to(ROOT) else shown
                    log = log.replace(f"verify {shown.as_posix()}\n",
                                      f"verify migration/combat_log/{stem}.trace.json\n", 1)
                    self.assertEqual(log, (TRACES / f"{stem}.md").read_text(encoding="utf8"),
                                     f"{side} {stem}")

    def test_choice_records_keep_the_reference_order(self):
        # abilities.Turn.fire lists the rejected choices in policy order and
        # the reasons in legal order; combat_log.markdown prints them so.
        for stem in cl.SAMPLES:
            t = trace(stem)
            initial = cl.BUILDERS[t["setup"]["fixture"]](t["setup"])
            if not initial.get("trace_choices"):
                continue
            with self.subTest(stem=stem):
                native, _, _ = cl.SAMPLES[stem][1](step=bridge.default_step)

                def choices(x):
                    return [json.dumps(e["event"]) for a in x["attempts"]
                            for e in a.get("events", []) + a.get("discarded_events", [])
                            if isinstance(e.get("event"), dict) and "decision" in e["event"]]

                self.assertTrue(choices(t), stem)
                self.assertEqual(choices(native), choices(t))

    def test_combat_log_replay_and_verify(self):
        for stem in ("duel-0", "opportunity-7", "pit-5001"):
            t = trace(stem)
            build = cl.BUILDERS[t["setup"]["fixture"]]
            with self.subTest(stem=stem):
                with bridge.counting() as seen:
                    check = cl.replay(t, build(t["setup"]))
                self.assertKernel(seen)
                self.assertFalse(check["diverged"], check)
                self.assertEqual(check, cl.replay(t, build(t["setup"]), r.step))
                for extra in ([], ["--python"]):
                    with bridge.counting() as seen, contextlib.redirect_stdout(io.StringIO()) as shown:
                        self.assertEqual(cl.main(["verify", str(TRACES / f"{stem}.trace.json"), *extra]), 0)
                    self.assertEqual(sum(seen.values()) > 0, not extra)
                    self.assertFalse(json.loads(shown.getvalue())["diverged"])

    def test_encounter_handoff(self):
        for stem in ("duel-0", "opportunity-7"):
            t = trace(stem)
            with self.subTest(stem=stem):
                with bridge.counting() as seen:
                    initial, final = h.committed(t)
                self.assertKernel(seen)
                reference = h.committed(t, step=r.step)
                self.assertEqual(dumps([initial, final]), dumps(reference))

    def test_encounter_handoff_cli(self):
        trace_path = TRACES / "duel-0.trace.json"
        with tempfile.TemporaryDirectory() as folder:
            outputs = {}
            for side, extra in (("kernel", []), ("python", ["--python"])):
                out = Path(folder) / side
                opened = mock.patch.object(bridge, "native", wraps=bridge.native)
                with bridge.counting() as seen, opened as native, \
                        contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(h.main(["sample", "--out-dir", str(out), *extra]), 0)
                    self.assertEqual(h.main(["export", str(trace_path), "--out",
                                             str(out / "export.json"), *extra]), 0)
                self.assertEqual(sum(seen.values()) > 0, side == "kernel", side)
                # One kernel process per command, none for the rollback.
                self.assertEqual(native.call_count, 2 if side == "kernel" else 0, side)
                outputs[side] = {p.name: p.read_text(encoding="utf8") for p in sorted(out.iterdir())}
            self.assertEqual(outputs["kernel"], outputs["python"])
            for name, text in outputs["kernel"].items():
                if name != "export.json":
                    self.assertEqual(text, (ROOT / "migration" / "handoff" / name).read_text(encoding="utf8"),
                                     name)
            exported = json.loads(outputs["kernel"]["export.json"])
            # The export names the encounter after the file's stem, as before.
            self.assertEqual(exported["encounter"], "duel-0.trace")

    def test_conversion(self):
        for seed in range(3):
            with self.subTest(seed=seed):
                with bridge.counting() as seen:
                    native = conversion.first_turn([HOB, copy.deepcopy(HOB)], ACTORS, seed)
                self.assertKernel(seen)
                python = conversion.first_turn([HOB, copy.deepcopy(HOB)], ACTORS, seed, step=r.step)
                self.assertEqual(dumps(native), dumps(python))

    def test_replay_fragments(self):
        for name in ("volley", "withdrawal"):
            with self.subTest(fragment=name):
                with bridge.counting() as seen:
                    native = getattr(replay, name)()
                self.assertKernel(seen)
                self.assertEqual(dumps(native), dumps(getattr(replay, name)(r.step)))
        shown = {}
        for side, extra in (("kernel", []), ("python", ["--python"])):
            with bridge.counting() as seen, contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(replay.main(extra), 0)
            self.assertEqual(sum(seen.values()) > 0, side == "kernel", side)
            shown[side] = out.getvalue()
        self.assertEqual(shown["python"],
                         json.dumps([replay.volley(r.step), replay.withdrawal(r.step)], indent=2) + "\n")
        self.assertEqual(dumps(json.loads(shown["kernel"])), dumps(json.loads(shown["python"])))

    def test_session_reuses_an_open_kernel(self):
        state = cl.duel_state(cl.DUEL)
        with bridge.native(self.exe):
            backend = bridge._backend.get()
            with bridge.session():
                self.assertIs(bridge._backend.get(), backend)
            with bridge.counting() as seen:
                bridge.default_step(copy.deepcopy(state), {})
            self.assertKernel(seen)
            self.assertIs(bridge._backend.get(), backend)
        self.assertIsNone(bridge._backend.get())


if __name__ == "__main__":
    unittest.main()
