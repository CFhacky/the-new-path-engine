# Python pit baseline

Run python migration/benchmark.py --count 100 --repeats 3 from the root. See baseline.json for timings, endpoint digests, face counts and profiles. Linux x86-64, Python 3.12.16. Prepared sheets are reused. Repeated seeds measure timing variability.

| Profile | Median fights per second |
|---|---:|
| measured |39.25|
| open |152.92|
| bound |120.98|

The measured profile spends substantial time in deepcopy. Check mutable state isolation before reducing copies. Compare identical workloads, including trace settings, on the same machine. Report cold import latency separately. No Rust speedup has been measured.

## Release acceptance check (7 December 2026)

`python migration/release_check.py KERNEL [--count N] [--repeats N]` measures the release gates of [Roadmap](ROADMAP.md) step 7 with the existing workloads. It reports JSON and exits non-zero if any difference or rollback gate fails. The Windows job runs it at `--count 10 --repeats 2`, and a new `linux-release` job builds the kernel on Ubuntu and runs the same check.

- **Performance:** it runs pit fights per second with the Python scheduler and with the native scheduler (`kernel_bridge.native`) on the same seeds. It also replays the six committed control traces per second, once with `roster.step` and once with the kernel turn.
- **Differences:** the pit endpoint digests must match, and neither trace replay may diverge.
- **Memory:** it records the Python heap peak (`tracemalloc`) for one measured pit batch. It also records the kernel process's resident and peak memory after each batch in the same process, so growth across batches shows.
- **Rollback:** a hobgoblin duel recorded on the kernel turn must equal the Python recording and replay on the Python roster. A missing kernel executable must fail closed instead of falling back.
- **Platform:** it records the Python version, operating system and machine.

Windows 10 AMD64, Python 3.13.4, release kernel (1.88 MB), `--count 100 --repeats 3`:

| Workload | Python per second | Native per second | Native / Python | Endpoints |
|---|---:|---:|---:|---|
| measured pit | 13.47 | 5.32 | 0.395 | match |
| open pit | 61.88 | 37.61 | 0.608 | match |
| bound pit | 49.29 | 25.85 | 0.524 | match |
| control traces | 16.67 | 13.00 | 0.780 | no divergence |

- **Kernel memory:** the kernel's peak working set stayed between 3.83 and 3.92 MB across three 100-fight batches in one process, and resident memory stayed flat at 3.82 to 3.87 MB. The trace replays peaked at 5.9 MB. No growth across batches was observed.
- **Python heap:** the Python heap peak for 100 measured fights was 1.56 MB.
- **Rollback:** all three checks pass.

The native paths are slower than Python on every workload. Every combat decision crosses a JSON pipe to the kernel process, while Python still owns most of the turn. This machine's Python numbers are not comparable with the Linux baseline above (a different Python, operating system and machine).

### Where the kernel turn spends its time

`release_check.py` also steps every accepted turn of the six control traces directly, with retained dice. That is 64 turns, averaging 9.1 kB per request and 27.3 kB per reply. It times them three ways:

- with `roster.step`;
- with `kernel_bridge.turn`;
- by piping the same recorded requests into a fresh kernel process. This last run minus the process start, measured with no requests, is the kernel's own time.

On Windows (`--repeats 5`) the results were:

| Path | ms per turn |
|---|---:|
| Python `roster.step` | 1.30 |
| Kernel turn through `kernel_bridge` | 3.56 |
| Kernel alone | 2.37 |

So about two thirds of the native cost is inside the kernel process, and the rest is Python's encoding, decoding and key reordering. Timers were added to a scratch build that was not committed. They split one kernel turn as follows (medians, µs):

| Step | µs |
|---|---:|
| Parse and route the request (`dispatch`, then `turn::resolve` parses again and clones the state) | about 500 |
| `Turn::new` | 43 |
| The turn itself | 618 |
| Building the reply in `turn::run` | about 860 |
| Writing the reply | 125 |

The reply building costs more than the turn. `json!({"state": t.s, "log": log, "checkpoints": t.checkpoints, ...})` re-serializes every owned value, and each checkpoint copies the whole state, including the sheets it then removes. Moving the values into the reply map instead cut the kernel's run from 1.52 to 0.78 ms per turn in the scratch build. All 64 replies stayed identical. Those changes are in `native/src/turn.rs`, owned by the Milestone 2 kernel work, which made them on 7 December 2026: the reply now moves the state, checkpoints and transition counts into its map, each checkpoint copies the state without the sheets, tape and bundles instead of cloning and then removing them, and `turn::resolve` takes the request `dispatch` already parsed and moves the state and plan out of it instead of parsing the line again and cloning. Piping the same 64 recorded requests into release builds of both kernels (median of seven runs, process start subtracted): 2.25 ms per turn before, 1.25 ms after, and every reply byte-identical. The table above predates the change.

### After the reply fix (#143)

The same check on main after #143: Windows 10 AMD64, Python 3.13.4, `--count 100 --repeats 3`, 7 December 2026. Every endpoint matched, no replay diverged and rollback passed.

| Workload | Python | Native | Native / Python |
|---|---:|---:|---:|
| measured pit (fights/s) | 13.91 | 5.44 | 0.391 |
| open pit (fights/s) | 66.71 | 38.75 | 0.581 |
| bound pit (fights/s) | 49.32 | 26.48 | 0.537 |
| control-trace replays (traces/s) | 16.51 | 15.44 | 0.935 |
| kernel turn (ms per turn; ratio is Python ms / native ms) | 1.19 | 1.97 | 0.603 |
| kernel alone (ms per turn) | | 1.36 | |

- **Kernel turn:** the kernel's own time fell from 2.37 to 1.36 ms per turn, close to Python's 1.19 ms. Python's encoding, decoding and key reordering add another 0.6 ms per turn through `kernel_bridge.turn`. Replies are still 27.3 kB against 9.1 kB requests, because every checkpoint carries a full copy of the state.
- **Pit workloads:** the reply fix does not touch the pit workloads. They run on the native scheduler, not the kernel turn: a measured pit fight makes about 1,078 separate requests through `kernel_bridge._request`. Each round trip adds about 100 µs over Python's in-process call, and that is the 0.39× ratio. Closing that gap needs fewer, larger requests (moving the pit onto the kernel turn) or a cheaper transport. Both are in `kernel_bridge.py` and the kernel-turn ratchet, which belong to the Milestone 2 kernel work.

### Lean kernel-turn replies

`kernel_bridge.turn` now asks the kernel for checkpoints only while an `event_trace` capture is running (`"checkpoints": false` otherwise). It also stops the kernel from echoing the keys a turn never writes (`"echo_static": false` for the sheets, tape and bundles). The bridge encodes each state key once, sends the request, and decodes the static keys from that same text, so the returned state is still a fresh copy in Python's key order. On the 64 control-trace turns every state is byte-identical to `roster.step`, and logs match key for key. Windows, release kernel, `repeats=5`, 7 December 2026:

| Workload | Python | Native | Native / Python |
|---|---:|---:|---:|
| control-trace replays (traces/s) | 16.96 | 17.34 | 1.022 |
| kernel turn (ms per turn; ratio is Python ms / native ms) | 1.17 | 1.04 | 1.128 |

The replay gate passes, narrowly. Replays capture a trace, so they still receive checkpoints. The measured pit gate is unchanged, because the pit still runs on the native scheduler.

### Owner release thresholds (ratified 7 December 2026)

The owner set the thresholds as "speed 1.0x, memory 32". The coordinating session relayed them on 7 December 2026.

- **Throughput:** native must reach at least 1.0× Python on the measured pit and on the control-trace replays.
- **Memory:** the kernel's peak working set must stay at or below 32 MB, with no growth across repeated batches.

`release_check.py` reports each threshold as a gate under `acceptance`, with its measured value and `passed`. For "no growth", resident memory after the last batch may exceed the first batch by at most 256 KiB in one kernel process. Repeated identical batches move by 8–64 KiB on Windows, and a leak of per-fight state over a batch would exceed that. The 256 KiB allowance is the engine's reading of "no growth", not an owner figure. `--require-acceptance` makes any failed gate fail the run, and is the promotion check. CI runs without it, so the gates are reported on every build but do not block unrelated work.

Windows, `--count 10 --repeats 3`, 7 December 2026:

| Gate | Threshold | Measured | Result |
|---|---|---:|---|
| Measured pit speed | ≥ 1.0× | 0.397× | **fail** |
| Control-trace replay speed | ≥ 1.0× | 0.763× | **fail** |
| Kernel peak working set | ≤ 32 MB | 5.65 MB | pass |
| Kernel memory growth | ≤ 256 KiB | 8–64 KiB | pass |

After #143, `--count 100 --repeats 3`: measured pit 0.391× (**fail**), control-trace replays 0.935× (**fail**), kernel peak 4.92 MB (pass), growth 16–32 KiB (pass).

### Open before promotion

- The measured pit gate still fails (0.391×): about 1,078 scheduler round trips per fight. The control-trace replay gate passes after the lean replies (1.022×). The measured pit runs on the native scheduler, where every combat decision is a separate pipe round trip, so it also needs fewer, larger requests.
- Linux and Windows both run the check in CI. No other platform is listed as supported.
- Rollback and zero differences pass on these workloads only. The pit fight on the kernel turn is still a ratchet (`tests/test_native_pit.py`), so that path cannot be measured yet.
