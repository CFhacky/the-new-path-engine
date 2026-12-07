"""Release acceptance measurements: performance, memory, rollback and platform.

Runs the existing workloads on the Python engine and on a native kernel build
and reports, as JSON:

- **performance:** pit fights per second with the Python scheduler and with
  the native scheduler (``kernel_bridge.native``) on the same seeds, and
  committed control traces replayed per second with ``roster.step`` and with
  the kernel turn (``kernel_bridge.turn``);
- **differences:** endpoint digests of both pit runs and replay divergences
  of both trace runs. Any difference fails the check;
- **memory:** the Python heap peak (``tracemalloc``) for one pit batch, and the
  kernel process's resident and peak memory after one and after two batches
  in the same process, so growth across batches is visible;
- **rollback:** a control duel recorded on the kernel turn replays on the
  Python roster with no divergence, and a missing kernel executable fails
  closed instead of falling back;
- **platform:** Python version, operating system and machine.

The thresholds for promotion are the owner's. This script measures; the
``passed`` field covers only the zero-difference and rollback gates.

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


def pit_batch(sheets, mode, count):
    rows = []
    for seed in range(count):
        state, log = pit.fight(sheets[mode], mode, "default", 5, seed)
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
                    rows = pit_batch(sheets, mode, count)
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


def trace_performance(exe, repeats):
    traces = {stem: json.loads((ROOT / "migration" / "combat_log" / f"{stem}.trace.json")
                               .read_text(encoding="utf8")) for stem in CONTROL_TRACES}
    initials = {stem: cl.BUILDERS[t["setup"]["fixture"]](t["setup"]) for stem, t in traces.items()}
    out = {}
    for side in ("python", "native"):
        step = bridge.turn if side == "native" else cl.r.step
        context = bridge.native(exe, "replay") if side == "native" else nullcontext()
        times, divergent = [], {}
        with context:
            for _ in range(repeats):
                start = time.perf_counter()
                for stem, t in traces.items():
                    check = cl.replay(t, deepcopy(initials[stem]), step)
                    if check["diverged"]:
                        divergent[stem] = check
                times.append(time.perf_counter() - start)
            memory = kernel_memory()
        out[side] = dict(traces_per_second=round(len(traces) / statistics.median(times), 2),
                         divergent=sorted(divergent))
        if side == "native":
            out[side]["kernel_memory"] = memory
    out["ratio_native_to_python"] = round(out["native"]["traces_per_second"]
                                          / out["python"]["traces_per_second"], 3)
    return out


def rollback(exe):
    """A kernel-recorded duel replays on Python; a missing kernel fails closed."""
    python_trace, _, initial = cl.duel_sample()
    retained = deepcopy(initial)
    retained["tape"], retained["cursor"] = [list(f) for f in python_trace["tape"]], 0
    with bridge.native(exe, "replay"):
        kernel_trace, _, _ = cl.record(retained, cl.duel_planner, setup=dict(cl.DUEL),
                                       step=bridge.turn, retained=True)
    same = [a for a in kernel_trace["attempts"]] == [a for a in python_trace["attempts"]]
    check = cl.replay(kernel_trace, initial)
    missing = ROOT / "native" / "target" / "no-such-kernel"
    try:
        with bridge.native(missing):
            pit_batch({"measured": pit.prepare("measured", "default")}, "measured", 1)
        fails_closed = False
    except OSError:
        fails_closed = True
    return dict(kernel_trace_equals_python_trace=same,
                kernel_trace_replays_on_python=not check["diverged"],
                missing_kernel_fails_closed=fails_closed)


def main(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("exe", type=Path)
    p.add_argument("--count", type=int, default=20)
    p.add_argument("--repeats", type=int, default=3)
    args = p.parse_args(argv)
    if min(args.count, args.repeats) < 1:
        p.error("positive sample sizes required")
    exe = args.exe.resolve()
    if not exe.exists():
        p.error(f"no kernel at {exe}")
    pits = pit_performance(exe, args.count, args.repeats)
    traces = trace_performance(exe, args.repeats)
    back = rollback(exe)
    report = dict(
        platform=dict(python=platform.python_version(), system=platform.system(),
                      release=platform.release(), machine=platform.machine()),
        kernel=dict(path=exe.name, bytes=exe.stat().st_size),
        count=args.count,
        repeats=args.repeats,
        pit=pits,
        traces=traces,
        python_heap=python_heap(args.count),
        rollback=back,
    )
    report["passed"] = (all(row["endpoints_match"] for row in pits.values())
                        and not traces["python"]["divergent"] and not traces["native"]["divergent"]
                        and all(back.values()))
    print(json.dumps(report, indent=1))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
