"""Release acceptance measurements: performance, memory, rollback and platform.

Runs the existing workloads on the Python engine and on a native kernel build
and reports, as JSON:

- **performance:** pit fights per second on the Python engine and with every
  turn on the kernel (``pit.fight(kernel=True)`` inside
  ``kernel_bridge.native``) on the same seeds, and
  committed control traces replayed per second with ``roster.step`` and with
  the kernel turn (``replay_step``: shared sheets, kernel key order); the same accepted turns stepped
  directly, in milliseconds per turn, with the kernel's own time measured
  separately by piping the recorded requests into it;
- **differences:** endpoint digests of both pit runs and replay divergences
  of both trace runs. Any difference fails the check;
- **memory:** the Python heap peak (``tracemalloc``) for one pit batch, and the
  kernel process's resident and peak memory after one and after two batches
  in the same process, so growth across batches is visible;
- **rollback:** a control duel recorded on the kernel turn replays on the
  Python roster with no divergence, and a missing kernel executable fails
  closed instead of falling back, both for an explicit ``kernel_bridge.native``
  and for the default step (``pit.fight``'s default, through
  ``kernel_bridge.session``);
- **platform:** Python version, operating system and machine.

``passed`` covers the zero-difference and rollback gates and sets the exit
status. ``acceptance`` applies the owner's release thresholds (ratified
7 December 2026, see BENCHMARKS.md): native throughput at least 1.0x Python
on the measured pit and on the control-trace replays, and a kernel peak
working set of at most 32 MB with no growth across repeated batches. Each
gate reports pass or fail; ``--require-acceptance`` makes a failed gate fail
the run, which is the promotion check.

Usage:
  python migration/release_check.py native/target/release/new-path-kernel[.exe] [--count N]
"""

import argparse
from contextlib import nullcontext
from copy import deepcopy
import hashlib
import json
import os
import platform
from pathlib import Path
import statistics
import sys
import time
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT / "scripts", ROOT / "examples" / "characters", ROOT / "migration"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import combat_log as cl  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import pit  # noqa: E402

CONTROL_TRACES = ("duel-0", "duel-move-2", "duel-wounds-0", "interrupt-7", "opportunity-7",
                  "passing-0")
MODES = ("measured", "open", "bound")


# ---------------------------------------------------------------- memory


def kernel_memory():
    """Resident and peak memory of the running kernel process, in bytes."""
    backend = bridge._backend.get()
    if backend is None:
        return None
    proc = backend[0]
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        psapi = ctypes.WinDLL("psapi")
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        if not psapi.GetProcessMemoryInfo(int(proc._handle), ctypes.byref(counters), counters.cb):
            return None
        return dict(resident=counters.WorkingSetSize, peak=counters.PeakWorkingSetSize)
    status = Path(f"/proc/{proc.pid}/status")
    if not status.exists():
        return None
    fields = dict(line.split(":", 1) for line in status.read_text().splitlines() if ":" in line)
    kb = lambda k: int(fields[k].split()[0]) * 1024  # noqa: E731
    return dict(resident=kb("VmRSS"), peak=kb("VmHWM"))


# ---------------------------------------------------------------- workloads


def pit_batch(sheets, mode, count, kernel=False):
    rows = []
    for seed in range(count):
        state, log = pit.fight(sheets[mode], mode, "default", 5, seed, kernel=kernel)
        rows.append([state["winner"], len(log), [u["native"]["hp"] for u in state["units"]],
                     sum(len(t["dice"]) for t in log)])
    return rows


def digest(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def pit_performance(exe, count, repeats):
    sheets = {mode: pit.prepare(mode, "default") for mode in MODES}
    out = {}
    for mode in MODES:
        row = {}
        for side in ("python", "native"):
            times, reference, memory = [], None, []
            context = bridge.native(exe) if side == "native" else nullcontext()
            with context:
                for _ in range(repeats):
                    start = time.perf_counter()
                    rows = pit_batch(sheets, mode, count, kernel=side == "native")
                    times.append(time.perf_counter() - start)
                    if reference is not None and rows != reference:
                        raise RuntimeError(f"{side} {mode}: non-repeatable endpoints")
                    reference = rows
                    if side == "native":
                        memory.append(kernel_memory())
            row[side] = dict(per_second=round(count / statistics.median(times), 2),
                             seconds=[round(t, 4) for t in times], endpoints=digest(reference))
            if side == "native":
                row[side]["kernel_memory_by_batch"] = memory
        row["ratio_native_to_python"] = round(row["native"]["per_second"]
                                              / row["python"]["per_second"], 3)
        row["endpoints_match"] = row["python"]["endpoints"] == row["native"]["endpoints"]
        out[mode] = row
    return out


def python_heap(count):
    sheets = {"measured": pit.prepare("measured", "default")}
    tracemalloc.start()
    try:
        pit_batch(sheets, "measured", count)
        current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return dict(workload=f"measured pit, {count} fights", current=current, peak=peak)


# Replay rounds: each round times Python then the kernel back to back, so a
# slow moment on the machine lands on both sides of one ratio.
MIN_REPLAY_ROUNDS = 15


def replay_step(state, plan):
    """The kernel turn as a replay drives it: the sheets cross the pipe once,
    and states and checkpoints keep the kernel's key order (``combat_log``
    compares them as data)."""
    return bridge.turn(state, plan, shared_sheets=True, ordered=False)


def trace_performance(exe, repeats):
    """Committed control traces replayed with ``roster.step`` and the kernel turn.

    Python and the kernel are timed in interleaved rounds, with garbage
    collection paused inside each timed run. The ratio
    is the median of the per-round ratios; ``spread`` gives the lowest and
    highest round.
    """
    import gc

    traces = {stem: json.loads((ROOT / "migration" / "combat_log" / f"{stem}.trace.json")
                               .read_text(encoding="utf8")) for stem in CONTROL_TRACES}
    initials = {stem: cl.BUILDERS[t["setup"]["fixture"]](t["setup"]) for stem, t in traces.items()}
    divergent = {"python": {}, "native": {}}

    def timed(side, step):
        openings = {stem: deepcopy(initials[stem]) for stem in traces}
        gc.collect()
        gc.disable()
        try:
            start = time.perf_counter()
            for stem, t in traces.items():
                check = cl.replay(t, openings[stem], step)
                if check["diverged"]:
                    divergent[side][stem] = check
            return time.perf_counter() - start
        finally:
            gc.enable()

    # The Python side runs outside the kernel context: inside it, roster.step
    # would send its scheduler transitions to the kernel too. Each native
    # round opens its own kernel process before its timer starts.
    times = {"python": [], "native": []}
    memory = None
    timed("python", cl.r.step)  # warm imports and caches
    for _ in range(max(repeats, MIN_REPLAY_ROUNDS)):
        times["python"].append(timed("python", cl.r.step))
        with bridge.native(exe, "replay"):
            times["native"].append(timed("native", replay_step))
            memory = kernel_memory()
    ratios = sorted(p / n for p, n in zip(times["python"], times["native"]))
    out = {side: dict(traces_per_second=round(len(traces) / statistics.median(t), 2),
                      divergent=sorted(divergent[side])) for side, t in times.items()}
    out["native"]["kernel_memory"] = memory
    out["rounds"] = len(ratios)
    out["ratio_native_to_python"] = round(statistics.median(ratios), 3)
    out["spread"] = [round(ratios[0], 3), round(ratios[-1], 3)]
    return out


def kernel_turns(exe, repeats):
    """Whole turns on the kernel against the Python roster, and the kernel alone.

    Every accepted turn of the committed control traces is stepped with its
    retained dice. The kernel-only time pipes the same turn requests into a
    fresh kernel process from a file, so it excludes Python's encoding,
    decoding and key reordering.
    """
    import subprocess
    import tempfile

    traces = {stem: json.loads((ROOT / "migration" / "combat_log" / f"{stem}.trace.json")
                               .read_text(encoding="utf8")) for stem in CONTROL_TRACES}
    openings = {}
    for stem, t in traces.items():
        state = cl.BUILDERS[t["setup"]["fixture"]](t["setup"])
        state["tape"], state["cursor"] = [list(f) for f in t["tape"]], 0
        openings[stem] = state

    def run(step, requests=None):
        finals = {}
        for stem, t in traces.items():
            state = deepcopy(openings[stem])
            for entry in t["attempts"]:
                if entry["kind"] == "turn":
                    if requests is not None:
                        requests.append(json.dumps(dict(version=1, scope="replay",
                                                        turn=dict(state=state, plan=entry["plan"]))))
                    state, _ = step(state, entry["plan"])
            finals[stem] = cl.digest(state) == t["final_sha256"]
        return finals

    requests = []
    finals = run(cl.r.step, requests)
    out = dict(turns=len(requests),
               request_bytes=round(statistics.mean(len(x) for x in requests)))
    for side in ("python", "native"):
        step = bridge.turn if side == "native" else cl.r.step
        times = []
        with bridge.native(exe, "replay") if side == "native" else nullcontext():
            for _ in range(repeats):
                start = time.perf_counter()
                result = run(step)
                times.append(time.perf_counter() - start)
                if result != finals or not all(result.values()):
                    raise RuntimeError(f"{side} kernel turns do not reach the trace endpoints")
        out[side] = dict(ms_per_turn=round(1000 * statistics.median(times) / len(requests), 3))
    with tempfile.TemporaryFile("w+b") as feed:
        feed.write(("\n".join(requests) + "\n").encode("utf8"))
        times = []
        for _ in range(repeats):
            feed.seek(0)
            start = time.perf_counter()
            done = subprocess.run([str(exe)], stdin=feed, capture_output=True, check=True)
            times.append(time.perf_counter() - start)
        # Process start and exit, measured with no requests, is not turn time.
        startup = []
        for _ in range(repeats):
            start = time.perf_counter()
            subprocess.run([str(exe)], input=b"", capture_output=True, check=True)
            startup.append(time.perf_counter() - start)
    times = [t - statistics.median(startup) for t in times]
    replies = [json.loads(x) for x in done.stdout.decode("utf8").splitlines()]
    if len(replies) != len(requests) or any("state" not in x for x in replies):
        raise RuntimeError("the kernel refused a recorded turn")
    out["kernel_only"] = dict(ms_per_turn=round(1000 * statistics.median(times) / len(requests), 3),
                              reply_bytes=round(statistics.mean(len(json.dumps(x)) for x in replies)))
    out["endpoints_match"] = all(finals.values())
    out["ratio_native_to_python"] = round(out["python"]["ms_per_turn"]
                                          / out["native"]["ms_per_turn"], 3)
    return out


def rollback(exe):
    """A kernel-recorded duel replays on Python; a missing kernel fails closed."""
    python_trace, _, initial = cl.duel_sample(step=cl.r.step)
    retained = deepcopy(initial)
    retained["tape"], retained["cursor"] = [list(f) for f in python_trace["tape"]], 0
    with bridge.native(exe, "replay"):
        kernel_trace, _, _ = cl.record(retained, cl.duel_planner, setup=dict(cl.DUEL),
                                       step=bridge.turn, retained=True)
    same = [a for a in kernel_trace["attempts"]] == [a for a in python_trace["attempts"]]
    check = cl.replay(kernel_trace, initial, cl.r.step)
    missing = ROOT / "native" / "target" / "no-such-kernel"
    try:
        with bridge.native(missing):
            pit_batch({"measured": pit.prepare("measured", "default")}, "measured", 1)
        fails_closed = False
    except OSError:
        fails_closed = True
    # The default step looks for the kernel itself; pointed at a missing
    # executable it must raise, not run the fight on Python.
    saved = os.environ.get(bridge.KERNEL_ENV)
    os.environ[bridge.KERNEL_ENV] = str(missing)
    try:
        pit.fight(pit.prepare("measured", "default"), "measured", "default", 5, 0)
        default_fails_closed = False
    except bridge.KernelMissing:
        default_fails_closed = True
    finally:
        if saved is None:
            os.environ.pop(bridge.KERNEL_ENV, None)
        else:
            os.environ[bridge.KERNEL_ENV] = saved
    return dict(kernel_trace_equals_python_trace=same,
                kernel_trace_replays_on_python=not check["diverged"],
                missing_kernel_fails_closed=fails_closed,
                default_step_fails_closed=default_fails_closed)


# Owner release thresholds, ratified 7 December 2026 ("speed 1.0x, memory 32").
MIN_SPEED = 1.0
MAX_KERNEL_MB = 32
# "No growth": resident memory after the last batch may exceed the first by
# at most 256 KiB in one kernel process. Repeated identical batches move by
# 8 to 64 KiB on Windows; a per-fight leak over 100 fights would not fit.
# The allowance is the engine's reading of "no growth", not an owner figure.
GROWTH_GRAIN = 256 * 1024


def acceptance(report):
    """Each owner release gate as pass or fail, with the measured value."""
    measured = report["pit"]["measured"]["ratio_native_to_python"]
    replays = report["traces"]["ratio_native_to_python"]
    samples = [m for row in report["pit"].values() for m in row["native"]["kernel_memory_by_batch"]]
    samples.append(report["traces"]["native"]["kernel_memory"])
    known = all(m is not None for m in samples)
    peak = max(m["peak"] for m in samples) if known else None
    growth = {
        mode: row["native"]["kernel_memory_by_batch"][-1]["resident"]
        - row["native"]["kernel_memory_by_batch"][0]["resident"]
        for mode, row in report["pit"].items()
    } if known else None
    gates = dict(
        speed_measured_pit=dict(threshold=f">= {MIN_SPEED}x", value=measured,
                                passed=measured >= MIN_SPEED),
        speed_control_replays=dict(threshold=f">= {MIN_SPEED}x", value=replays,
                                   passed=replays >= MIN_SPEED),
        kernel_peak_memory=dict(threshold=f"<= {MAX_KERNEL_MB} MB",
                                value=None if peak is None else round(peak / 2**20, 2),
                                passed=peak is not None and peak <= MAX_KERNEL_MB * 2**20),
        kernel_memory_growth=dict(threshold=f"<= {GROWTH_GRAIN} bytes per process", value=growth,
                                  passed=growth is not None
                                  and all(g <= GROWTH_GRAIN for g in growth.values())),
    )
    gates["passed"] = all(g["passed"] for g in gates.values())
    return gates


def main(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("exe", type=Path)
    p.add_argument("--count", type=int, default=20)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--require-acceptance", action="store_true",
                   help="fail unless every owner release threshold passes")
    args = p.parse_args(argv)
    if min(args.count, args.repeats) < 1:
        p.error("positive sample sizes required")
    exe = args.exe.resolve()
    if not exe.exists():
        p.error(f"no kernel at {exe}")
    pits = pit_performance(exe, args.count, args.repeats)
    traces = trace_performance(exe, args.repeats)
    turns = kernel_turns(exe, args.repeats)
    back = rollback(exe)
    report = dict(
        platform=dict(python=platform.python_version(), system=platform.system(),
                      release=platform.release(), machine=platform.machine()),
        kernel=dict(path=exe.name, bytes=exe.stat().st_size),
        count=args.count,
        repeats=args.repeats,
        pit=pits,
        traces=traces,
        kernel_turns=turns,
        python_heap=python_heap(args.count),
        rollback=back,
    )
    report["passed"] = (all(row["endpoints_match"] for row in pits.values())
                        and turns["endpoints_match"]
                        and not traces["python"]["divergent"] and not traces["native"]["divergent"]
                        and all(back.values()))
    report["acceptance"] = acceptance(report)
    print(json.dumps(report, indent=1))
    if args.require_acceptance and not report["acceptance"]["passed"]:
        return 1
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
